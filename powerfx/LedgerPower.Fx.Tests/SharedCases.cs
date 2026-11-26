using System.Globalization;
using System.Text.Json;

namespace LedgerPower.Fx.Tests;

public sealed record AgingCase(
    string Name, DateOnly DueDate, DateOnly AsOf, decimal DaysPastDue, string Bucket);

public sealed record AgingCases(
    IReadOnlyDictionary<string, string> Labels,
    IReadOnlyList<AgingCase> Cases,
    IReadOnlyList<string> RefusedDates);

public static class SharedCases
{
    public static string FilePath => Path.Combine(Repo.Root, "tests", "aging-cases.json");

    public static AgingCases Load() => Parse(TextFile.Read(FilePath));

    public static AgingCases Parse(string text)
    {
        try
        {
            var options = new JsonDocumentOptions { AllowDuplicateProperties = false };
            using var document = JsonDocument.Parse(text, options);
            var root = document.RootElement;
            var labels = root.GetProperty("labels").EnumerateObject()
                .ToDictionary(p => p.Name, p => Text(p.Value));
            var cases = root.GetProperty("cases").EnumerateArray().Select(Case).ToList();
            if (cases.Count == 0 || cases.Any(c => !labels.ContainsKey(c.Bucket)))
            {
                throw new LoadException("case file: no cases or a bucket with no label");
            }

            var refused = root.TryGetProperty("refusedDates", out var list)
                ? list.EnumerateArray().Select(Text).ToList()
                : [];
            return new AgingCases(labels, cases, refused);
        }
        catch (Exception error) when (error
            is JsonException or KeyNotFoundException or InvalidOperationException or FormatException
            or ArgumentException)
        {
            throw new LoadException("case file: bad JSON or wrong shape");
        }
    }

    private static AgingCase Case(JsonElement item) => new(
        Text(item.GetProperty("name")),
        Day(item.GetProperty("dueDate")),
        Day(item.GetProperty("asOf")),
        item.GetProperty("daysPastDue").GetInt32(),
        Text(item.GetProperty("bucket")));

    private static string Text(JsonElement item) =>
        item.GetString() ?? throw new FormatException();

    private static DateOnly Day(JsonElement item) =>
        DateOnly.ParseExact(Text(item), "yyyy-MM-dd", CultureInfo.InvariantCulture);
}
