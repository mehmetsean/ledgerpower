# ADR 7: The CLI is pinned as a local .NET tool

Status: accepted.

Context: the Power Platform CLI installs as a .NET tool (https://learn.microsoft.com/power-platform/developer/howto/install-cli-net-tool, read 2026-11-25). Its commands change between versions, and a local machine and a CI job must run the same one.

Options:

- A global tool: the version depends on the machine.
- A local tool in `.config/dotnet-tools.json`, restored with `dotnet tool restore`.

Decision: a local tool with the exact version 2.16.1, and the SDK pinned in `global.json` (11.0.100, roll forward to a later feature band only). `make tools` restores the tool, runs `pac telemetry disable` and checks that the status reads "currently disabled".

Consequence: a CLI upgrade is one edited line plus a rerun of the round trip test. The pinned CLI is built for .NET 10 and ran on the .NET 11 runtime in the spike (see [local-limits.md](../local-limits.md)); a different runtime on another machine is not checked.
