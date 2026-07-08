# Anki Card Tool

A two-layer system that turns arbitrary source material (text, files, URLs) into reviewed Anki notes added to a local Anki collection via AnkiConnect. A Claude Code **skill** holds the card-design methodology and review flow; a deterministic Python **entry script** does the plumbing.

## Language

### Layers and artifacts

**Skill**:
The Claude Code skill (`skills/anki-cards/SKILL.md`) that ingests source material, generates candidate cards, runs the review table, and writes the approved-cards JSON.
_Avoid_: "the LLM", "the agent" — in this codebase the methodology lives in the skill.

**Entry script**:
`add_cards.py`. The deterministic Python pipeline that consumes approved-cards JSON, validates, dedups, normalizes tags, adds notes, logs, and syncs. No LLM dependency.
_Avoid_: "the runner", "the importer".

**AnkiConnect client**:
`anki_client.py`. Thin HTTP wrapper around the AnkiConnect add-on running inside the user's Anki desktop on `http://localhost:8765`.

**Approved-cards JSON**:
The contract file the skill writes and the entry script reads. Top-level `deck`, `default_tags`, `needs_review`, and a `cards` array. The failures file uses the same schema and is itself a valid re-runnable input.

**Add-log**:
`anki-runs/added.jsonl`. Cumulative, append-only record of every successful add across all runs. The clean seam for future external pipelines (e.g. Notion).
_Avoid_: "history file", "log".

**Failures file**:
`anki-runs/failures-<run-id>.json`. Per-run, immutable, written fresh each invocation in the approved-cards schema. Re-running the entry script against it resolves the recoverable subset.

**Run-id**:
A sortable timestamp (`YYYYMMDDTHHMMSSZ`) identifying one invocation of the entry script. Embedded in the failures filename so the newest is unambiguous.

**Create-decks allowlist**:
Top-level `create_decks` array in the **Approved-cards JSON**. Names the decks the entry script is permitted to create on this run. Any `deck` value that's neither in the user's existing decks nor in this allowlist is a validation error. Empty by default; populated only when the user explicitly approves a new deck during review.

**Needs-review tag**:
The literal tag `needs-review`. Auto-appended to every card in a run when the approved-cards JSON has `needs_review: true`. The user strips it manually in Anki's browser after the second pass; the tool does not strip it.

**Check-only mode**:
`add_cards.py --check-only`. Runs validation and dedup without writing, logging, or syncing. Output enriches the skill's review table.

### Card vocabulary

**Card role**:
Metadata field on each card in the approved-cards JSON (`fact` | `elaboration` | `contrast`). Not sent to Anki; used by the review table and the add-log to make elaboration cards prunable at a glance.

**Elaboration card**:
A "why/how" card generated alongside a fact card when the source has real mechanism or causal structure worth retrieving on its own. `card_role: elaboration`.

**Contrast card**:
A dedicated card asking how two confusable items differ (e.g. Type I vs Type II error). `card_role: contrast`.

**Sibling cloze**:
A single Cloze note with multiple deletions (`c1`/`c2`/...) that generates several sibling cards from one note. Used only for facts bound to a shared context worth keeping intact; not the default for multi-fact sentences.

**Provenance tag**:
A tag added automatically via `default_tags` that records where a card came from. Two forms: `source::<slug>` and `added::<YYYY-MM-DD>`.

### Anki primitives (project-specific usage)

**Deck**:
A top-level container in Anki. This tool deliberately uses few broad decks; the tool never invents one. New decks are created only on explicit user request during review.

**Tag**:
Hierarchical (`::` separators), no spaces (hyphens for multiword segments). Tags do the fine-grained categorization that subdecks would in a many-decks setup.

**Filtered deck**:
A user-built Anki deck that pulls cards by tag query for focused study. The intended substitute for subdeck nesting.

**Note type**:
Anki's term for the card template. v1 supports only **Basic** (`Front`/`Back`) and **Cloze** (`Text`, optional `Extra`).

## Relationships

- The **Skill** writes one **Approved-cards JSON** per session; the **Entry script** consumes it.
- One run of the **Entry script** produces zero-or-one **Failures file** and appends N rows to the **Add-log**.
- A **Failures file** is itself a valid **Approved-cards JSON**, so re-running against it loops until no failures remain.
- Each card in **Approved-cards JSON** has exactly one **Card role**; only `elaboration` and `contrast` materially differ from `fact` in how they're generated.
- A **Sibling cloze** is one **Note** producing several cards; the default is the opposite (one fact → one note).

## Example dialogue

> **Dev:** "When the skill emits a multi-fact sentence as three separate Basic cards, should one of them be a **Sibling cloze** instead?"
> **Domain expert:** "No — **Sibling cloze** is reserved for facts bound to a shared context worth keeping intact. Three distinct facts in one sentence go into three notes; we vary phrasing across them rather than leaking the other answers as visible context."

> **Dev:** "The user re-ran the **Entry script** against yesterday's **Failures file** and one card landed. Where does it show up?"
> **Domain expert:** "Appended to the **Add-log**. A new **Failures file** is written for whatever still failed, with a fresh **Run-id**. The old failures file is left untouched — the tool never writes to its own input path."
