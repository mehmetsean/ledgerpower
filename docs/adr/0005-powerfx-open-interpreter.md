# ADR 5: Power Fx runs on the open-source interpreter, Test Engine is not used

Status: accepted.

Context: the formulas are text in `formulas/*.fx.yaml`. Each file holds a name, the typed inputs, one formula, the result type and test cases. No test or workflow in this repo signs in to an environment.

## How to run them

Options:

- Write the same logic in another language and test that copy. A test would then say nothing about the formula text.
- Power Apps Test Engine. Microsoft's page says it is deprecated from April 2026 (https://learn.microsoft.com/power-platform/important-changes-coming, read 2026-11-25), and the reference page marks `pac test` as deprecated and lists an environment id and a tenant id as parameters of `pac test run` (https://learn.microsoft.com/power-platform/developer/cli/reference/test, read 2026-11-25).
- Evaluate the formula text with the NuGet package `Microsoft.PowerFx.Interpreter` 1.8.1 (MIT in its package metadata) from a small .NET test project.

Decision: the third option, in `powerfx/LedgerPower.Fx.Tests` (xunit, nullable on, package versions locked in `packages.lock.json`, restore in locked mode, nuget.org as the only source).

The interpreter is not the runtime of a canvas app or of Dataverse. A passing case shows what this package did with the text on this machine. It does not show what an app does.

## Rules for the formula files

- The as-of date is an input. The loader lets a formula call only `Blank`, `DateDiff`, `If`, `IsBlank`, `Lower` and `Or`, so a formula that calls `Today()` or `Now()` is refused (`LoaderTests.cs`). It also refuses comments, quoted names, string interpolation and non-ASCII characters outside quoted text.
- Amounts are whole cents, passed as the Power Fx decimal type. A number in a case file is a whole number of at most 15 digits.
- A file is at most 20000 bytes, with no anchors, aliases or tags.
- The formulas folder must not be a link; its parent folders are not checked. A formula file or the case file must not be a link.
- A file of size zero is refused before it is opened, which covers an empty file, a named pipe and `/dev/null` (`LoaderTests.cs`). A file swapped for a pipe after that check is not covered.
- One UTF-8 byte order mark at the start of a file is dropped.

## What the host sets, and why

Each of the three behaviors below has a test in `HostTests.cs`.

- Time zone UTC. With the zone `America/New_York`, `DateDiff` from 2026-03-01 to 2026-03-31 gave 29 days, not 30. The test project passes UTC to the interpreter unless a test passes another zone. `ZoneDefaultTests.cs` sets the machine zone of the test process to `America/New_York` and expects 30.
- A guard for blank dates. `DateDiff` with a blank first date gave a number above 40000, so `DaysPastDue` returns blank when either date is blank.
- Invariant culture. With the culture `tr-TR`, `SamePersonCheck` on `I` and `i` returned false. The test project sets the invariant culture on the parser, and a run uses it unless a test passes another culture. Two tests set the culture of the thread to `tr-TR`, pass none, and expect `I` and `i` to be equal and `1.5` to be read as one and a half.

What an app does in these three cases is not checked. A host in an app has to be tried for each of them.

## One case file for the tests of three implementations

`tests/aging-cases.json` holds hand-derived days, bucket keys and bucket labels. The tests of the formulas `DaysPastDue` and `BucketLabel` (`SharedCaseTests.cs`), of the component code `aging.ts` (`component/tests/aging.test.ts`) and of the Python code, including the aging report of the API (`tests/test_aging_cases.py`), each read the case file. The formulas, `aging.ts` and `aging.py` do not read it. The other two formulas have cases in their own files only, and no test compares them with the flow.

## Date range

The tests of the three implementations share one range: a day from `0001-01-01` to `9999-12-31`, written as `YYYY-MM-DD`. The range starts at year 1, because the Python `date` type and the .NET `DateOnly` type start there. For Power Fx only the test file loader rejects year 0000. `tests/aging-cases.json` holds cases in years below 100, the first and last day, and a list of refused texts. `aging.ts` refuses them (`component/tests/aging.test.ts`), the Python date reader refuses them (`tests/test_aging_cases.py`), and the formula file loader refuses them as a date input, so no formula sees them (`SharedCaseTests.cs`). The formulas themselves have no range check. How an app or Dataverse treats early dates was not checked.

## Consequences

- `make fx` needs network access to nuget.org the first time.
- A new function in a formula needs a new entry in the allowed list.
- `NeedsApproval` and `SamePersonCheck` return true when an input is blank. `SamePersonCheck` compares text only: a role with write on invoices (clerk and approver, see [ADR 9](0009-dataverse-tables-and-cents.md)) can change the stored entering user and the amount. Neither formula is a control.
