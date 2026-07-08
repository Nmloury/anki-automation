# Failure contract: deterministic pre-validation, add-what-you-can, immutable per-run failures

## Context

A batch add can fail in three distinct ways: deterministic data problems (unknown note type, mismatched fields, empty first field, Cloze with no deletion), duplicates against the existing collection, and runtime errors from AnkiConnect itself (returns `null` in `add_notes`). The user needs to (a) trust the pipeline doesn't silently drop work, (b) recover from partial failures without manual data-wrangling, and (c) never have the tool corrupt its own input.

## Decision

- **Deterministic pre-validation** runs before any add call. Validation errors never reach Anki.
- **Add-what-you-can**, not atomic. Each card is independent; a partial batch landing is acceptable because the failures file makes the remainder recoverable.
- **No auto-retry.** Failures are deterministic data problems by the time they're recorded; retry risks a double-add.
- **`anki-runs/added.jsonl`** is cumulative, append-only, spans all runs.
- **`anki-runs/failures-<run-id>.json`** is per-run, immutable, written fresh in the approved-cards schema. Never updated in place.
- **The tool never writes to its own input path.** Re-runs point at the latest failures file and produce a new failures file (or none, if everything cleared).

## Alternatives considered

- **Atomic batch (all-or-nothing).** Rejected: punishes the whole batch for one bad card and produces no actionable artifact.
- **Auto-retry failed adds.** Rejected: the failure modes are deterministic (bad data, AnkiConnect refusal), so retry doesn't help and risks doubling.
- **Mutating the input or the failures file in place.** Rejected: makes re-runs ambiguous and lets the tool destroy the user's own data.

## Consequences

- Re-run loop terminates cleanly: re-run against the newest failures file until no new failures file is written.
- `run-id` must be a sortable timestamp so the "newest" failures file is unambiguous; the end-of-run report prints the exact path.
- `can_add_notes` pre-check makes re-run safety automatic: a card that actually landed previously is caught as a duplicate, not double-added.
