# anki-cards

Generate, review, and add Anki cards from source material to a local Anki collection via AnkiConnect.

## When to use

When the user wants to turn source material — pasted text, a file path, or a URL — into Anki cards and add them to their collection.

## Prerequisites

- Anki desktop is running with the AnkiConnect add-on installed (code: 2055492159).
- Python dependencies installed: `uv sync` in the project root.
- Verify Anki is reachable before generating cards:
  ```bash
  uv run python -c "from anki_client import AnkiClient; c = AnkiClient(); print('version:', c.invoke('version'))"
  ```

## Flow

### 1. Ingest source

Accept one of:

- **Pasted text**: ask for a short label if none given (used as the `source::` slug).
- **File path**: resolve and extract text. PDF → `pypdf`; docx → `python-docx`; md/txt/source files → read directly. Filename stem is the slug.
- **URL**: fetch with `trafilatura`. Refuse and ask the user to paste text if extraction is suspiciously thin (<500 chars extracted, >80% boilerplate ratio, or paywall/login keywords in the first 1 KB). Last meaningful path segment is the slug.

Normalize the slug: lowercase, alphanum + hyphens only.

If the source has explicit `##`+ headings (markdown) or `<h2>`+ (HTML), generate and review one section at a time. For unstructured sources, generate the full set then present the complete review table.

### 2. Pull collection state

```python
from anki_client import AnkiClient
c = AnkiClient()
decks = c.deck_names()
tags = c.get_tags()
```

Use the real deck list and tag list to ground suggestions. Never invent a deck. If you want to propose a new deck, present it as an option and ask the user to confirm — only then add it to `create_decks`.

### 3. Generate candidate cards

Apply the methodology below. Produce the minimum cards that cover the knowledge; do not pad to hit a count.

### 4. Run check-only validation

Write the candidate set to a temp JSON file and run:

```bash
uv run python add_cards.py /tmp/cards-candidate.json --check-only
```

Parse the JSON stdout to flag duplicates and validation errors in the review table before the user sees it.

### 5. Present review table

| # | role | type | Front / Cloze text | Back / Extra | deck | tags |
|---|------|------|--------------------|--------------|------|------|
| 0 | fact | Basic | What is IV? | Instrumental variable… | DS-Concepts | causal-inference::iv |
| 1 | elaboration | Basic | Why does IV identify LATE? | Complier subpopulation… | DS-Concepts | causal-inference::late |
| 2 | fact | Cloze | IV is {{c1::an instrument}} for … | LATE is the estimand. | DS-Concepts | causal-inference::late |

Mark duplicates ⚠️ and validation errors ❌. Elaboration cards are flagged so they are the first to prune.

### 6. Review loop

Let the user:
- Drop cards by index.
- Edit any field inline.
- Confirm or change decks and tags.
- Approve a new deck by name → add it to `create_decks`.
- Set `needs_review: true` if they want a second-pass tag (`needs-review`) appended to all cards.

Repeat until the user says "add" or "approve".

### 7. Write approved-cards JSON and run add_cards.py

```bash
uv run python add_cards.py /path/to/approved-cards.json
```

Parse the JSON stdout report. Relay:
- Summary line (Added N, skipped D duplicates, validation-failed V, add-failed F).
- The failures file path if any cards failed — prompt the user to re-run against it.

---

## Card-design methodology

### Format by knowledge type

| Knowledge type | Format |
|---------------|--------|
| Discrete concept with a definition or mechanism | Basic Q&A |
| Fact embedded in a meaningful sentence (context teaches) | Cloze |
| Pure cued recall with no surrounding context needed | Basic |
| Syntax or formula | Basic (exact form on back) or Cloze (blank the operative piece) |
| Two confusable items | Contrast card (`card_role: contrast`) |
| List or taxonomy | One Basic card per item ("what is the role of X?") — never "name all N" |
| Visual / spatial | Out of scope (v1); flag and skip |

**Basic-vs-Cloze tie-breaker:** if the surrounding sentence is itself worth seeing because the context teaches, use Cloze. If you want pure cued recall with no scaffolding, use Basic.

### Atomicity

One retrievable fact per card. When a sentence carries several distinct facts, reframe each into its own card. Reserve a single multi-cloze note (c1/c2/…) only for facts bound to a shared context worth keeping intact (steps of one procedure, parts of one definition).

Do not use the same-number multi-blank pattern (several spans on `c1`) except for a true single unit.

Vary phrasing and angle across a set of cards about one concept — this is not a license to generate multiple framings of the same fact.

### Elaboration cards

Generate a "why/how" elaboration card (`card_role: elaboration`) when the material has a real mechanism or causal structure worth retrieving on its own. **Bias toward generating:** a false positive (extra card pruned in review) is cheaper than a false negative (missed "why"). Cap a single concept at ~2–3 cards total.

Purely definitional or arbitrary facts: one card, no elaboration.

### Principles applied to every card

- **Atomicity**: one retrievable fact per card.
- **Active recall**: no yes/no or multiple-choice phrasing.
- **No orphan cards**: prompt is unambiguous out of order.
- **Concise answers**: short phrase or 1–2 cloze deletions, not a paragraph. Supporting detail goes in `Extra`.
- **Consistent terminology** across a set.

---

## Approved-cards JSON schema

```json
{
  "deck": "DS-Concepts",
  "default_tags": ["source::slug", "added::YYYY-MM-DD"],
  "needs_review": false,
  "create_decks": [],
  "cards": [
    {
      "note_type": "Basic",
      "fields": {"Front": "...", "Back": "..."},
      "tags": ["causal-inference::iv"],
      "deck": null,
      "card_role": "fact"
    },
    {
      "note_type": "Cloze",
      "fields": {"Text": "...{{c1::...}}...", "Extra": "..."},
      "tags": ["causal-inference::late"],
      "deck": null,
      "card_role": "elaboration"
    }
  ]
}
```

- `card_role` is `fact | elaboration | contrast`. Not sent to Anki; used in the review table and add-log.
- `deck: null` on a card means use the top-level `deck`. Override only for cards that genuinely belong in a different deck (rare).
- `create_decks` is populated only when the user explicitly approves a new deck during review. Empty by default.
- The failures file uses this exact schema and is itself a valid re-runnable input.

---

## Tag conventions

- **Hierarchy**: `::` separator.
- **No spaces**: use hyphens (`causal-inference`, not `causal inference`).
- **Existing tags**: matched case-insensitively; adopt the existing tag's **exact** casing. An existing `ML::Theory` stays `ML::Theory`, never becomes `ml::theory`.
- **New tags**: lowercase, `::` hierarchy, hyphenated segments.
- **Provenance tags** added automatically via `default_tags`: `source::<slug>` and `added::<YYYY-MM-DD>`.

---

## Re-run loop

If any cards fail, the pipeline writes `anki-runs/failures-<run-id>.json` in the approved-cards schema. Re-run against it:

```bash
uv run python add_cards.py anki-runs/failures-20260524T120000Z.json
```

Cards that now succeed append to `anki-runs/added.jsonl`. Cards that still fail go into a new failures file. Repeat until no failures file is written (terminal state — the report will say so).

The tool never writes to its own input path. The original failures file is left untouched.
