using System.Diagnostics;
using System.Runtime.Versioning;
using System.Text;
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

    private const string NameRule = "p: name must be 1 to 32 letters or digits, a letter first";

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
    [InlineData("name: Probe", "name: a b", NameRule)]
    [InlineData("name: Probe", "name: [a]", "p: name must be text that is not blank")]
    [InlineData("name: Probe", "name: \" \"", "p: name must be text that is not blank")]
    [InlineData("result: number", "result: date", "p: result must be one of number, text, boolean")]
    [InlineData("  a: number", "  a: money", "p: an input type must be one of date, number, text")]
    [InlineData("  a: number", "  a b: number", "p: an input name must be 1 to 32 letters or digits, a letter first")]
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
    [InlineData("formula: \"a\"", "formula: 'a & \"x'", Odd)]
    [InlineData("formula: \"a\"", "formula: \"a $ 1\"", Odd)]
    [InlineData("name: Probe", "name: 1a", NameRule)]
    [InlineData("inputs: {a: 1}", "inputs: 3", "p: case 1 inputs must have exactly the keys a")]
    [InlineData("inputs: {a: 1}", "inputs: {a: -0}", "p: case 1 input a is not a number value")]
    [InlineData("  a: number", "  a: number\n  a: number", "p: bad YAML at line 5")]
    [InlineData("  a: number", "  a: \"\\UD800FFFF\"", "p: bad YAML")]
    [InlineData("name: Probe", "name: \"\\UFFFFFFFF\"", "p: bad YAML")]
    [InlineData("formula: \"a\"", "formula: !<> a", "p: bad YAML")]
    [InlineData("formula: \"a\"", "formula: !<>", "p: bad YAML")]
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
    [InlineData("name: Probe", "name: abcdefghijklmnopqrstuvwxyz1234567", NameRule)]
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
    [InlineData("a: \"\\UD800FFFF\"", "p: bad YAML")]
    [InlineData("!<> a", "p: bad YAML")]
    [InlineData("a: !<>", "p: bad YAML")]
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
    public void ACaseValueThatIsNotAListIsALoadError()
    {
        var text = Good[..Good.IndexOf("cases:", StringComparison.Ordinal)] + "cases: 3\n";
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

    [Theory]
    [InlineData("a b.fx.yaml")]
    [InlineData("abcdefghijklmnopqrstuvwxyz1234567.fx.yaml")]
    public void AnOddFileNameIsALoadError(string name)
    {
        var error = Assert.Throws<LoadException>(
            () => FormulaLoader.Load(Path.Combine(folder, name)));
        Assert.Equal("a formula file is named with letters or digits and .fx.yaml", error.Message);
    }

    [Fact]
    public void AMissingFolderIsALoadError()
    {
        var error = Assert.Throws<LoadException>(
            () => FormulaLoader.LoadFolder(Path.Combine(folder, "none")));
        Assert.Equal("the formula folder is missing", error.Message);
    }

    [Theory]
    [InlineData("")]
    [InlineData("/")]
    [InlineData("/.")]
    public void ALinkedFolderIsALoadError(string ending)
    {
        var target = Path.Combine(folder, "target");
        Directory.CreateDirectory(target);
        File.WriteAllText(Path.Combine(target, "Probe.fx.yaml"), Good);
        Assert.Single(FormulaLoader.LoadFolder(target + ending));
        var link = Path.Combine(folder, "link");
        Directory.CreateSymbolicLink(link, target);
        var error = Assert.Throws<LoadException>(() => FormulaLoader.LoadFolder(link + ending));
        Assert.Equal("the formula folder is a link", error.Message);
    }

    [Fact]
    public void AFolderBelowALinkedParentLoads()
    {
        var target = Path.Combine(folder, "target", "formulas");
        Directory.CreateDirectory(target);
        File.WriteAllText(Path.Combine(target, "Probe.fx.yaml"), Good);
        var link = Path.Combine(folder, "link");
        Directory.CreateSymbolicLink(link, Path.Combine(folder, "target"));
        Assert.Single(FormulaLoader.LoadFolder(Path.Combine(link, "formulas")));
    }

    [Fact]
    [UnsupportedOSPlatform("windows")]
    public void AnUnreadableFolderIsALoadError()
    {
        var closed = Path.Combine(folder, "closed");
        Directory.CreateDirectory(closed, UnixFileMode.None);
        try
        {
            var error = Assert.Throws<LoadException>(() => FormulaLoader.LoadFolder(closed));
            Assert.Equal("cannot read the formula folder", error.Message);
        }
        finally
        {
            File.SetUnixFileMode(closed, UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
        }
    }

    [Fact]
    public void AnEmptyFolderIsALoadError()
    {
        var error = Assert.Throws<LoadException>(() => FormulaLoader.LoadFolder(folder));
        Assert.Equal("the formula folder is empty", error.Message);
    }

    [Fact]
    public void AFinderFileInTheFolderIsSkipped()
    {
        File.WriteAllText(Path.Combine(folder, "Probe.fx.yaml"), Good);
        File.WriteAllText(Path.Combine(folder, ".DS_Store"), "x");
        Assert.Single(FormulaLoader.LoadFolder(folder));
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
    [UnsupportedOSPlatform("windows")]
    public void AnUnreadableFileIsALoadError()
    {
        var path = Path.Combine(folder, "closed");
        File.WriteAllText(path, Good);
        File.SetUnixFileMode(path, UnixFileMode.None);
        var error = Assert.Throws<LoadException>(() => TextFile.Read(path));
        Assert.Equal("closed: cannot read the file", error.Message);
    }

    [Fact]
    public void AFolderReadAsAFileIsALoadError()
    {
        var path = Path.Combine(folder, "sub");
        Directory.CreateDirectory(path);
        var error = Assert.Throws<LoadException>(() => TextFile.Read(path));
        Assert.Equal("sub: cannot read the file", error.Message);
    }

    [Fact]
    public async Task APipeIsRefusedWithoutBlocking()
    {
        var path = Path.Combine(folder, "Probe.fx.yaml");
        using (var make = Process.Start("mkfifo", [path]))
        {
            await make.WaitForExitAsync(TestContext.Current.CancellationToken);
            Assert.Equal(0, make.ExitCode);
        }

        var read = Task.Run(() => FormulaLoader.LoadFolder(folder), TestContext.Current.CancellationToken);
        var error = await Assert.ThrowsAsync<LoadException>(() => read.WaitAsync(
            TimeSpan.FromSeconds(10), TestContext.Current.CancellationToken));
        Assert.Equal("Probe.fx.yaml: the file is empty or not a regular file", error.Message);
    }

    [Theory]
    [InlineData("empty")]
    [InlineData("/dev/null")]
    public void AnEmptyFileOrADeviceIsALoadError(string name)
    {
        var path = Path.Combine(folder, name);
        if (name == "empty")
        {
            File.WriteAllText(path, "");
        }

        var error = Assert.Throws<LoadException>(() => TextFile.Read(path));
        var file = Path.GetFileName(path);
        Assert.Equal($"{file}: the file is empty or not a regular file", error.Message);
    }

    [Fact]
    public void AFormulaFileWithAByteOrderMarkLoads()
    {
        var path = Path.Combine(folder, "Probe.fx.yaml");
        File.WriteAllText(path, Good, new UTF8Encoding(encoderShouldEmitUTF8Identifier: true));
        Assert.Equal(0xef, File.ReadAllBytes(path)[0]);
        Assert.Equal("Probe", FormulaLoader.Load(path).Name);
        Assert.Equal(Good, TextFile.Read(path));
    }

    [Fact]
    public void OnlyOneByteOrderMarkIsDropped()
    {
        var path = Path.Combine(folder, "two");
        File.WriteAllBytes(path, [0xef, 0xbb, 0xbf, 0xef, 0xbb, 0xbf, 0x61]);
        Assert.Equal("\ufeffa", TextFile.Read(path));
    }

    [Fact]
    public void ACaseFileWithAByteOrderMarkLoads()
    {
        var path = Path.Combine(folder, "cases.json");
        var text = File.ReadAllText(SharedCases.FilePath);
        File.WriteAllText(path, text, new UTF8Encoding(encoderShouldEmitUTF8Identifier: true));
        Assert.Equal(0xef, File.ReadAllBytes(path)[0]);
        Assert.NotEmpty(SharedCases.Parse(TextFile.Read(path)).Cases);
    }

    [Fact]
    public void APathWithANulIsALoadError()
    {
        var error = Assert.Throws<LoadException>(
            () => TextFile.Read(Path.Combine(folder + "\0", "none")));
        Assert.Equal("none: cannot read the file", error.Message);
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

    internal static readonly string[] Pieces =
    [
        "a", "b", "c", ":", ": ", "-", " ", "[", "]", "{", "}", "\n", "\"", "'", "&", "*",
        "!", "?", "|", ">", "<", "#", "%", "@", "`", ",", ".", "0", "1", "2", "3",
        "\\", "\t", "\r", "\0", "\u00e9", "\u0085", "\u2028", "\ufeff", "\ud83d\ude00", "\ud800",
        "\\x", "\\u", "\\U", "\\UD800", "\\UFFFF", "FFFF", "\"\\U", "!<", "!<>", "!!", "!a!", "%TAG ", "%YAML ",
        "---", "...", "<<", "~", "null",
    ];

    [Theory]
    [InlineData(1)]
    [InlineData(2)]
    [InlineData(3)]
    public void RandomTextOnlyEverGivesALoadError(int seed)
    {
        var random = new Random(seed);
        var refused = 0;
        for (var round = 0; round < 20_000; round++)
        {
            var length = random.Next(1, 30);
            var noise = string.Concat(Enumerable.Range(0, length)
                .Select(_ => Pieces[random.Next(Pieces.Length)]));
            var at = random.Next(Good.Length);
            var text = (round % 4) switch
            {
                0 => noise,
                1 => Good[..at] + noise + Good[at..],
                2 => Changed("formula: \"a\"", "formula: \"" + noise + "\""),
                _ => Changed("formula: \"a\"", "formula: " + noise),
            };
            try
            {
                FormulaLoader.Parse(text, "p");
            }
            catch (LoadException)
            {
                refused++;
            }
        }

        Assert.True(refused > 15_000);
    }
}
