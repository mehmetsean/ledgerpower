using Xunit;

namespace LedgerPower.Fx.Tests;

public sealed class DocTests
{
    private const string Header = "| Formula | Inputs | Result | Planned v0.2 host |";

    private static List<string[]> Rows()
    {
        var lines = File.ReadAllLines(Path.Combine(Repo.Root, "docs", "spec.md")).ToList();
        var start = lines.IndexOf(Header);
        Assert.True(start >= 0);
        return lines.Skip(start + 2)
            .TakeWhile(line => line.StartsWith('|'))
            .Select(line => line.Trim('|').Split('|').Select(c => c.Trim()).ToArray())
            .ToList();
    }

    [Fact]
    public void TheSpecTableMatchesTheFormulaFiles()
    {
        var expected = FormulaLoader.LoadFolder(Repo.Formulas).Select(f => new[]
        {
            $"`{f.Name}`",
            string.Join(", ", f.Inputs.Select(
                i => $"`{i.Name}` {i.Kind.ToString().ToLowerInvariant()}")),
            f.Result.ToString().ToLowerInvariant(),
        }).ToList();
        var rows = Rows();
        Assert.All(rows, row => Assert.Equal(4, row.Length));
        Assert.All(rows, row => Assert.NotEqual("", row[3]));
        Assert.Equal(expected, rows.Select(row => row[..3]).ToList());
    }
}
