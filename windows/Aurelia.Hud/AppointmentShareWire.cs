using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;

internal sealed class AppointmentShareWire
{
    private static readonly object Hud = new
    {
        client_id = "aurelia-hud",
        instance_id = Guid.NewGuid().ToString("D")
    };
    private static readonly object Approval = new { client_id = "aurelia-approval", instance_id = "local" };
    private readonly string requestId = NewId();
    private readonly string correlationId = NewId();
    private readonly string contextId = NewId();
    private readonly string digest;
    private readonly JsonElement content;
    private readonly DateTimeOffset capturedAt;
    private readonly DateTimeOffset requestedAt;
    private readonly Dictionary<string, object> request;
    private readonly object wire;
    private readonly object provider;

    internal static readonly TimeSpan RequestLifetime = TimeSpan.FromSeconds(90);
    public DateTimeOffset ExpiresAt { get; }

    public AppointmentShareWire(
        JsonElement content, string digest, int byteLength,
        DateTimeOffset capturedAt, DateTimeOffset requestedAt, string providerInstanceId)
    {
        this.content = content.Clone();
        this.digest = digest;
        this.capturedAt = capturedAt;
        this.requestedAt = requestedAt;
        wire = new { client_id = "aurelia-wire", instance_id = providerInstanceId };
        provider = new { client_id = "consilium", instance_id = providerInstanceId };
        ExpiresAt = requestedAt + RequestLifetime;

        request = Frame("aurelia.context.share.request", requestId, null, Hud, Approval,
            requestedAt, ExpiresAt, new
            {
                context_id = contextId,
                context_revision = 1,
                captured_at = capturedAt,
                context_sha256 = digest,
                classification = "private",
                provider_id = "consilium",
                requested_scopes = new[] { "READ_WINDOW" },
                purpose = "Prepare Calendar, Map, and Contact cards for this appointment.",
                descriptor = new
                {
                    source_app = "Notepad",
                    content_kind = "window-entities",
                    byte_length = byteLength,
                    summary = "One appointment candidate for one-time sharing."
                }
            });
    }

    // Call only after explicit consent and a matching reread of the same Notepad tab.
    public JsonElement? CreateApprovedExchange(DateTimeOffset decidedAt, DateTimeOffset deliverAt)
    {
        var deadline = DeliveryDeadline(ExpiresAt, decidedAt);
        if (capturedAt > requestedAt || decidedAt < requestedAt ||
            deliverAt < decidedAt || deliverAt >= deadline)
        {
            return null;
        }

        string decisionId = NewId();
        string grantId = NewId();
        var decision = Frame("aurelia.context.share.decision", decisionId, requestId, Approval, wire,
            decidedAt, deadline, new
            {
                request_message_id = requestId,
                context_id = contextId,
                context_revision = 1,
                context_sha256 = digest,
                provider_id = "consilium",
                decision = "approved",
                decided_at = decidedAt,
                decided_by = "human",
                grant_id = grantId,
                approved_scopes = new[] { "READ_WINDOW" },
                valid_until = deadline
            });
        var delivery = Frame("aurelia.context.share.delivery", NewId(), decisionId, wire, provider,
            deliverAt, deadline, new
            {
                request_message_id = requestId,
                grant_id = grantId,
                context_id = contextId,
                context_revision = 1,
                captured_at = capturedAt,
                context_sha256 = digest,
                provider_id = "consilium",
                content
            });
        return JsonSerializer.SerializeToElement(new { request, decision, delivery });
    }

    internal static DateTimeOffset DeliveryDeadline(DateTimeOffset expiresAt, DateTimeOffset decidedAt)
    {
        var grantExpiresAt = decidedAt.AddSeconds(45);
        return grantExpiresAt < expiresAt ? grantExpiresAt : expiresAt;
    }

    internal sealed record Cards(string StartsAt, string Place, string Person);

    public static Cards? ReadCards(
        JsonElement reply, JsonElement exchange, AppointmentShareContent approved, DateTimeOffset now)
    {
        var request = exchange.GetProperty("request");
        var delivery = exchange.GetProperty("delivery");
        var approvedPayload = delivery.GetProperty("payload");
        var payload = Property(reply, "payload");
        string? deliveryId = Text(delivery, "message_id");

        if (!HasOnlyProperties(reply, "wire_version", "message_id", "message_type", "correlation_id",
                "causation_id", "source", "destination", "sent_at", "expires_at", "idempotency_key", "payload") ||
            !HasOnlyProperties(payload, "request_message_id", "grant_id", "context_id", "context_revision",
                "context_sha256", "status", "result") ||
            Text(reply, "wire_version") != "1.0" ||
            Text(reply, "message_type") != "aurelia.context.result" ||
            !Guid.TryParseExact(Text(reply, "message_id"), "D", out _) ||
            Text(reply, "correlation_id") != Text(delivery, "correlation_id") ||
            Text(reply, "causation_id") != deliveryId ||
            !IsValidIdempotencyKey(Text(reply, "idempotency_key")) ||
            !MatchesProperty(reply, "source", delivery.GetProperty("destination")) ||
            !MatchesProperty(reply, "destination", request.GetProperty("source")) ||
            !Timestamp(reply, "sent_at", out var sentAt) ||
            !Timestamp(reply, "expires_at", out var expiresAt) ||
            sentAt < delivery.GetProperty("sent_at").GetDateTimeOffset() || sentAt > now ||
            expiresAt != delivery.GetProperty("expires_at").GetDateTimeOffset() ||
            now >= expiresAt ||
            Text(payload, "status") != "complete")
        {
            return null;
        }

        foreach (string field in new[]
        {
            "request_message_id", "grant_id", "context_id", "context_revision", "context_sha256"
        })
        {
            if (!MatchesProperty(payload, field, approvedPayload.GetProperty(field)))
                return null;
        }

        var result = Property(payload, "result");
        var cards = Property(result, "cards");
        int cardCount = cards.ValueKind == JsonValueKind.Array ? cards.GetArrayLength() : 0;
        if (!HasOnlyProperties(result, "schema_id", "summary", "cards", "confidence", "proposals") ||
            Text(result, "schema_id") != "aurelia.result.cards.v1" ||
            Text(result, "summary") is not { Length: <= 4000 } ||
            cardCount is < 3 or > 32)
        {
            return null;
        }

        var required = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        foreach (var card in cards.EnumerateArray())
        {
            var cardData = Property(card, "data");
            if (!HasOnlyProperties(card, "card_id", "kind", "title", "data") ||
                !Guid.TryParseExact(Text(card, "card_id"), "D", out _) ||
                Text(card, "title") is not { Length: > 0 and <= 160 } ||
                cardData.ValueKind != JsonValueKind.Object ||
                Text(card, "kind") is not { } kind)
                return null;

            switch (kind)
            {
                case "calendar":
                case "map":
                case "contact":
                    if (!required.TryAdd(kind, cardData)) return null;
                    break;
                case "analysis":
                case "warning":
                    break;
                default:
                    return null;
            }
        }
        if (!required.TryGetValue("calendar", out var calendar) ||
            !required.TryGetValue("map", out var map) ||
            !required.TryGetValue("contact", out var contact))
        {
            return null;
        }

        string? startsAt = Text(calendar, "starts_at");
        string? place = Text(map, "search_text");
        string? person = Text(contact, "display_name");
        return startsAt is not null && startsAt == approved.StartsAt &&
            place is not null && place == approved.Place &&
            person is not null && person == approved.Person
                ? new Cards(startsAt, place, person)
                : null;
    }

    private static bool IsValidIdempotencyKey(string? key) =>
        key is { Length: >= 8 and <= 128 } &&
        key.All(character => char.IsAsciiLetterOrDigit(character) || character is '.' or '_' or ':' or '-');

    public static void CheckFixture()
    {
        var approved = new AppointmentShareContent("Alex Morgan", "Civic Center", "2026-12-18T17:00:00-07:00");
        var requested = new DateTimeOffset(2026, 12, 16, 15, 0, 0, TimeSpan.Zero);
        var content = approved.ToWireContent();
        var wire = new AppointmentShareWire(content, AppointmentShareContent.ComputeContextSha256(content),
            System.Text.Encoding.UTF8.GetByteCount(content.GetRawText()), requested, requested, NewId());
        var decided = requested.AddSeconds(1);
        var delivered = requested.AddSeconds(2);
        var now = requested.AddSeconds(3);
        var exchange = wire.CreateApprovedExchange(decided, delivered) ?? throw new InvalidOperationException("No approved fixture exchange.");
        var delivery = exchange.GetProperty("delivery");
        var payload = delivery.GetProperty("payload");
        var result = new
        {
            schema_id = "aurelia.result.cards.v1",
            summary = "Prepared three declarative cards for the selected appointment.",
            cards = new object[]
            {
                new { card_id = NewId(), kind = "calendar", title = "Calendar", data = new { starts_at = approved.StartsAt, duration_minutes = 30 } },
                new { card_id = NewId(), kind = "map", title = "Map", data = new { search_text = approved.Place } },
                new { card_id = NewId(), kind = "contact", title = "Contact", data = new { display_name = approved.Person } }
            }
        };
        JsonElement Reply(string key) => JsonSerializer.SerializeToElement(new
        {
            wire_version = "1.0",
            message_id = NewId(),
            message_type = "aurelia.context.result",
            correlation_id = delivery.GetProperty("correlation_id"),
            causation_id = delivery.GetProperty("message_id"),
            source = delivery.GetProperty("destination"),
            destination = exchange.GetProperty("request").GetProperty("source"),
            sent_at = now,
            expires_at = delivery.GetProperty("expires_at"),
            idempotency_key = key,
            payload = new
            {
                request_message_id = payload.GetProperty("request_message_id"),
                grant_id = payload.GetProperty("grant_id"),
                context_id = payload.GetProperty("context_id"),
                context_revision = payload.GetProperty("context_revision"),
                context_sha256 = payload.GetProperty("context_sha256"),
                status = "complete",
                result
            }
        });

        var expected = new Cards(approved.StartsAt, approved.Place, approved.Person);
        if (ReadCards(Reply("context-result:appointment-42:r7"), exchange, approved, now) != expected ||
            ReadCards(Reply("invalid result key"), exchange, approved, now) is not null)
            throw new InvalidOperationException("The HUD rejected a Wire v1 result key or accepted an invalid key.");
        Console.WriteLine("PASS: the HUD accepts Wire v1 result keys and rejects invalid keys.");
    }

    private Dictionary<string, object> Frame(
        string type, string id, string? cause, object source, object destination,
        DateTimeOffset sentAt, DateTimeOffset expiresAt, object payload)
    {
        var frame = new Dictionary<string, object>
        {
            ["wire_version"] = "1.0",
            ["message_id"] = id,
            ["message_type"] = type,
            ["correlation_id"] = correlationId,
            ["source"] = source,
            ["destination"] = destination,
            ["sent_at"] = sentAt,
            ["expires_at"] = expiresAt,
            ["idempotency_key"] = id,
            ["payload"] = payload
        };
        if (cause is not null) frame["causation_id"] = cause;
        return frame;
    }

    private static JsonElement Property(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out var property)
            ? property
            : default;

    private static bool HasOnlyProperties(JsonElement value, params string[] names)
    {
        if (value.ValueKind != JsonValueKind.Object) return false;

        var seen = new HashSet<string>(StringComparer.Ordinal);
        return value.EnumerateObject().All(property => names.Contains(property.Name) && seen.Add(property.Name));
    }

    private static bool MatchesProperty(JsonElement value, string name, JsonElement expected)
    {
        var actual = Property(value, name);
        return actual.ValueKind != JsonValueKind.Undefined && JsonElement.DeepEquals(actual, expected);
    }

    private static string? Text(JsonElement value, string name) =>
        Property(value, name) is { ValueKind: JsonValueKind.String } property
            ? property.GetString()
            : null;

    private static bool Timestamp(JsonElement value, string name, out DateTimeOffset timestamp)
    {
        timestamp = default;
        var property = Property(value, name);
        return property.ValueKind == JsonValueKind.String && property.TryGetDateTimeOffset(out timestamp);
    }

    private static string NewId() => Guid.NewGuid().ToString("D");
}
