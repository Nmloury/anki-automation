# Anki Card Tool: Build Spec

Status: design decisions resolved via grilling session. Ready to hand to Claude Code, ideally through grill-with-docs so the rationale below is persisted into CONTEXT.md and ADRs as the code forms.

## Goal

Pass in a piece of context (pasted text, a file, or a URL), generate Anki cards in the format that best fits each piece of knowledge, review them in-conversation, then add them to a local Anki via AnkiConnect and sync. Runs locally from the machine where Anki desktop is open.

## Architecture

Two decoupled layers:

1. **Generation + review (the skill).** A Claude Code skill holds the card-design methodology and orchestrates the flow. It ingests context, produces candidate cards, presents a review table, takes edits/approval, then emits an approved-cards JSON file.
2. **Plumbing (deterministic Python).** A small AnkiConnect client and an entry script that reads the approved JSON, validates, dedups, normalizes tags, creates a deck only when explicitly approved, adds the notes, logs results, and triggers sync. No LLM dependency, so it is testable on its own.

Contract between layers is a JSON file (schema below). The skill never calls AnkiConnect directly; it shells out to the Python entry point.

## Suggested file layout

```
anki-tool/
  anki_client.py          # thin AnkiConnect HTTP wrapper
  add_cards.py            # entry point: validate -> dedup -> add -> log -> sync -> report
  tags.py                 # tag normalization + reuse matching
  config.py               # host/port, defaults, output dir
  skills/anki-cards/SKILL.md   # methodology + flow (Claude Code skill)
  anki-runs/              # outputs: added.jsonl (cumulative), failures-<run-id>.json (per run)
  tests/                  # client + dedup + tag + validation tests (mock AnkiConnect)
```

Folding `tags.py` into `add_cards.py` is fine; keep it separate only if it grows.

## AnkiConnect client (`anki_client.py`)

Thin wrapper over the HTTP API on `http://localhost:8765`. Use API version 6, but call the `version` action first and surface a clear error if it does not respond (means Anki desktop is not running or the add-on is not installed; install code is 2055492159).

Core: `invoke(action, **params)` that POSTs `{action, version, params}`, parses `{result, error}`, and raises on non-null `error`.

Required methods:

- `deck_names() -> list[str]`
- `model_names() -> list[str]`
- `model_field_names(model: str) -> list[str]`
- `get_tags() -> list[str]`
- `can_add_notes(notes: list[dict]) -> list[bool]`
- `add_notes(notes: list[dict]) -> list[int | None]`
- `create_deck(name: str) -> int`
- `find_notes(query: str) -> list[int]`
- `sync() -> None`

Do not hardcode field names. Cloze uses `Text` (+ optional `Extra`); Basic uses `Front`/`Back`. Resolve fields via `model_field_names` and validate the JSON's `fields` keys against the model before adding.

## Approved-cards JSON contract

```json
{
  "deck": "DS-Concepts",
  "default_tags": ["source::welcome-note-experiment", "added::2026-05-24"],
  "needs_review": true,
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
      "card_role": "elaboration"
    }
  ]
}
```

- Top-level `deck` is the default; a card may override with its own `deck` (rare; see Deck strategy).
- `default_tags` merge into every card's `tags`.
- `create_decks` is an allowlist of deck names the entry script is permitted to create (see ADR-0007). Any `deck` value not in `deck_names()` *and* not in this allowlist is a validation error. Populated by the skill only when the user explicitly approves a new deck during review.
- If `needs_review` is true, append a `needs-review` tag to every card so a second pass can be done in Anki's browser. The user strips it manually in Anki after the pass; the tool does not provide a strip command in v1.
- `card_role` (`fact` | `elaboration` | `contrast`) is metadata for the review table and the add-log; it lets elaboration cards be flagged and pruned fast. Not sent to Anki.
- The failures file uses this exact schema, so a failures file is itself a valid re-runnable input.

## Deck strategy (resolved)

Few broad decks; tags carry all fine-grained categorization. Rationale: Anki's scheduler and new/review limits are per-deck, so deep subdeck nesting fragments daily review and starves some subdecks. Few decks also support interleaving, which is the intended default review mode (review a broad deck so topics mix). Focused study is done with filtered decks by tag, not by carving out subdecks.

Tool behavior that follows from this:

- The tool never infers or invents a new deck. It defaults to mapping content to an existing deck (from `deck_names()`) plus proposed tags.
- A new deck is created only when the user explicitly signals one in the review step. There is no "separate cadence" heuristic; deck creation is a user decision, not an inference.

## Tags (resolved)

- Hierarchy uses `::`. Tags cannot contain spaces in Anki, so multiword segments use hyphens (`causal-inference`), not spaces.
- Reuse existing tags: match new tags against `get_tags()` case-insensitively. On a match, adopt the existing tag's exact casing so the tag tree is not fragmented (an existing `ML::Theory` is reused, not duplicated as `ml::theory`). For genuinely new tags, apply the convention: lowercase, `::` hierarchy, hyphenated segments.
- Provenance tags (`source::<slug>`, `added::<YYYY-MM-DD>`) are added via `default_tags` by the skill.
- Tags do the heavy lifting here because of the few-decks strategy, so tag hygiene matters more than it would in a many-decks setup.

## Input ingestion

The skill accepts pasted text, a file path, or a URL, and normalizes all three to plain text before generation.

- **Files**: resolve the path and extract text. PDF and docx go through text extraction; md, txt, and source files are read directly. Capture the filename as the source.
- **Links**: fetch the URL and extract the main content, stripping navigation and boilerplate (readability-style; `trafilatura` is a clean choice). Capture the URL as the source. Limits: paywalled or heavily JS-rendered pages extract poorly; surface a warning rather than generating cards from garbage.
- **Large sources**: segment by explicit heading structure (`##`+ in markdown, `<h2>`+ in HTML) and generate plus review one section at a time rather than one unreviewable batch. For unstructured text with no headings, treat the whole thing as one section; the skill may propose segmentation interactively if it judges the input too long, but does not auto-split on token count. Match card density to the material; do not pad to hit a count.
- **Provenance**: the resolved source is written into a `source::<slug>` tag automatically and merged via `default_tags`. Slug derivation: URLs use the last meaningful path segment, lowercased, alphanum + hyphens. Files use the filename stem, same normalization. Pasted text requires a user-provided label; the skill asks if missing.
- **Re-ingestion**: exact first-field duplicates are caught by `can_add_notes`; a rephrased front from re-reading the same source will not be. Near-duplicate suppression is a known gap, not a feature.

## Card-design methodology (skill body)

The core of the skill. No fixed ratio of card types. Select the format from the knowledge type, and apply the resolved decisions below.

### Format selection by knowledge type

- **Discrete concept with a definition or mechanism** -> Basic Q&A for the "what."
- **A fact embedded in a relationship or sentence** -> Cloze, when the surrounding sentence is itself worth seeing (the context teaches). If you want pure cued recall with no scaffolding, use Basic instead. This is the Basic-vs-Cloze tie-breaker.
- **Syntax or a formula** -> Basic card holding the exact form on the back (self-graded recall), or a Cloze blanking the operative piece. No type-in-answer note type (it punishes trivial string differences and trains frustration).
- **Two confusable items** (Type I vs Type II error, precision vs recall) -> a dedicated contrast card asking how they differ (`card_role: contrast`).
- **A list or taxonomy** -> decompose into per-item "what is the role of X" cards. Never one "name all N" card.
- **Visual / spatial** -> out of scope for v1 (image occlusion needs a separate add-on); flag and skip.

### Atomicity and decomposition (resolved)

When a source sentence carries several distinct facts, reframe each into its own minimal card by default. Do not default to one note with sibling cloze deletions (c1/c2/c3), because sibling cards leak the other answers as visible context and train pattern-matching to the sentence shape rather than retrieval of the fact.

- Reserve a single multi-cloze sibling note only for facts bound to a shared context worth keeping intact (steps of one procedure, parts of one definition).
- Do not use the same-number multi-blank pattern (several spans on `c1`) except for a true single unit.
- Across a set of cards about one concept, vary the phrasing and angle rather than producing structurally parallel prompts. This varies framing across distinct facts; it does not mean generating multiple framings of the same fact (that is bloat).

### Elaboration cards (resolved)

Generate "why/how" elaboration cards selectively, gated on whether the material actually has a mechanism or causal structure worth retrieving on its own.

- Arbitrary or purely definitional facts get one card; no forced "why."
- Mechanism- or cause-bearing facts get one elaboration card (`card_role: elaboration`).
- **Asymmetry to apply:** when a plausible "why" exists, err toward generating the elaboration card. A false positive (an extra card pruned in review) is cheaper than a false negative (a missed "why" that should have been revisited). Review is the backstop.
- Cap a single concept at roughly 2-3 cards total.
- Flag elaboration cards in the review table so they are the easy first thing to prune.

### Principles applied to every card

- Atomicity: one retrievable fact per card.
- Active recall over recognition: no yes/no or multiple-choice phrasing.
- No orphan cards: enough cue that the prompt is unambiguous out of order.
- Concise answers: a short phrase or one to two cloze deletions, not a paragraph. Supporting detail goes in `Extra`.
- Consistent terminology across a set.

### Flow the skill runs

1. Take the context (see Input ingestion). Pull `deck_names()` and `get_tags()` so deck and tag suggestions are grounded in the real collection.
2. Generate candidate cards using the methodology above.
3. Present a review table in chat: index, card_role, note type, front/cloze text, back/extra, proposed deck, tags. Run `add_cards.py --check-only` so duplicates and validation errors are flagged in the table before commit.
4. Let the user edit, drop, or approve. Confirm deck choice (existing, or explicitly request a new deck) and tags here.
5. Write the approved set to JSON and run `add_cards.py`.
6. Relay the report, including the failures file path if any.

## Entry script (`add_cards.py`) behavior (resolved)

Pipeline:

1. **Load and validate deterministically**, before any add call. Reject and report as validation errors: unknown note type, field keys that do not match the model, a Cloze note with no `{{c1::}}` deletion, an empty first field. These never reach Anki.
2. **Resolve decks.** Map each card to its deck. Create a deck only if it was explicitly approved upstream; never silently invent one.
3. **Normalize and reconcile tags** (see Tags).
4. **Dedup** via `can_add_notes`, collection-wide (`duplicateScope` unset). Skip the `false` ones and collect them as skipped-duplicates. Note: detection keys on first field within a note type, so this is a backstop for re-runs and overlapping sources, not semantic dedup.
5. **Add** the survivors via `add_notes`. Any `null` in the result is an add-failure: collect it; do not auto-retry (failures are deterministic data problems, and retry risks a double-add).
6. **Log** each successful add to `anki-runs/added.jsonl` (append): source, deck, tags, note_type, card_role, timestamp, note id.
7. **Write failures** (if any) to `anki-runs/failures-<run-id>.json` in the approved-cards schema.
8. **Sync** the successes regardless of partial failures.
9. **Report**: added N, skipped D duplicates (with fronts), validation-failed V, add-failed F, plus the exact failures file path written.

Behavior is **add-what-you-can**, not atomic: a partial batch landing is acceptable because each card is independent and the failures file makes the remainder recoverable.

Flags:

- `--check-only`: run steps 1 to 4 and print what would be added vs skipped vs validation-failed. No writes, no log, no sync. Used to enrich the review table.

## Failure handling and re-runs (resolved)

Invariant: **the tool never writes to its own input path.** Three artifacts with distinct roles:

- `added.jsonl`: cumulative, append-only, spans all runs. Successes from a re-run append here.
- `failures-<run-id>.json`: per run, immutable, written fresh each invocation in the approved-cards schema. Never updated in place.
- The input: whatever file or source was pointed at; read-only from the tool's view.

Re-run loop: point `add_cards.py` at the latest `failures-<run-id>.json`. Cards that now succeed append to `added.jsonl`; cards that still fail are written to a new `failures-<newer-run-id>.json`. Repeat against the newest failures file until it comes back empty, at which point no failures file is written and the report states everything cleared (terminal state).

- `run-id` is a sortable timestamp, so the newest failures file is unambiguous, and the end-of-run report prints the exact path to re-run against.
- Re-run safety is covered by the `can_add_notes` pre-check: a card that actually landed on a prior run is caught as a duplicate, not double-added.
- Output layout is flat files in a configurable output dir (default `./anki-runs/`). Per-run subdirectories are unnecessary at this scope.

## Implementation notes

- **Python 3.11+**, managed with `uv` (`pyproject.toml` only, no `requirements.txt`). 3.11 gives stdlib `tomllib` for the deferred config-file path.
- **URL extraction**: `trafilatura` only, no fallback chain, no headless rendering. Refuse to generate when extraction trips a length floor (~500 chars), boilerplate ratio (~20% of raw HTML), or paywall/login keyword scan on the first 1KB.
- **PDF / docx extraction**: `pypdf` and `python-docx`. Same "refuse on suspiciously thin output" punt as URLs.
- **`run_id` format**: `YYYYMMDDTHHMMSSZ` (compact ISO 8601 UTC, no separators). Sorts lexicographically and is filesystem-safe.
- **`anki-runs/` directory**: created lazily on first write by the entry script. No startup-time check.
- **Mock AnkiConnect for tests**: stateful in-process fake injected at the client's `invoke()` seam (not over HTTP). Implements `version`, deck/model/tag listing, real first-field collection-wide `can_add_notes` dedup, `add_notes` with injectable per-index `null` for partial-failure tests, `create_deck`, and `sync` with injectable failure. No `find_notes`, no add-side validation, no tag normalization in the fake — those live in the entry script and are tested there.
- **End-of-run report**: machine-parseable JSON to stdout (single document with per-card `index`, `status`, optional `reason`/`note_id`), short human summary to stderr. One shape for both `run` and `--check-only` modes, distinguished by the `mode` field. Tool-level errors emit `{"error": "...", "message": "..."}` and exit 1; completed runs exit 0 regardless of per-card failures.
- **`added.jsonl` row shape**: `{ts, run_id, note_id, note_type, deck, tags, needs_review, fields}`. One row per note (a sibling-cloze note is one row). Successes only — failures and skips never go in this file.

## Out of scope for v1

Image occlusion, media/audio embedding, type-in-answer note types, LaTeX/MathJax beyond what plain field content supports, semantic (near-duplicate) dedup. Note types beyond Basic and Cloze are not supported.

## Deferred / open TODOs

- **Notion integration.** Push the add-log into the personal Notion (PARA) system. Deliberately deferred: the local `added.jsonl` is the clean seam, and an existing pipeline (n8n / Make) can later consume it rather than baking Notion auth and a new failure mode into this tool. Tracked so it is not forgotten.
- Semantic near-duplicate detection across re-ingested or overlapping sources.
- Image occlusion support if visual material becomes common.
- **JavaScript-rendered page support.** URL ingestion currently uses `trafilatura` only and refuses to generate cards from pages where extraction trips the length-floor / boilerplate-ratio / paywall-keyword heuristics. Adding Playwright or similar headless rendering is deferred; the user can paste article text directly as a workaround.
- **`--config <path>` TOML overlay for publish-readiness.** v1 uses `config.py` defaults + `ANKI_TOOL_*` env vars (single-user local tool). If/when published for others, add a `--config <path>` flag that reads TOML and overlays on the existing chain (precedence: defaults < config file < env vars < CLI flags). Additive change; no migration. Also enables multi-profile (work vs personal Anki) for free.

## Acceptance criteria

- Client lists decks, models, fields, and tags against a running Anki, and fails with a clear message when Anki is not running.
- `add_cards.py --check-only` reports add vs skip vs validation-failed with no writes and no sync.
- Deterministic validation rejects unknown note types, mismatched field keys, cloze-less Cloze notes, and empty first fields before any add call.
- Basic and Cloze both add with correct field mapping.
- Duplicates are detected collection-wide, skipped, and reported.
- New tags are normalized; existing tags are reused with their original casing.
- A deck is created only when explicitly approved; the tool never invents one.
- Each successful add is appended to `added.jsonl`; failures are written to a fresh `failures-<run-id>.json` in re-runnable schema.
- Partial batches land; the tool never writes to its input path.
- Sync runs after a successful add; failures are surfaced, not swallowed.
- Re-running against a failures file resolves the recoverable subset and writes a new failures file for the residual, terminating cleanly when empty.
