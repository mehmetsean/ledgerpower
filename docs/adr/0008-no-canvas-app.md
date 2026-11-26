# ADR 8: No canvas app in v0.1, one minimal model-driven app

Status: accepted.

Context: canvas app source in `.pa.yaml` form is described on Microsoft Learn for the YAML solution layout that Git integration writes (https://learn.microsoft.com/power-platform/alm/solution-source-control-yaml-format, read 2026-11-25). No local command was found that writes it ([ADR 1](0001-xml-solution-layout.md)).

Options:

- Write a canvas app by hand. It would be a guess that no local tool reads.
- No app at all. The component would not be bound to anything.
- A model-driven app with a site map and one invoice view as plain XML, bound to the component.

Decision: the third option. The files are checked by `tests/test_app_files.py` and packed by the CLI. The element that binds the component to the view is our reading of the format.

Consequence: Power Apps is shown through the code component and one small app. The formulas have no screen to live in; the planned hosts are listed in [spec.md](../spec.md). Whether an environment accepts the app is not known.
