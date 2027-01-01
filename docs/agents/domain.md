# Domain docs

Snaptack is a single-context repository:

- `GLOSSARY.md` at the root holds the project's terms.
- `docs/adr/` holds architecture decision records, such as
  `0001-capture-through-the-portal.md`.

`/domain-modeling` adds to them when a term or decision is settled. If either is
missing, do not report it or offer to create it up front.

## When working in this repository

1. Read `GLOSSARY.md` and any decision records about the area you will change.
2. Use the glossary's terms in issue titles, code, tests and proposals, and
   avoid synonyms it rules out.
3. If a concept is missing, check whether the project already has another word
   for it. If not, note the gap for `/domain-modeling`.
4. If your proposal conflicts with a decision record, name the record and say
   why it is worth reopening. Never override it silently.
