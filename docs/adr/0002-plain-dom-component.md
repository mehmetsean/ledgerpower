# ADR 2: A plain DOM dataset component, not React

Status: accepted.

Context: the component groups open invoices into five age groups and shows one small table. It is built with `pcf-scripts` from the dataset template of `pac pcf init`.

Options:

- React with the platform libraries. A framework and its version come with it.
- A standard dataset component with plain DOM code.

Decision: plain DOM, in three files. `aging.ts` is a pure function, `view.ts` turns the buckets into DOM nodes, `index.ts` holds the four lifecycle methods. Text is set with `textContent` only.

Consequence: the production bundle holds no framework (size in [benchmark.md](../benchmark.md), checked by `make node-bench`). Each update draws the table again, which is enough for five rows. A larger screen with its own state would need this choice looked at again.
