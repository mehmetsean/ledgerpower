using System.Globalization;
using System.Text.RegularExpressions;
using YamlDotNet.Core;
using YamlDotNet.Core.Events;
using YamlDotNet.RepresentationModel;

namespace LedgerPower.Fx.Tests;

public static partial class FormulaLoader
{
    public const string Suffix = ".fx.yaml";
    public const int MaxDepth = 4;

    public static IReadOnlyList<string> Functions { get; } =
        ["Blank", "DateDiff", "If", "IsBlank", "Lower", "Or"];

    public static IReadOnlyList<FormulaFile> LoadFolder(string folder)
    {
        if (!Directory.Exists(folder))
        {
            throw new LoadException("the formula folder is missing");
        }

        var full = Path.TrimEndingDirectorySeparator(Path.GetFullPath(folder));
        if (new DirectoryInfo(full).LinkTarget is not null)
        {
            throw new LoadException("the formula folder is a link");
        }

        var entries = Entries(full);
        if (entries.Count == 0)
        {
            throw new LoadException("the formula folder is empty");
        }

        if (entries.Any(e => !e.EndsWith(Suffix, StringComparison.Ordinal) || Directory.Exists(e)))
        {
            throw new LoadException($"the formula folder holds only {Suffix} files");
        }

        return entries.Select(Load).ToList();
    }

    private static List<string> Entries(string folder)
    {
        try
        {
            return Directory.GetFileSystemEntries(folder)
                .Where(e => !IsFinderFile(e))
                .Order(StringComparer.Ordinal)
                .ToList();
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            throw new LoadException("cannot read the formula folder");
        }
    }

    private static bool IsFinderFile(string path)
    {
        var file = new FileInfo(path);
        return file.Name == ".DS_Store" && file.Exists && file.LinkTarget is null;
    }

    public static FormulaFile Load(string path)
    {
        var file = Path.GetFileName(path);
        if (!FilePattern().IsMatch(file))
        {
            throw new LoadException($"a formula file is named with letters or digits and {Suffix}");
        }

        var formula = Parse(TextFile.Read(path), file);
        if (file != formula.Name + Suffix)
        {
            throw new LoadException($"{file}: the file name must be the formula name");
        }

        return formula;
    }

    public static FormulaFile Parse(string text, string file)
    {
        try
        {
            CheckEvents(text, file);
            var stream = new YamlStream();
            stream.Load(new StringReader(text));
            return Read(stream.Documents[0].RootNode, file);
        }
        catch (YamlException error)
        {
            throw new LoadException($"{file}: bad YAML at line {error.Start.Line}");
        }
        catch (Exception error) when (error is InvalidOperationException or ArgumentException)
        {
            throw new LoadException($"{file}: bad YAML");
        }
    }

    private static void CheckEvents(string text, string file)
    {
        var parser = new Parser(new StringReader(text));
        var depth = 0;
        var documents = 0;
        while (parser.MoveNext())
        {
            var current = parser.Current;
            if (current is AnchorAlias
                || current is NodeEvent node && (!node.Anchor.IsEmpty || !node.Tag.IsEmpty))
            {
                throw new LoadException($"{file}: anchors, aliases and tags are not allowed");
            }

            documents += current is DocumentStart ? 1 : 0;
            depth += current?.NestingIncrease ?? 0;
            if (current is MappingStart or SequenceStart && depth > MaxDepth + 2)
            {
                throw new LoadException($"{file}: values nest at most {MaxDepth} deep");
            }
        }

        if (documents != 1)
        {
            throw new LoadException($"{file}: the file must hold one document");
        }
    }

    private static FormulaFile Read(YamlNode root, string file)
    {
        var top = Fields(root, file, "the file", ["name", "result", "inputs", "formula", "cases"]);
        var name = Name(top["name"], file, "name");
        var result = Kind(top["result"], file, "result", ValueKind.Number, ValueKind.Text, ValueKind.Boolean);
        if (top["inputs"] is not YamlMappingNode declared || declared.Children.Count == 0)
        {
            throw new LoadException($"{file}: inputs must be a mapping with at least one entry");
        }

        var inputs = declared.Children
            .Select(pair => new FormulaInput(
                Name(pair.Key, file, "an input name"),
                Kind(pair.Value, file, "an input type", ValueKind.Date, ValueKind.Number, ValueKind.Text)))
            .ToList();
        var formula = Scalar(top["formula"], file, "formula");
        CheckFormula(formula, file);
        if (top["cases"] is not YamlSequenceNode list || list.Children.Count == 0)
        {
            throw new LoadException($"{file}: cases must be a list with at least one entry");
        }

        var cases = list.Children
            .Select((node, index) => Case(node, inputs, result, file, $"case {index + 1}"))
            .ToList();
        if (cases.Select(c => c.Name).Distinct(StringComparer.OrdinalIgnoreCase).Count() != cases.Count)
        {
            throw new LoadException($"{file}: a case name repeats");
        }

        return new FormulaFile(name, result, inputs, formula, cases);
    }

    private static FormulaCase Case(
        YamlNode node, List<FormulaInput> inputs, ValueKind result, string file, string where)
    {
        var fields = Fields(node, file, where, ["name", "inputs", "expected"]);
        var name = Scalar(fields["name"], file, $"{where} name");
        var names = inputs.Select(i => i.Name).ToArray();
        var given = Fields(fields["inputs"], file, $"{where} inputs", names);
        var values = inputs.ToDictionary(
            i => i.Name,
            i => Value(given[i.Name], i.Kind, file, $"{where} input {i.Name}"));
        var expected = Value(fields["expected"], result, file, $"{where} expected");
        return new FormulaCase(name, values, expected);
    }

    private static Dictionary<string, YamlNode> Fields(
        YamlNode node, string file, string where, string[] names)
    {
        var message = $"{file}: {where} must have exactly the keys {string.Join(", ", names)}";
        if (node is not YamlMappingNode mapping || mapping.Children.Count != names.Length)
        {
            throw new LoadException(message);
        }

        var found = new Dictionary<string, YamlNode>(StringComparer.Ordinal);
        foreach (var (key, value) in mapping.Children)
        {
            if (key is not YamlScalarNode { Value: { } text } || !names.Contains(text))
            {
                throw new LoadException(message);
            }

            found[text] = value;
        }

        return found;
    }

    private static string Scalar(YamlNode node, string file, string where)
    {
        if (node is not YamlScalarNode { Value: { } text } || string.IsNullOrWhiteSpace(text))
        {
            throw new LoadException($"{file}: {where} must be text that is not blank");
        }

        return text;
    }

    private static string Name(YamlNode node, string file, string where)
    {
        var text = Scalar(node, file, where);
        if (!NamePattern().IsMatch(text))
        {
            throw new LoadException($"{file}: {where} must be 1 to 32 letters or digits, a letter first");
        }

        return text;
    }

    private static ValueKind Kind(
        YamlNode node, string file, string where, params ValueKind[] allowed)
    {
        var text = Scalar(node, file, where);
        foreach (var kind in allowed)
        {
            if (text == kind.ToString().ToLowerInvariant())
            {
                return kind;
            }
        }

        var words = string.Join(", ", allowed).ToLowerInvariant();
        throw new LoadException($"{file}: {where} must be one of {words}");
    }

    private static object? Value(YamlNode node, ValueKind kind, string file, string where)
    {
        if (node is not YamlScalarNode { Value: { } text } scalar)
        {
            throw new LoadException($"{file}: {where} must be one value");
        }

        var plain = scalar.Style == ScalarStyle.Plain;
        if (plain && text is "null" or "~" or "")
        {
            return null;
        }

        switch (kind)
        {
            case ValueKind.Date when DateOnly.TryParseExact(
                text, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var day):
                return day;
            case ValueKind.Number when plain && WholePattern().IsMatch(text):
                return decimal.Parse(text, CultureInfo.InvariantCulture);
            case ValueKind.Text when !plain:
                return text;
            case ValueKind.Boolean when plain && text is "true" or "false":
                return text == "true";
            default:
                var word = kind.ToString().ToLowerInvariant();
                throw new LoadException($"{file}: {where} is not a {word} value");
        }
    }

    private static void CheckFormula(string formula, string file)
    {
        var code = TextPattern().Replace(formula, "0");
        if (!code.All(char.IsAscii) || code.Contains("//") || code.Contains("/*")
            || code.IndexOfAny(['"', '\'', '$']) >= 0)
        {
            throw new LoadException(
                $"{file}: formula has a comment, a quoted name, interpolation or non-ASCII code");
        }

        if (CallPattern().Matches(code).Any(m => !Functions.Contains(m.Groups[1].Value)))
        {
            var names = string.Join(", ", Functions);
            throw new LoadException($"{file}: formula may call only {names}");
        }
    }

    [GeneratedRegex(@"\A[A-Za-z][A-Za-z0-9]{0,31}\z")]
    private static partial Regex NamePattern();

    [GeneratedRegex(@"\A[A-Za-z0-9]{1,32}\.fx\.yaml\z")]
    private static partial Regex FilePattern();

    [GeneratedRegex(@"\A(0|-?[1-9][0-9]{0,14})\z")]
    private static partial Regex WholePattern();

    [GeneratedRegex("(?<![$])\"(?:[^\"]|\"\")*\"")]
    private static partial Regex TextPattern();

    [GeneratedRegex(@"([A-Za-z_][A-Za-z0-9_.]*)\s*\(")]
    private static partial Regex CallPattern();
}
