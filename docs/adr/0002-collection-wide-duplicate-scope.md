# Collection-wide duplicate scope

## Context

AnkiConnect's `can_add_notes` supports per-deck or collection-wide duplicate detection via `duplicateScope`. The choice depends on whether the same fact appearing in two decks is desirable (per-deck) or always wasteful (collection-wide).

## Decision

Dedup collection-wide (`duplicateScope` unset / collection). This follows directly from ADR-0001: once decks are few and broad, the rationale for deck-scoped dedup — "the same fact in two narrow decks serves different study contexts" — disappears. The same fact in two broad decks is just a duplicate.

## Consequences

- Detection keys on first field within a note type. This is a backstop for re-runs and overlapping sources, not semantic dedup. A rephrased front from re-reading the same source will not be caught.
- Semantic / near-duplicate detection is a known gap, explicitly out of scope for v1.
