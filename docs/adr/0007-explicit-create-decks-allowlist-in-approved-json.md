# `create_decks` allowlist in the approved-cards JSON, not auto-create

## Context

ADR-0001 commits the tool to never invent decks. A card's `deck` field can still name a deck that doesn't exist in `deck_names()` — either because the user genuinely asked for a new one in the review step, or because of a typo. The entry script needs an unambiguous signal for which it is.

## Decision

The approved-cards JSON carries a top-level `create_decks: [<name>, ...]` allowlist. The entry script creates a deck only if its name appears in that allowlist. A `deck` value that's neither in `deck_names()` nor in `create_decks` is a hard validation error (slug: `deck_not_found_and_not_allowlisted`), reported per-card in the run report.

The skill populates `create_decks` only after the user explicitly answers "yes, create a new deck called X" during review. Empty by default.

## Alternatives considered

- **CLI flag (`--create-deck X --create-deck Y`).** Rejected: pushes intent out of the self-describing JSON file. A failures file re-run would need the flags re-supplied to be runnable, breaking the "failures file is itself a valid input" invariant.
- **Auto-create any deck named in `deck` that doesn't exist.** Rejected: indistinguishable from a typo, and directly contradicts ADR-0001's "never invent a deck."
- **Hard-fail and require the user to create the deck in Anki first.** Rejected: forces a context switch the tool exists to avoid.

## Consequences

- The approved-cards JSON contract gains one optional top-level field.
- The failures file inherits whatever `create_decks` was in the original input — re-runs against it still work without re-supplying flags.
- A typo in `deck` produces a clean validation error, not a silent new-deck creation.
