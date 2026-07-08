# Elaboration cards: selective, with asymmetric bias toward generating

## Context

"Why/how" elaboration cards are valuable when the material has real mechanism or causal structure, and pure noise when the fact is arbitrary or purely definitional. A blanket "always generate an elaboration card" inflates the deck; "never generate one" loses the mechanism cards that are the highest-value cards in the set.

## Decision

Generate elaboration cards selectively, gated on whether real mechanism or causal structure is present. Apply asymmetry: when a plausible "why" exists, err toward generating the elaboration card. Rationale: a false positive (an extra card pruned in review) is cheaper than a false negative (a missed "why" that should have been revisited). The review table is the backstop. Cap a single concept at roughly 2-3 cards total. Flag elaboration cards in the review table (`card_role: elaboration`) so they are the easy first thing to prune.

## Consequences

- The review step is load-bearing for quality. The methodology assumes a human pass; running the skill without review would accept too many marginal elaborations.
- `card_role` must persist into the approved-cards JSON and the add-log so reviewers and downstream tools can spot elaborations at a glance.
