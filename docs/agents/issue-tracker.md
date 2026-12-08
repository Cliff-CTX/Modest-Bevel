# Issue tracker

Use local Markdown files under `.scratch/`.

- Feature spec: `.scratch/<feature>/spec.md`
- Tickets: `.scratch/<feature>/issues/<NN>-<slug>.md`
- Give each ticket a Status line using the configured triage labels.
- Record dependencies in a Blocked by line listing ticket numbers.
- Append discussion under a Comments heading.
- Publishing an issue means creating its local file.
- Fetching an issue means reading its referenced file.

Existing TODO lists and `docs/issues.md` remain reference sources.

For wayfinding, use `.scratch/<effort>/map.md` with numbered
decision tickets in its `issues/` directory. Record each ticketâ€™s
Type, Status, dependencies and final Answer.
