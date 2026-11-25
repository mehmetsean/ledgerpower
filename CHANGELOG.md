# Changelog

## Unreleased

- Scaffold: pinned Python stack, license fields, local check and workflow.
- Power Platform CLI 2.16.1 pinned as a local .NET tool, .NET SDK pinned in `global.json`. Python packages installed with hashes, NuGet sources limited to nuget.org, CLI package signer checked.
- Solution project from `pac solution init`, with the NuGet package versions in the project file fixed.
- Pack and unpack round trip test with a defined normalization, and docs/local-limits.md with the result of each CLI command tried.
- ADR 1 (XML solution layout) and ADR 7 (CLI pinned as a local tool).
