# ADR 4: Flow checker and simulator as a labeled model

Status: accepted.

Context: the approval flow is one JSON file, `solution/src/Workflows/InvoiceApproval-912307CA-68ED-5833-842F-7F72C9B39B56.json`. No local runtime for cloud flows is used here, and the flow was never imported or run.

## What the flow does

1. It starts when a `tzk_invoice` row is created with `tzk_amountcents` at or above the value of the environment variable `tzk_approvalthresholdcents` (default 100000 cents, an example number).
2. It sets the invoice status to Pending.
3. It starts one approval of the type `Basic` for the address in `tzk_approveremail`, with a time limit of seven days.
4. One Compose step picks the decision. A timeout is TimedOut. An empty responder email, an empty `tzk_enteredby`, or a responder email equal to `tzk_enteredby` without regard to case is Missing, so an answer sent from the address stored in `tzk_enteredby` neither approves nor rejects. Otherwise the outcome `Approve` is Approved, `Reject` is Rejected and anything else is Missing.
5. It sets the invoice status (Approved, Rejected, or Open for TimedOut and Missing), then writes one `tzk_approval` row.
6. If the last write did not succeed (it failed, timed out or was skipped because an earlier step failed), it sets the status to Open and then writes one row with the decision Missing.

The status is written before the row on purpose: the row is the last step of the main line, so the failure steps in point 6 do not have to ask whether a row exists. There is no condition action.

## Schema

Options:

- Download the schema in each test run. Tests would need the network.
- Copy a published schema file into the repo, if its license allows that.
- Write a small schema of our own and cite the source.

The file at `https://schema.management.azure.com/providers/Microsoft.Logic/schemas/2016-06-01/workflowdefinition.json` was read on 2026-11-25, and no license text was found in it. A file that parses to the same JSON is in [Azure/logicapps-migration-agent](https://github.com/Azure/logicapps-migration-agent), which is under the MIT License. That license allows copying with the notice. The copy of that repository at commit `9138077cc6b104178aeab388aec2ba6ebadd1aa3` is in `src/ledgerpower/schemas/` with its license text. `src/ledgerpower/schemas/README.md` has the SHA256 and the check commands.

The file lists no action type `OpenApiConnection` or `OpenApiConnectionWebhook`, which the flow uses. `src/ledgerpower/flowschema.py` adds them to a copy in memory, with our own shape for their inputs (`src/ledgerpower/schemas/openapi-connection.json`). So the schema check says nothing about whether the service accepts those two types.

The check uses the `jsonschema` package with an empty registry, so a reference to another address is not fetched. All references in the file start with `#/`. A small validator of our own was the other option. The package was chosen so the repo does not hold its own code for `oneOf`, `anyOf`, `allOf` and references.

## Checker

`src/ledgerpower/flowcheck.py` accepts a closed subset: the trigger and operations that the flow uses, and nothing else. A new operation or function has to be added to the checker and the model. The rules are listed in [the spec](../spec.md). A closed list was chosen over rules that look only for known mistakes, because a part the checker does not know then gives a finding.

## Model

`src/ledgerpower/flowsim.py` is a model of our reading of the workflow rules. It is not the service, and its tests start with `test_model_`.

It models: the trigger conditions, `runAfter` (every listed step must have ended in a listed status, otherwise the step is Skipped), Compose, results that the test gives for connector steps (Succeeded, Failed or TimedOut; Succeeded with an empty body if none is given), and the functions `if`, `equals`, `greaterOrEquals`, `or`, `toLower`, `coalesce` and `concat` with `parameters`, `actions`, `outputs` and `triggerOutputs`.

It reads expressions narrowly. An expression is one call that starts with `@`, with calls, quoted text and whole numbers as arguments, and `?['key']` or `?[0]` after a call. Text with `@{`, `@@`, other function names and other access forms are refused. The parameter value is its `defaultValue`. The model evaluates every argument of a call. `equals` takes only simple values, `concat` and `toLower` take only text, `greaterOrEquals` takes only numbers, and `if` and `or` need true or false where they test a condition. A `concat` result has at most 100000 characters. Whether the service is as strict, or as lenient, is not known.

It does not model: time, retries, the time limit of the approval, the status of the whole run, parallel timing, connector behavior, throttling or permissions.

The checker and the model share the expression reader. `tests/test_flowcheck_random.py` compares them on random expression text in one step.

## Layout in the solution

The first try put the `Workflow` element inside `Other/Customizations.xml`. `pac solution pack` printed that it would skip the workflow processing. `pac solution unpack` then wrote the element to a file named after the flow with the ending `.data.xml` and left `<Workflows />` empty. The repo uses that layout (observed once, not reproduced by a script). With it, `make pack` puts the flow file, the two variable definitions and the two connection references in the zip and checks them, and the round trip test shows no difference.

The root components are type 29 for the flow and type 380 for each variable. `pac solution pack` prints that the two variable definitions are root components "not defined in customizations", like the app module and the site map. The cause was not found.

## Names taken from public pages

Read on 2026-11-25: the [approvals connector page](https://learn.microsoft.com/connectors/approvals/) lists the operation `StartAndWaitForAnApproval` with `approvalType`, says that `Approve` and `Reject` are the answers of a Basic approval, and lists the outputs `outcome`, `responses.responder.email` and `responses.responseDate`. The [Dataverse connector page](https://learn.microsoft.com/connectors/commondataserviceforapps/) lists `CreateRecord`, `UpdateRecord` and `SubscribeWebhookTrigger` with the keys `entityName`, `recordId`, `message`, `entityname` and `scope`. No script repeats this reading.

Not checked against a page, a tool or an environment: the prefixes `item/`, `subscriptionRequest/` and `WebhookApprovalCreationInput/`, the keys under the approval input, the trigger values `message` 1 and `scope` 4, the lookup form `tzk_invoice@odata.bind`, the shape of the flow file, the connection reference and variable XML, and the parameter type `Float` for a number variable.

## Limits

- The same-person rule compares text. `tzk_enteredby` is a text column: a person with write on invoices can type another name or change it. Another address of the same person is not detected. Spaces are not trimmed. Only the first response is read.
- If a failure step that writes the Missing row fails, no row is written. If the status reset fails, the invoice keeps the status an earlier step left, which can be Approved while the only row says Missing.
- If a write reports Failed or TimedOut but the row was stored, a second row is written.
- Two columns of the row, `tzk_approver` and `tzk_decidedon`, are written only by the main line.
