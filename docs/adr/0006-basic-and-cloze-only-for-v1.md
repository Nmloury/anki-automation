# Basic and Cloze only for v1

## Context

Anki supports many note types out of the box (Basic, Basic-and-reversed, Cloze, type-in-answer variants) and arbitrary user-defined ones. Each additional note type the tool supports is more field-mapping logic, more validation paths, and more review-table columns. v1 needs a defensible minimum.

## Decision

Support only **Basic** (`Front`/`Back`) and **Cloze** (`Text`, optional `Extra`) for v1. Explicitly exclude type-in-answer note types — they punish trivial string differences (whitespace, punctuation, capitalization) and train frustration rather than retrieval.

## Alternatives considered

- **Add Basic-and-reversed.** Rejected for v1: the same effect is achievable by the skill emitting two Basic cards when reversal is genuinely useful, with clearer review-table semantics.
- **Add type-in-answer.** Rejected on pedagogical grounds (see above), not just scope.
- **Support arbitrary user-defined note types.** Rejected for v1: field resolution via `model_field_names` plus per-type validation is straightforward in principle but adds surface area that the v1 use cases don't need.

## Consequences

- Field validation can be a small switch on `note_type`; no plugin architecture needed yet.
- Image occlusion, LaTeX-heavy notes, and audio cards are out of scope as a knock-on effect.
