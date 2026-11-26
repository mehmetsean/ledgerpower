# ADR 9: Dataverse tables, roles and the cents column

Status: accepted.

Context: the example needs vendors, invoices and approval decisions as Dataverse tables, three security roles, and a money column that matches the integer cents that synthbiz writes (see [DATA.md](../../DATA.md)). The table files are written by a script, `tools/gen_entities.py`, and checked as text by `src/ledgerpower/solutioncheck.py`. No Dataverse environment has read them.

Options for the tables:

- One invoice table with the approver and the decision as columns. One row per invoice, but a second decision or a timeout has no place to go.
- Three tables with one to many relationships: `tzk_vendor` to `tzk_invoice`, and `tzk_invoice` to `tzk_approval`. An invoice can have several decisions, and the right to write the approval table is separate from the right to change invoices.

Options for money:

- A Currency column only. The amount is a decimal.
- An integer cents column only. Matches the source data, but a reader of the table sees cents.
- Both: `tzk_amount` (Currency, two decimals, 0 to 21474836.47) and `tzk_amountcents` (whole number, 0 to 2147483647). Both limits are written in `Entity.xml` from one constant, `MAX_CENTS` in `src/ledgerpower/money.py`, so the Currency column cannot hold an amount that the cents column cannot.

Decision: three tables, both money columns, one choice column for the invoice status (Open, Pending, Approved, Rejected) and one for the decision (Approved, Rejected, TimedOut, Missing). Primary name column `tzk_name` on every table. Lookups `tzk_vendor` on the invoice and `tzk_invoice` on the approval, each with one relationship that restricts delete. The `tzk_enteredby` and `tzk_approver` columns hold text, a placeholder user such as `user-ap-clerk-1@example.invalid`, so the same-person rule can be tested without a user table.

Roles (the rows are the data in `tools/gen_entities.py`; `tests/test_gen_entities.py` holds the same grid as hand-written literals):

| Role | `tzk_vendor` | `tzk_invoice` | `tzk_approval` |
| --- | --- | --- | --- |
| Clerk | read, create, write, append, append to | read, create, write, append, append to | read |
| Approver | read | read, write, append, append to | read, create, write, append, append to |
| Reader | read | read | read |

The approver has write on `tzk_invoice` on purpose: the flow sets the invoice status after a decision. That right is not tested against a flow run, because the flow never ran. Write covers every column, so an approver can also change the amount of an invoice it approves. No checker rule tests segregation of duties for write on invoices; `tests/test_gen_entities.py` pins the privilege set above, and `tests/test_solutioncheck.py` shows that the checker gives no finding for it.

Read is at the organization level and the other privileges at the business unit level. No role has a delete privilege, and the checker gives a finding for a delete privilege at any level. The role privilege names (`prvReadtzk_invoice` and so on) and the levels are written by hand from the documented format; no tool in this repo compares them with an environment.

Consequences:

- The checker rules are named in the spec and each has a negative fixture in `tests/test_solutioncheck.py`. A role rule is checked against a plain count in a hypothesis test.
- The checker reads the app module: its tables must be in the solution and its role map must hold exactly the role ids of the role files. The site map and view are not read by the checker. `tests/test_app_files.py` ties them to the table files and to the component manifest.
- The conversion between the two money columns is `src/ledgerpower/money.py`. `tests/test_money.py` runs a hypothesis round trip on random values from 0 to the maximum and checks the pairs 0, 1, 99, 100, 12345 and 2147483647 by hand, and a test reads both column maximums from `Entity.xml` and checks that they are the same amount.
- The approval flow writes `tzk_approval` rows through its Dataverse connection reference, so the clerk role needs no write right there. Which account that connection uses is chosen at import, and the flow never ran.
- The relationships are written in the layout that `pac solution unpack` wrote when it unpacked a pack of these files (a stub list in `Other/Relationships.xml` and the definitions in a file named after the referenced table). `tests/test_roundtrip_cli.py` runs that round trip. Whether an environment accepts the files is not known.
