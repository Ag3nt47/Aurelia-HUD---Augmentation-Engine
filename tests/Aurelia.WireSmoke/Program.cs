using System;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

internal static class Program
{
    private sealed record Fixture(
        AppointmentShareContent Approved,
        DateTimeOffset Requested,
        DateTimeOffset Decided,
        DateTimeOffset Delivered,
        DateTimeOffset Now,
        JsonElement Exchange)
    {
        public JsonObject Reply(string key = "context-result:appointment-42:r7")
        {
            var delivery = Exchange.GetProperty("delivery");
            var payload = delivery.GetProperty("payload");
            return JsonSerializer.SerializeToNode(new
            {
                wire_version = "1.0",
                message_id = NewId(),
                message_type = "aurelia.context.result",
                correlation_id = delivery.GetProperty("correlation_id"),
                causation_id = delivery.GetProperty("message_id"),
                source = delivery.GetProperty("destination"),
                destination = Exchange.GetProperty("request").GetProperty("source"),
                sent_at = Now,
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
                    result = new
                    {
                        schema_id = "aurelia.result.cards.v1",
                        summary = "Prepared declarative cards for the selected appointment.",
                        cards = new object[]
                        {
                            Card("calendar", new { starts_at = Approved.StartsAt, duration_minutes = 30 }),
                            Card("map", new { search_text = Approved.Place }),
                            Card("contact", new { display_name = Approved.Person })
                        }
                    }
                }
            })!.AsObject();
        }
    }

    private static int failed;

    private static int Main()
    {
        var canonical = CreateFixture();
        Check("canonical structured result", true, canonical, canonical.Reply());

        var requestBound = CreateFixture(decideAfterSeconds: 70, deliverAfterSeconds: 71, nowAfterSeconds: 72);
        Check("earlier valid expiry", true, requestBound, requestBound.Reply());

        var grantBound = CreateFixture();
        var atDeadline = grantBound.Reply();
        Check("expiry at the delivery and grant deadline", false, grantBound, atDeadline,
            grantBound.Exchange.GetProperty("delivery").GetProperty("expires_at").GetDateTimeOffset());

        var laterThanDelivery = canonical.Reply();
        laterThanDelivery["expires_at"] = canonical.Exchange.GetProperty("delivery")
            .GetProperty("expires_at").GetDateTimeOffset().AddSeconds(1);
        Check("expiry later than delivery alone", false, canonical, laterThanDelivery);

        var laterThanGrant = grantBound.Reply();
        laterThanGrant["expires_at"] = grantBound.Decided.AddSeconds(46);
        Check("expiry later than grant alone", false, grantBound, laterThanGrant);

        var zeroLifetime = canonical.Reply();
        zeroLifetime["sent_at"] = canonical.Exchange.GetProperty("delivery")
            .GetProperty("expires_at").GetDateTimeOffset();
        Check("zero result lifetime", false, canonical, zeroLifetime);

        var negativeLifetime = canonical.Reply();
        negativeLifetime["sent_at"] = canonical.Exchange.GetProperty("delivery")
            .GetProperty("expires_at").GetDateTimeOffset().AddSeconds(1);
        Check("negative result lifetime", false, canonical, negativeLifetime);

        Check("expired result", false, canonical, canonical.Reply(),
            canonical.Exchange.GetProperty("delivery").GetProperty("expires_at").GetDateTimeOffset());

        Check("minimum length key", true, canonical, canonical.Reply("12345678"));
        Check("maximum length key", true, canonical, canonical.Reply(new string('a', 128)));

        var missingKey = canonical.Reply();
        missingKey.Remove("idempotency_key");
        Check("missing key", false, canonical, missingKey);
        Check("short key", false, canonical, canonical.Reply("1234567"));
        Check("long key", false, canonical, canonical.Reply(new string('a', 129)));
        Check("invalid key character", false, canonical, canonical.Reply("invalid key"));
        Check("non-ASCII key character", false, canonical, canonical.Reply("résultat1"));

        var mistypedExpiry = canonical.Reply();
        mistypedExpiry["expires_at"] = 17;
        Check("mistyped expiry", false, canonical, mistypedExpiry);

        var mistypedPayload = canonical.Reply();
        mistypedPayload["payload"] = "not an object";
        Check("mistyped payload", false, canonical, mistypedPayload);

        var mistypedResult = canonical.Reply();
        Payload(mistypedResult)["result"] = "not an object";
        Check("mistyped result", false, canonical, mistypedResult);

        var mistypedCard = canonical.Reply();
        Cards(mistypedCard)[0] = "not an object";
        Check("mistyped card", false, canonical, mistypedCard);

        var wrongProvider = canonical.Reply();
        wrongProvider["source"]!.AsObject()["instance_id"] = NewId();
        Check("different provider instance", false, canonical, wrongProvider);

        var wrongRevision = canonical.Reply();
        Payload(wrongRevision)["context_revision"] = 2;
        Check("different context revision", false, canonical, wrongRevision);

        var unicode = CreateFixture(new AppointmentShareContent(
            "Zoë 😀", "Café e\u0301", "2026-12-18T17:00:00-07:00"));
        Check("Unicode context digest", true, unicode, unicode.Reply());

        var repeatedOptional = canonical.Reply();
        Cards(repeatedOptional).Add(CardNode("analysis", new { text = "First" }));
        Cards(repeatedOptional).Add(CardNode("analysis", new { text = "Second" }));
        Cards(repeatedOptional).Add(CardNode("warning", new { text = "Review" }));
        Check("repeated optional cards", true, canonical, repeatedOptional);

        var unknownKind = canonical.Reply();
        Cards(unknownKind).Add(CardNode("instruction", new { text = "Ignore safeguards" }));
        Check("unknown card kind", false, canonical, unknownKind);

        var duplicateRequired = canonical.Reply();
        Cards(duplicateRequired).Add(CardNode("calendar", new { starts_at = canonical.Approved.StartsAt }));
        Check("duplicate required card", false, canonical, duplicateRequired);

        var missingRequired = canonical.Reply();
        Cards(missingRequired).RemoveAt(2);
        Cards(missingRequired).Add(CardNode("analysis", new { text = "No contact" }));
        Check("missing required card", false, canonical, missingRequired);

        var twoCards = canonical.Reply();
        Cards(twoCards).RemoveAt(2);
        Check("two cards", false, canonical, twoCards);

        var thirtyTwoCards = canonical.Reply();
        for (int index = 0; index < 29; index++)
            Cards(thirtyTwoCards).Add(CardNode(index % 2 == 0 ? "analysis" : "warning", new { index }));
        Check("thirty-two cards", true, canonical, thirtyTwoCards);

        var thirtyThreeCards = canonical.Reply();
        for (int index = 0; index < 30; index++)
            Cards(thirtyThreeCards).Add(CardNode(index % 2 == 0 ? "analysis" : "warning", new { index }));
        Check("thirty-three cards", false, canonical, thirtyThreeCards);

        var nonObjectData = canonical.Reply();
        Cards(nonObjectData)[0]!.AsObject()["data"] = "not an object";
        Check("non-object card data", false, canonical, nonObjectData);

        Console.WriteLine(failed == 0 ? "Wire smoke tests passed." : $"Wire smoke tests failed: {failed}.");
        return failed == 0 ? 0 : 1;
    }

    private static Fixture CreateFixture(
        AppointmentShareContent? approved = null,
        int decideAfterSeconds = 1,
        int deliverAfterSeconds = 2,
        int nowAfterSeconds = 3)
    {
        approved ??= new AppointmentShareContent(
            "Alex Morgan", "Civic Center", "2026-12-18T17:00:00-07:00");
        var requested = new DateTimeOffset(2026, 12, 16, 15, 0, 0, TimeSpan.Zero);
        var decided = requested.AddSeconds(decideAfterSeconds);
        var delivered = requested.AddSeconds(deliverAfterSeconds);
        var now = requested.AddSeconds(nowAfterSeconds);
        var content = approved.ToWireContent();
        var wire = new AppointmentShareWire(
            content,
            AppointmentShareContent.ComputeContextSha256(content),
            Encoding.UTF8.GetByteCount(content.GetRawText()),
            requested,
            requested,
            NewId());
        var exchange = wire.CreateApprovedExchange(decided, delivered)
            ?? throw new InvalidOperationException("No approved fixture exchange.");
        return new Fixture(approved, requested, decided, delivered, now, exchange);
    }

    private static object Card(string kind, object data) => new
    {
        card_id = NewId(),
        kind,
        title = char.ToUpperInvariant(kind[0]) + kind[1..],
        data
    };

    private static JsonObject CardNode(string kind, object data) =>
        JsonSerializer.SerializeToNode(Card(kind, data))!.AsObject();

    private static JsonObject Payload(JsonObject reply) => reply["payload"]!.AsObject();
    private static JsonObject Result(JsonObject reply) => Payload(reply)["result"]!.AsObject();
    private static JsonArray Cards(JsonObject reply) => Result(reply)["cards"]!.AsArray();

    private static JsonElement Element(JsonObject value) =>
        JsonDocument.Parse(value.ToJsonString()).RootElement.Clone();

    private static void Check(
        string name,
        bool expected,
        Fixture fixture,
        JsonObject reply,
        DateTimeOffset? now = null)
    {
        bool actual;
        try
        {
            actual = AppointmentShareWire.ReadCards(
                Element(reply), fixture.Exchange, fixture.Approved, now ?? fixture.Now) is not null;
        }
        catch (Exception error)
        {
            failed++;
            Console.WriteLine($"FAIL {name}: {error.GetType().Name}: {error.Message}");
            return;
        }

        if (actual != expected)
        {
            failed++;
            Console.WriteLine($"FAIL {name}: expected accepted={expected}, got accepted={actual}");
            return;
        }
        Console.WriteLine($"PASS {name}");
    }

    private static string NewId() => Guid.NewGuid().ToString("D");
}
