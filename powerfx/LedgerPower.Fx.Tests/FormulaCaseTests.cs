using Xunit;

namespace LedgerPower.Fx.Tests;

public sealed class FormulaCaseTests
{
    private static IReadOnlyList<FormulaFile> Files => FormulaLoader.LoadFolder(Repo.Formulas);

    public static TheoryData<string, int> Cases()
    {
        var data = new TheoryData<string, int>();
        foreach (var file in Files)
        {
            for (var index = 0; index < file.Cases.Count; index++)
            {
                data.Add(file.Name, index);
            }
        }

        return data;
    }

    [Theory]
    [MemberData(nameof(Cases))]
    public async Task EveryCaseInTheFormulaFilesPasses(string name, int index)
    {
        var file = Files.Single(f => f.Name == name);
        var item = file.Cases[index];
        var result = await FxHost.EvaluateAsync(file, item.Inputs);
        Assert.Equal(item.Expected, result);
    }

    [Fact]
    public void TheFolderHoldsTheFourFormulas()
    {
        Assert.Equal(
            ["BucketLabel", "DaysPastDue", "NeedsApproval", "SamePersonCheck"],
            Files.Select(f => f.Name));
    }

    [Fact]
    public void EveryFormulaHasABlankInputCase()
    {
        Assert.All(Files, file => Assert.Contains(
            file.Cases, c => c.Inputs.Values.Any(v => v is null)));
    }

    [Fact]
    public void TheAsOfDateIsAnInput()
    {
        var file = Files.Single(f => f.Name == "DaysPastDue");
        Assert.Contains(new FormulaInput("asOf", ValueKind.Date), file.Inputs);
    }
}
