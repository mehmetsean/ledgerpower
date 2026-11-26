# Planted defect benchmark

This measures rule coverage. It does not measure what a Power Platform import would catch: nothing here was imported into an environment.

## What is measured

`ledgerpower.mutate.plant` copies `solution/src`, `solution/deployment-settings.json` and `connector/` to a temp folder once per defect and changes one file in each copy. The seed (42) picks the target where a defect has more than one, for example which role or which column.

Two groups:

- Chosen by us to match a rule: 22 defects that we wrote to hit a rule of the validators. A high count here is expected by construction. It shows that each of these rules fires on the real files, and what a plain pack lets through.
- From a documented import error: 4 changes that follow the cause described on a Microsoft troubleshooting page (linked in the table, read 2026-11-25). We chose which pages to use and wrote the change ourselves. Whether the service reports that error for the changed file was never run. No rule was added or changed for these pages.

Two ways to find a defect:

- Baseline: every `.xml` and `.json` file in the copy is well formed (XML read with the reader of the solution checker, which also refuses a document type and an encoding other than UTF-8), and `pac solution pack` of `solution/src` exits with 0. A warning from a pack that exits with 0 does not count. The pack does not read `connector/` or the settings file, so for a change there the baseline has the well formed test only.
- Validators: `ledgerpower.solutioncheck`, `ledgerpower.flowcheck`, `ledgerpower.connectorcheck` and `ledgerpower.settings` give at least one finding. A defect counts as found by any rule; the table names the rules that fired.

Both are first run on an unchanged copy, and the run stops if the validators report anything there or the baseline fails.

## Commands

From the repo root, after `make setup`:

```
make bench
make bench-write
```

`make bench` (`python -m benchmarks.planted --check`) runs every pack and every validator again, with at most 2 workers, and fails when the tables below or the sentence in README.md differ. `make bench-write` rewrites the two marked blocks of this file. The machine line is a record of the last write and is not checked.

<!-- machine start -->
Machine of the last write: macOS 27.2.1 arm64, Python 3.12.13, .NET SDK 11.0.100, Power Platform CLI 2.16.1.
<!-- machine end -->

## Results

<!-- results start -->
Findings of the validators on the clean copy: 0. The clean copy is well formed and packs.

| Group | Planted | Found by the baseline | Found by the validators |
| --- | --- | --- | --- |
| Chosen by us to match a rule | 22 | 2 | 22 |
| From a documented import error | 4 | 0 | 1 |

| Defect | Changed file | Baseline | Rules that fired |
| --- | --- | --- | --- |
| broken-role-xml | solution/src/Roles/Ledgerpower Approver.xml | found: not well formed, pack failed | `app-role`, `role-missing`, `xml-parse` |
| broken-flow-json | solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json | found: not well formed | `flow-json` |
| column-without-prefix | solution/src/Entities/tzk_vendor/Entity.xml | not found | `name-prefix` |
| role-with-delete | solution/src/Roles/Ledgerpower Approver.xml | not found | `role-delete` |
| clerk-writes-approval | solution/src/Roles/Ledgerpower Clerk.xml | not found | `role-approval-write` |
| reader-writes | solution/src/Roles/Ledgerpower Reader.xml | not found | `role-reader-write` |
| lookup-to-unknown-table | solution/src/Other/Relationships/tzk_invoice.xml | not found | `lookup-target`, `relationship-ends` |
| money-limit-changed | solution/src/Entities/tzk_invoice/Entity.xml | not found | `money-limit` |
| cascade-delete | solution/src/Other/Relationships/tzk_invoice.xml | not found | `relationship-cascade` |
| app-without-table | solution/src/AppModules/tzk_ledgerpower/AppModule.xml | not found | `app-component` |
| dangling-run-after | solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json | not found | `flow-expression`, `flow-run-after` |
| missing-connection-reference | solution/src/Other/Customizations.xml | not found | `flow-connection`, `settings-extra` |
| unknown-flow-column | solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json | not found | `flow-column` |
| approval-without-failure-path | solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json | not found | `flow-approval` |
| literal-email-in-flow | solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json | not found | `flow-expression`, `flow-literal` |
| missing-variable-definition | solution/src/environmentvariabledefinitions/tzk_approvalthresholdcents/environmentvariabledefinition.xml | not found | `flow-environment`, `settings-solution` |
| missing-x-ms-summary | connector/apiDefinition.swagger.json | not found | `x-ms-summary` |
| repeated-operation-id | connector/apiDefinition.swagger.json | not found | `operation-id` |
| swagger-version-3 | connector/apiDefinition.swagger.json | not found | `swagger-version` |
| setting-missing | solution/deployment-settings.json | not found | `settings-missing` |
| connection-id-filled | solution/deployment-settings.json | not found | `settings-connection-id` |
| setting-extra | solution/deployment-settings.json | not found | `settings-extra` |
| [primary-name-column-removed](https://learn.microsoft.com/troubleshoot/power-platform/dataverse/working-with-solutions/primaryname-attribute-not-found) | solution/src/Entities/tzk_approval/Entity.xml | not found | `flow-column`, `primary-name` |
| [element-outside-the-schema](https://learn.microsoft.com/troubleshoot/power-platform/dataverse/working-with-solutions/this-solution-package-cannot-be-imported) | solution/src/Entities/tzk_vendor/Entity.xml | not found | not found |
| [column-type-changed](https://learn.microsoft.com/troubleshoot/power-platform/dataverse/working-with-solutions/the-import-of-solution-failed-error-when-importing-solution) | solution/src/Entities/tzk_vendor/Entity.xml | not found | not found |
| [site-map-names-unknown-table](https://learn.microsoft.com/troubleshoot/power-platform/dataverse/working-with-solutions/missing-dependency-on-solution-import) | solution/src/AppModuleSiteMaps/tzk_ledgerpower/AppModuleSiteMap.xml | not found | not found |
<!-- results end -->

## Limits

- 26 defects, one seed, one change each. The share found says nothing about how often such mistakes happen.
- The documented group is small and picked by hand. Other documented import errors depend on the target environment and were left out.
- A pack that exits with 0 does not show that an import succeeds, and a finding does not show that an import would fail.
- One machine and one CLI version for the recorded line.
