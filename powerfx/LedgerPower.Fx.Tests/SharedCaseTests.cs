using Xunit;

namespace LedgerPower.Fx.Tests;

public sealed class SharedCaseTests
{
    private static FormulaFile Formula(string name) =>
        FormulaLoader.Load(Path.Combine(Repo.Formulas, name + FormulaLoader.Suffix));

    public static TheoryData<string> Names() => new(SharedCases.Load().Cases.Select(c => c.Name));

    [Theory]
    [MemberData(nameof(Names))]
    public async Task DaysAndLabelMatchTheSharedCaseFile(string name)
    {
        var shared = SharedCases.Load();
        var item = shared.Cases.Single(c => c.Name == name);
        var days = await FxHost.EvaluateAsync(
            Formula("DaysPastDue"),
            new Dictionary<string, object?> { ["dueDate"] = item.DueDate, ["asOf"] = item.AsOf });
        Assert.Equal(item.DaysPastDue, days);

        var label = await FxHost.EvaluateAsync(
            Formula("BucketLabel"),
            new Dictionary<string, object?> { ["daysPastDue"] = days });
        Assert.Equal(shared.Labels[item.Bucket], label);
    }

    [Fact]
    public void TheCaseFileReachesEveryLabel()
    {
        var shared = SharedCases.Load();
        Assert.True(shared.Cases.Count >= 10);
        Assert.Equal(5, shared.Labels.Count);
        Assert.Equal(
            shared.Labels.Keys.Order(),
            shared.Cases.Select(c => c.Bucket).Distinct().Order());
    }

    [Theory]
    [InlineData("2024-03-01")]
    [InlineData("2026-03-31")]
    [InlineData("2026-11-02")]
    public async Task DaysEqualTheOffsetForEveryDayAround(string text)
    {
        var asOf = DateOnly.ParseExact(text, "yyyy-MM-dd");
        var formula = Formula("DaysPastDue");
        for (var offset = -400; offset <= 400; offset++)
        {
            var inputs = new Dictionary<string, object?>
            {
                ["dueDate"] = asOf.AddDays(-offset),
                ["asOf"] = asOf,
            };
            Assert.Equal((decimal)offset, await FxHost.EvaluateAsync(formula, inputs));
        }
    }

    [Theory]
    [InlineData("""{"labels": {}, "cases": []}""", "case file: no cases or a bucket with no label")]
    [InlineData(
        """{"labels": {}, "cases": [{"name": "a", "dueDate": "2026-01-01", "asOf": "2026-01-01", "daysPastDue": 0, "bucket": "x"}]}""",
        "case file: no cases or a bucket with no label")]
    [InlineData("{", "case file: bad JSON or wrong shape")]
    [InlineData("[]", "case file: bad JSON or wrong shape")]
    [InlineData("""{"labels": {}}""", "case file: bad JSON or wrong shape")]
    [InlineData("""{"labels": {"a": null}, "cases": []}""", "case file: bad JSON or wrong shape")]
    [InlineData("""{"labels": {}, "labels": {}, "cases": []}""", "case file: bad JSON or wrong shape")]
    [InlineData(
        """{"labels": {}, "cases": [{"name": "a", "dueDate": "1/1/2026"}]}""",
        "case file: bad JSON or wrong shape")]
    public void ABrokenCaseFileIsALoadError(string text, string message)
    {
        var error = Assert.Throws<LoadException>(() => SharedCases.Parse(text));
        Assert.Equal(message, error.Message);
    }
}
