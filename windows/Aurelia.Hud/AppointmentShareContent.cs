using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

internal sealed record AppointmentShareContent(string Person, string Place, string StartsAt)
{
    private static readonly UTF8Encoding StrictUtf8 = new(false, true);

    public static AppointmentShareContent? Capture(
        string person, string place, DateOnly date, TimeOnly time, TimeZoneInfo zone)
    {
        if (string.IsNullOrWhiteSpace(person) || string.IsNullOrWhiteSpace(place))
            return null;

        try
        {
            StrictUtf8.GetByteCount(person);
            StrictUtf8.GetByteCount(place);
        }
        catch (EncoderFallbackException)
        {
            return null;
        }

        var local = date.ToDateTime(time, DateTimeKind.Unspecified);
        if (zone.IsInvalidTime(local) || zone.IsAmbiguousTime(local))
            return null;

        var offset = zone.GetUtcOffset(local);
        var utcTicks = local.Ticks - offset.Ticks;
        if (utcTicks < DateTime.MinValue.Ticks || utcTicks > DateTime.MaxValue.Ticks)
            return null;

        var startsAt = new DateTimeOffset(local, offset)
            .ToString("yyyy-MM-dd'T'HH:mm:ss.FFFFFFFzzz", CultureInfo.InvariantCulture);
        return new AppointmentShareContent(person, place, startsAt);
    }

    public JsonElement ToWireContent() => JsonSerializer.SerializeToElement(new
    {
        schema_id = "aurelia.context.window-entities.v1",
        untrusted = true,
        data = new
        {
            entities = new[] { new { kind = "appointment", person = Person, place = Place, starts_at = StartsAt } }
        }
    });

    public static string ComputeContextSha256(JsonElement content)
    {
        var canonical = new StringBuilder();
        AppendJson(content, canonical);
        return Convert.ToHexStringLower(SHA256.HashData(StrictUtf8.GetBytes(canonical.ToString())));
    }

    private static void AppendJson(JsonElement value, StringBuilder output)
    {
        switch (value.ValueKind)
        {
            case JsonValueKind.Object:
                output.Append('{');
                string? previous = null;
                foreach (var property in value.EnumerateObject().OrderBy(property => property.Name, StringComparer.Ordinal))
                {
                    if (property.Name == previous)
                        throw new InvalidDataException("Duplicate JSON property.");
                    if (previous is not null) output.Append(',');
                    AppendString(property.Name, output);
                    output.Append(':');
                    AppendJson(property.Value, output);
                    previous = property.Name;
                }
                output.Append('}');
                break;
            case JsonValueKind.Array:
                output.Append('[');
                bool first = true;
                foreach (var item in value.EnumerateArray())
                {
                    if (!first) output.Append(',');
                    AppendJson(item, output);
                    first = false;
                }
                output.Append(']');
                break;
            case JsonValueKind.String:
                AppendString(value.GetString()!, output);
                break;
            case JsonValueKind.True:
            case JsonValueKind.False:
                output.Append(value.GetBoolean() ? "true" : "false");
                break;
            default:
                throw new InvalidDataException($"Unsupported appointment JSON value: {value.ValueKind}");
        }
    }

    private static void AppendString(string value, StringBuilder output)
    {
        output.Append('"');
        foreach (char character in value)
        {
            string? escape = character switch
            {
                '"' => "\\\"",
                '\\' => "\\\\",
                '\b' => "\\b",
                '\t' => "\\t",
                '\n' => "\\n",
                '\f' => "\\f",
                '\r' => "\\r",
                _ => null,
            };
            if (escape is not null)
                output.Append(escape);
            else if (character < ' ')
                output.Append("\\u").Append(((int)character).ToString("x4", CultureInfo.InvariantCulture));
            else
                output.Append(character);
        }
        output.Append('"');
    }
}
