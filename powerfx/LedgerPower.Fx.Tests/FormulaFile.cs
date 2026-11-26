namespace LedgerPower.Fx.Tests;

public enum ValueKind
{
    Date,
    Number,
    Text,
    Boolean,
}

public sealed record FormulaInput(string Name, ValueKind Kind);

public sealed record FormulaCase(
    string Name,
    IReadOnlyDictionary<string, object?> Inputs,
    object? Expected);

public sealed record FormulaFile(
    string Name,
    ValueKind Result,
    IReadOnlyList<FormulaInput> Inputs,
    string Formula,
    IReadOnlyList<FormulaCase> Cases);
