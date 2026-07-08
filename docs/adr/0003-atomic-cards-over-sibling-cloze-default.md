# Atomic cards by default; sibling cloze reserved for indivisible shared context

## Context

A source sentence often carries several distinct facts. Two approaches: (a) one Cloze note with sibling deletions (`c1`/`c2`/`c3`) generating multiple cards, or (b) several separate notes each holding one minimal fact. Sibling cloze is tempting because it preserves the original sentence, but it leaks the other answers as visible context and trains pattern-matching to the sentence shape rather than retrieval of the fact.

## Decision

When a source sentence carries several distinct facts, reframe each into its own minimal card by default. Reserve a single multi-cloze sibling note only for facts bound to a shared context worth keeping intact (steps of one procedure, parts of one definition). Do not use the same-number multi-blank pattern (several spans on `c1`) except for a true single unit. Across a set of cards about one concept, vary phrasing and angle across distinct facts — this is not a license to generate multiple framings of the same fact.

## Alternatives considered

- **Sibling cloze as the default.** Rejected for the leakage and pattern-matching reasons above.
- **One framing per fact, then a sibling-cloze "review" of the original sentence.** Rejected as bloat: it's multiple framings of the same fact, which the methodology explicitly disallows.

## Consequences

- Higher card count per source sentence than a sibling-cloze approach would produce. Mitigated by the review-table pruning step.
- Reviewers should expect to see structurally varied cards rather than parallel prompts.
