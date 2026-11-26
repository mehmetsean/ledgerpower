using System.Globalization;
using Microsoft.PowerFx;
using Microsoft.PowerFx.Types;

namespace LedgerPower.Fx.Tests;

public sealed class FxException(string message) : Exception(message);

public static class FxHost
{
    public static async Task<object?> EvaluateAsync(
        FormulaFile file,
        IReadOnlyDictionary<string, object?> inputs,
        TimeZoneInfo? zone = null,
        CultureInfo? culture = null)
    {
        var record = RecordType.Empty();
        foreach (var input in file.Inputs)
        {
            record = record.Add(input.Name, TypeOf(input.Kind));
        }

        var symbols = ReadOnlySymbolTable.NewFromRecord(record);
        var options = new ParserOptions { Culture = CultureInfo.InvariantCulture };
        var check = new RecalcEngine().Check(file.Formula, options, symbols);
        if (!check.IsSuccess)
        {
            throw new FxException($"{file.Name}: the formula does not type check");
        }

        if (check.ReturnType != TypeOf(file.Result))
        {
            throw new FxException($"{file.Name}: the formula does not return the declared type");
        }

        var values = file.Inputs.Select(
            i => new NamedValue(i.Name, ValueOf(i.Kind, inputs[i.Name])));
        var config = new RuntimeConfig(ReadOnlySymbolValues.NewFromRecord(
            symbols, RecordValue.NewRecordFromFields(values)));
        config.SetTimeZone(zone ?? TimeZoneInfo.Utc);
        if (culture is not null)
        {
            config.SetCulture(culture);
        }

        var result = await check.GetEvaluator().EvalAsync(CancellationToken.None, config);
        return result switch
        {
            BlankValue => null,
            DecimalValue number => number.Value,
            StringValue text => text.Value,
            BooleanValue flag => flag.Value,
            _ => throw new FxException($"{file.Name}: the formula gave an error value"),
        };
    }

    private static FormulaType TypeOf(ValueKind kind) => kind switch
    {
        ValueKind.Date => FormulaType.Date,
        ValueKind.Number => FormulaType.Decimal,
        ValueKind.Text => FormulaType.String,
        _ => FormulaType.Boolean,
    };

    private static FormulaValue ValueOf(ValueKind kind, object? value) => value switch
    {
        null => FormulaValue.NewBlank(TypeOf(kind)),
        DateOnly day => FormulaValue.NewDateOnly(day.ToDateTime(TimeOnly.MinValue)),
        decimal number => FormulaValue.New(number),
        string text => FormulaValue.New(text),
        _ => throw new FxException("an input has a type that is not supported"),
    };
}
