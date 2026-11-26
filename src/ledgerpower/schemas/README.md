# Flow schema files

`workflowdefinition-2016-06-01.json` is a third-party file: the Logic Apps workflow definition schema, version 2016-06-01. Its `$id` is `https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json#`.

It is an unchanged copy of [workflowDefinitionSchema.json](https://github.com/Azure/logicapps-migration-agent/blob/9138077cc6b104178aeab388aec2ba6ebadd1aa3/src/workflowSchema/workflowDefinitionSchema.json) in https://github.com/Azure/logicapps-migration-agent at commit `9138077cc6b104178aeab388aec2ba6ebadd1aa3`. That repository is under the MIT License, Copyright (c) 2026 Microsoft Corporation. The license text is in `LICENSE-workflowdefinition.txt`, copied from the same commit. The license of this repo does not cover these two files.

SHA256 of the schema: `9bec9b01fe411b616bfd56f287aed9d770ed4c9fc3db1fa7801f8901f1832737` (`tests/test_flow_schema.py` checks it).

Check the copy against the source:

```
gh api "repos/Azure/logicapps-migration-agent/contents/src/workflowSchema/workflowDefinitionSchema.json?ref=9138077cc6b104178aeab388aec2ba6ebadd1aa3" -H "Accept: application/vnd.github.raw+json" | shasum -a 256
```

Compare the copy with the file at the schema address, as parsed JSON (prints `True`; run from the repo root):

```
curl -sS "https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json" | python3 -c "import json,sys; a=json.loads(sys.stdin.buffer.read().decode('utf-8-sig')); b=json.load(open('src/ledgerpower/schemas/workflowdefinition-2016-06-01.json')); print(a==b)"
```

`openapi-connection.json` is written for this repo. The vendored schema lists no action type `OpenApiConnection` or `OpenApiConnectionWebhook`, so `ledgerpower.flowschema` adds the two names to a copy of the schema in memory, with `openapi-connection.json` as the shape of their inputs. That shape is our own reading, not a published schema.
