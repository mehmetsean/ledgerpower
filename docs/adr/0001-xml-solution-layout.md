# ADR 1: XML solution layout from the CLI

Status: accepted.

Context: Power Platform solutions can be kept in source control in two layouts. The older XML layout has `Other/Solution.xml` and `Other/Customizations.xml`. The YAML layout (`solutions/<name>/solution.yml`) is described on Microsoft Learn (https://learn.microsoft.com/power-platform/alm/solution-source-control-yaml-format, read 2026-11-25) as the layout that Git integration and `pac solution clone` write.

Options:

- Write the YAML layout by hand. No local command was found that creates it, so every file would be a guess.
- Start from `pac solution init`, which writes the XML layout with a `.cdsproj`, and pack and unpack it with the same CLI.

Decision: use the XML layout from `pac solution init`. The spike on CLI 2.16.1 found that `pac solution unpack help` lists no source format option (see [local-limits.md](../local-limits.md)), so the YAML layout was not tried further.

Consequence: the cloud flow is in the XML layout as a workflow JSON file with a `.data.xml` file beside it and a root component in `Solution.xml` ([ADR 4](0004-flow-checker-and-model.md)). Whether the service accepts a hand-written layout is not known until an import is tried.
