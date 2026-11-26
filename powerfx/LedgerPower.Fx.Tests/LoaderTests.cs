using Xunit;

namespace LedgerPower.Fx.Tests;

public sealed class LoaderTests : IDisposable
{
    private const string Good = """
        name: Probe
        result: number
        inputs:
          a: number
        formula: "a"
        cases:
          - name: one
            inputs: {a: 1}
            expected: 1
        """;

    private const string Keys =
        "p: the file must have exactly the keys name, result, inputs, formula, cases";

    private const string Odd =
        "p: formula has a comment, a quoted name, interpolation or non-ASCII code";

    private const string Calls = "p: formula may call only Blank, DateDiff, If, IsBlank, Lower, Or";

    private readonly string folder = Directory.CreateTempSubdirectory("fx").FullName;

    public void Dispose() => Directory.Delete(folder, recursive: true);

    private static string Changed(string from, string to)
    {
        Assert.Contains(from, Good);
        return Good.Replace(from, to);
    }

    private static void Refused(string text, string message)
    {
        var error = Assert.Throws<LoadException>(() => FormulaLoader.Parse(text, "p"));
        Assert.Equal(message, error.Message);
    }

    [Fact]
    public void TheGoodSampleLoads()
    {
        var file = FormulaLoader.Parse(Good, "p");
        Assert.Equal("Probe", file.Name);
        Assert.Equal(1m, file.Cases.Single().Inputs["a"]);
    }

    [Theory]
    [InlineData("name: Probe", "name: Probe\nextra: 1", Keys)]
    [InlineData("name: Probe", "other: Probe", Keys)]
    [InlineData("name: Probe", "? [a]\n: Probe", Keys)]
    [InlineData("name: Probe", "name: a b", "p: name must be 1 to 32 letters or digits")]
    [InlineData("name: Probe", "name: [a]", "p: name must be text that is not blank")]
    [InlineData("name: Probe", "name: \" \"", "p: name must be text that is not blank")]
    [InlineData("result: number", "result: date", "p: result must be one of number, text, boolean")]
    [InlineData("  a: number", "  a: money", "p: an input type must be one of date, number, text")]
    [InlineData("  a: number", "  a b: number", "p: an input name must be 1 to 32 letters or digits")]
    [InlineData("inputs:\n  a: number", "inputs: {}", "p: inputs must be a mapping with at least one entry")]
    [InlineData("inputs:\n  a: number", "inputs: 3", "p: inputs must be a mapping with at least one entry")]
    [InlineData("formula: \"a\"", "formula: \"\"", "p: formula must be text that is not blank")]
    [InlineData("  - name: one", "  - nom: one", "p: case 1 must have exactly the keys name, inputs, expected")]
    [InlineData("  - name: one", "  - name: [one]", "p: case 1 name must be text that is not blank")]
    [InlineData("inputs: {a: 1}", "inputs: {b: 1}", "p: case 1 inputs must have exactly the keys a")]
    [InlineData("inputs: {a: 1}", "inputs: {a: 1, b: 1}", "p: case 1 inputs must have exactly the keys a")]
    [InlineData("expected: 1", "expected: [1]", "p: case 1 expected must be one value")]
    [InlineData("inputs: {a: 1}", "inputs: {a: 1.5}", "p: case 1 input a is not a number value")]
    [InlineData("inputs: {a: 1}", "inputs: {a: 01}", "p: case 1 input a is not a number value")]
    [InlineData("inputs: {a: 1}", "inputs: {a: 1_0}", "p: case 1 input a is not a number value")]
    [InlineData("inputs: {a: 1}", "inputs: {a: \"1\"}", "p: case 1 input a is not a number value")]
    [InlineData("inputs: {a: 1}", "inputs: {a: 1000000000000000}", "p: case 1 input a is not a number value")]
    [InlineData("expected: 1", "expected: one", "p: case 1 expected is not a number value")]
    [InlineData("formula: \"a\"", "formula: \"Today()\"", Calls)]
    [InlineData("formula: \"a\"", "formula: \"Now ()\"", Calls)]
    [InlineData("formula: \"a\"", "formula: \"If(a > 0, UTCToday(), a)\"", Calls)]
    [InlineData("formula: \"a\"", "formula: \"Today/**/()\"", Odd)]
    [InlineData("formula: \"a\"", "formula: \"a // note\"", Odd)]
    [InlineData("formula: \"a\"", "formula: \"'Today'()\"", Odd)]
    [InlineData("formula: \"a\"", "formula: '$\"{Today()}\"'", Odd)]
    [InlineData("formula: \"a\"", "formula: \"a\\u00e9\"", Odd)]
    [InlineData("formula: \"a\"", "formula: &x \"a\"", "p: anchors, aliases and tags are not allowed")]
    [InlineData("formula: \"a\"", "formula: !!str a", "p: anchors, aliases and tags are not allowed")]
    [InlineData("formula: \"a\"", "formula: *x", "p: anchors, aliases and tags are not allowed")]
    [InlineData("formula: \"a\"", "formula: [[[[[[[a]]]]]]]", "p: values nest at most 4 deep")]
    [InlineData("name: Probe", "name: Probe\nname: Probe", "p: bad YAML at line 2")]
    [InlineData("inputs: {a: 1}", "inputs: {#a: 1}", "p: bad YAML")]
    [InlineData("formula: \"a\"", "formula: \"a", "p: bad YAML at line 5")]
    public void ABrokenFileIsALoadError(string from, string to, string message)
    {
        Refused(Changed(from, to), message);
    }

    [Theory]
    [InlineData("inputs: {a: 1}", "inputs: {a: [1]}", "p: values nest at most 4 deep")]
    [InlineData("name: Probe", "name: abcdefghijklmnopqrstuvwxyz1234567", "p: name must be 1 to 32 letters or digits")]
    public void OnePastALimitIsALoadError(string from, string to, string message)
    {
        Refused(Changed(from, to), message);
    }

    [Theory]
    [InlineData("name: Probe", "name: abcdefghijklmnopqrstuvwxyz123456")]
    [InlineData("inputs: {a: 1}", "inputs: {a: 999999999999999}")]
    [InlineData("inputs: {a: 1}", "inputs: {a: -999999999999999}")]
    public void AValueAtALimitLoads(string from, string to)
    {
        Assert.NotNull(FormulaLoader.Parse(Changed(from, to), "p"));
    }

    [Theory]
    [InlineData("", "p: the file must hold one document")]
    [InlineData("a: 1\n---\nb: 2\n", "p: the file must hold one document")]
    [InlineData("[1]", Keys)]
    public void ABrokenDocumentIsALoadError(string text, string message)
    {
        Refused(text, message);
    }

    [Fact]
    public void AnEmptyCaseListIsALoadError()
    {
        var text = Good[..Good.IndexOf("cases:", StringComparison.Ordinal)] + "cases: []\n";
        Refused(text, "p: cases must be a list with at least one entry");
    }

    [Fact]
    public void ARepeatedCaseNameIsALoadError()
    {
        var text = Good + "\n  - name: ONE\n    inputs: {a: 2}\n    expected: 2\n";
        Refused(text, "p: a case name repeats");
    }

    [Fact]
    public void ValuesOfEveryKindAreTyped()
    {
        var text = """
            name: Probe
            result: boolean
            inputs: {d: date, t: text}
            formula: "true"
            cases:
              - name: one
                inputs: {d: 2026-02-28, t: "null"}
                expected: false
            """;
        var item = FormulaLoader.Parse(text, "p").Cases.Single();
        Assert.Equal(new DateOnly(2026, 2, 28), item.Inputs["d"]);
        Assert.Equal("null", item.Inputs["t"]);
        Assert.Equal(false, item.Expected);
    }

    [Theory]
    [InlineData("{d: 2026-02-29, t: \"x\"}", "false", "p: case 1 input d is not a date value")]
    [InlineData("{d: null, t: x}", "false", "p: case 1 input t is not a text value")]
    [InlineData("{d: null, t: null}", "\"false\"", "p: case 1 expected is not a boolean value")]
    public void AWrongKindOfValueIsALoadError(string inputs, string expected, string message)
    {
        var text = "name: Probe\nresult: boolean\ninputs: {d: date, t: text}\nformula: \"true\"\n"
            + $"cases:\n  - name: one\n    inputs: {inputs}\n    expected: {expected}\n";
        Refused(text, message);
    }

    [Fact]
    public void TextInsideQuotesIsNotReadAsACall()
    {
        var file = FormulaLoader.Parse(
            Changed("formula: \"a\"", "formula: 'If(a > 0, \"Today() // x\", \"\")'"), "p");
        Assert.Contains("Today()", file.Formula);
    }

    [Fact]
    public void TheFileNameMustBeTheFormulaName()
    {
        var path = Path.Combine(folder, "Other.fx.yaml");
        File.WriteAllText(path, Good);
        var error = Assert.Throws<LoadException>(() => FormulaLoader.Load(path));
        Assert.Equal("Other.fx.yaml: the file name must be the formula name", error.Message);
    }

    [Fact]
    public void AnOddFileNameIsALoadError()
    {
        var error = Assert.Throws<LoadException>(
            () => FormulaLoader.Load(Path.Combine(folder, "a b.fx.yaml")));
        Assert.Equal("a formula file is named with letters or digits and .fx.yaml", error.Message);
    }

    [Fact]
    public void AMissingFolderIsALoadError()
    {
        var error = Assert.Throws<LoadException>(
            () => FormulaLoader.LoadFolder(Path.Combine(folder, "none")));
        Assert.Equal("the formula folder is missing", error.Message);
    }

    [Fact]
    public void AnEmptyFolderIsALoadError()
    {
        var error = Assert.Throws<LoadException>(() => FormulaLoader.LoadFolder(folder));
        Assert.Equal("the formula folder is empty", error.Message);
    }

    [Theory]
    [InlineData("Probe.fx.yml")]
    [InlineData("Probe.FX.YAML")]
    [InlineData("notes.txt")]
    public void AnUnexpectedFileInTheFolderIsALoadError(string name)
    {
        File.WriteAllText(Path.Combine(folder, name), Good);
        var error = Assert.Throws<LoadException>(() => FormulaLoader.LoadFolder(folder));
        Assert.Equal("the formula folder holds only .fx.yaml files", error.Message);
    }

    [Fact]
    public void ASubfolderIsALoadError()
    {
        Directory.CreateDirectory(Path.Combine(folder, "sub.fx.yaml"));
        var error = Assert.Throws<LoadException>(() => FormulaLoader.LoadFolder(folder));
        Assert.Equal("the formula folder holds only .fx.yaml files", error.Message);
    }

    [Fact]
    public void ATooLargeFileIsALoadError()
    {
        var path = Path.Combine(folder, "big");
        File.WriteAllText(path, new string('a', TextFile.MaxBytes));
        Assert.Equal(TextFile.MaxBytes, TextFile.Read(path).Length);
        File.AppendAllText(path, "a");
        var error = Assert.Throws<LoadException>(() => TextFile.Read(path));
        Assert.Equal("big: the file is larger than 20000 bytes", error.Message);
    }

    [Fact]
    public void ABadOrMissingFileIsALoadError()
    {
        var path = Path.Combine(folder, "bad");
        File.WriteAllBytes(path, [0xff, 0xfe, 0x00]);
        var text = Assert.Throws<LoadException>(() => TextFile.Read(path));
        Assert.Equal("bad: the file is not UTF-8 text", text.Message);
        var none = Assert.Throws<LoadException>(
            () => TextFile.Read(Path.Combine(folder, "none")));
        Assert.Equal("none: cannot read the file", none.Message);
    }

    [Fact]
    public void ALinkIsALoadError()
    {
        var target = Path.Combine(folder, "target");
        File.WriteAllText(target, Good);
        var link = Path.Combine(folder, "link");
        File.CreateSymbolicLink(link, target);
        var error = Assert.Throws<LoadException>(() => TextFile.Read(link));
        Assert.Equal("link: the file is a link", error.Message);
    }

    [Fact]
    public void RandomTextOnlyEverGivesALoadError()
    {
        var random = new Random(20261125);
        const string pieces = "abc:- []{}\n\"'&*!?|>#%@`,.0123";
        var refused = 0;
        for (var round = 0; round < 3000; round++)
        {
            var length = random.Next(1, 60);
            var noise = new string(Enumerable.Range(0, length)
                .Select(_ => pieces[random.Next(pieces.Length)]).ToArray());
            var at = random.Next(Good.Length);
            var text = round % 2 == 0 ? noise : Good[..at] + noise + Good[at..];
            try
            {
                FormulaLoader.Parse(text, "p");
            }
            catch (LoadException)
            {
                refused++;
            }
        }

        Assert.True(refused > 2000);
    }
}
