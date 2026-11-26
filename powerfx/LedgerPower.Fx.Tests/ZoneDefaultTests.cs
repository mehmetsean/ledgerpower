using Xunit;

namespace LedgerPower.Fx.Tests;

[CollectionDefinition(DisableParallelization = true)]
public sealed class MachineZone;

[Collection(typeof(MachineZone))]
public sealed class ZoneDefaultTests
{
    [Fact]
    public async Task TheDefaultZoneIsUtcOnAMachineWithAClockChange()
    {
        var before = Environment.GetEnvironmentVariable("TZ");
        Environment.SetEnvironmentVariable("TZ", "America/New_York");
        TimeZoneInfo.ClearCachedData();
        try
        {
            Assert.True(TimeZoneInfo.Local.SupportsDaylightSavingTime);
            var file = new FormulaFile(
                "Probe",
                ValueKind.Number,
                [new("dueDate", ValueKind.Date), new("asOf", ValueKind.Date)],
                "DateDiff(dueDate, asOf, TimeUnit.Days)",
                []);
            var inputs = new Dictionary<string, object?>
            {
                ["dueDate"] = new DateOnly(2026, 3, 1),
                ["asOf"] = new DateOnly(2026, 3, 31),
            };
            Assert.Equal(30m, await FxHost.EvaluateAsync(file, inputs));
        }
        finally
        {
            Environment.SetEnvironmentVariable("TZ", before);
            TimeZoneInfo.ClearCachedData();
        }
    }
}
