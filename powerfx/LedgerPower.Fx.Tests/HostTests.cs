using System.Globalization;
using Xunit;

namespace LedgerPower.Fx.Tests;

public sealed class HostTests
{
    private static Dictionary<string, object?> Inputs(params (string, object?)[] items) =>
        items.ToDictionary(i => i.Item1, i => i.Item2);

    private static FormulaFile Days(string formula) => new(
        "Probe",
        ValueKind.Number,
        [new("dueDate", ValueKind.Date), new("asOf", ValueKind.Date)],
        formula,
        []);

    private static FormulaFile SamePerson() => FormulaLoader.Load(
        Path.Combine(Repo.Formulas, "SamePersonCheck" + FormulaLoader.Suffix));

    private const string PlainDiff = "DateDiff(dueDate, asOf, TimeUnit.Days)";

    [Fact]
    public async Task AZoneWithAClockChangeLosesADayOnTheInterpreter()
    {
        var zone = TimeZoneInfo.FindSystemTimeZoneById("America/New_York");
        var inputs = Inputs(
            ("dueDate", new DateOnly(2026, 3, 1)), ("asOf", new DateOnly(2026, 3, 31)));
        Assert.Equal(29m, await FxHost.EvaluateAsync(Days(PlainDiff), inputs, zone));
        Assert.Equal(30m, await FxHost.EvaluateAsync(Days(PlainDiff), inputs));
    }

    [Fact]
    public async Task ABlankDateWithoutAGuardStillGivesANumber()
    {
        var inputs = Inputs(("dueDate", null), ("asOf", new DateOnly(2026, 3, 31)));
        var result = await FxHost.EvaluateAsync(Days(PlainDiff), inputs);
        Assert.True(Assert.IsType<decimal>(result) > 40_000m);
    }

    [Fact]
    public async Task LowerCaseFollowsTheCultureOfTheHost()
    {
        var inputs = Inputs(("enteredBy", "I"), ("approver", "i"));
        var turkish = CultureInfo.GetCultureInfo("tr-TR");
        Assert.Equal(true, await FxHost.EvaluateAsync(SamePerson(), inputs));
        Assert.Equal(false, await FxHost.EvaluateAsync(SamePerson(), inputs, culture: turkish));
    }

    [Fact]
    public async Task TheDefaultCultureIsInvariantOnATurkishMachine()
    {
        var before = CultureInfo.CurrentCulture;
        CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("tr-TR");
        try
        {
            var inputs = Inputs(("enteredBy", "I"), ("approver", "i"));
            Assert.Equal(true, await FxHost.EvaluateAsync(SamePerson(), inputs));
        }
        finally
        {
            CultureInfo.CurrentCulture = before;
        }
    }

    [Fact]
    public async Task ADecimalPointIsReadTheSameOnATurkishMachine()
    {
        var before = CultureInfo.CurrentCulture;
        CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("tr-TR");
        try
        {
            var inputs = Inputs(("dueDate", null), ("asOf", null));
            Assert.Equal(1.5m, await FxHost.EvaluateAsync(Days("If(true, 1.5, 0)"), inputs));
        }
        finally
        {
            CultureInfo.CurrentCulture = before;
        }
    }

    [Theory]
    [InlineData("DateDiff(dueDate, missing, TimeUnit.Days)", "Probe: the formula does not type check")]
    [InlineData("\"text\"", "Probe: the formula does not return the declared type")]
    [InlineData("1 / 0", "Probe: the formula gave an error value")]
    public async Task ABadFormulaIsAHostError(string formula, string message)
    {
        var inputs = Inputs(("dueDate", null), ("asOf", null));
        var error = await Assert.ThrowsAsync<FxException>(
            () => FxHost.EvaluateAsync(Days(formula), inputs));
        Assert.Equal(message, error.Message);
    }

    [Fact]
    public async Task AnInputOfAnUnknownTypeIsAHostError()
    {
        var inputs = Inputs(("dueDate", 1.5d), ("asOf", null));
        var error = await Assert.ThrowsAsync<FxException>(
            () => FxHost.EvaluateAsync(Days(PlainDiff), inputs));
        Assert.Equal("an input has a type that is not supported", error.Message);
    }
}
