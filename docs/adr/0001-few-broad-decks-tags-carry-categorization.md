# Few broad decks; tags carry fine-grained categorization

## Context

Anki's scheduler and new/review limits are per-deck. Deep subdeck nesting fragments daily review and starves some subdecks. The intended default review mode is interleaving — mixing topics within a session — which is undermined when a topic lives in its own subdeck.

## Decision

Use few broad decks. Tags carry all fine-grained categorization (`::` hierarchy, hyphenated multiword segments). Focused study is done with **filtered decks** built from a tag query, not by carving out subdecks. The tool never infers or invents a deck: it maps content to an existing deck from `deck_names()` and proposes tags. A new deck is created only when the user explicitly signals one in the review step.

## Alternatives considered

- **Many narrow decks / deep subdeck trees.** Rejected: fragments scheduling, defeats interleaving, and pushes the tool toward inferring or inventing deck names — exactly the failure mode that produces deck-tree sprawl.
- **Hybrid (broad decks plus tool-inferred subdecks for "separate cadence" topics).** Rejected: "separate cadence" is a user decision, not something the tool can infer; the heuristic would routinely be wrong and would still produce sprawl.

## Consequences

- Tag hygiene matters more than it would in a many-decks setup. Tag reuse against `get_tags()` (case-insensitive, adopt existing casing) is load-bearing.
- Duplicate detection scope follows from this decision (see ADR-0002).
- Users wanting topic-focused review must build filtered decks, not request a subdeck.
