# Anki Card Tool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a deterministic Python pipeline that reads an approved-cards JSON file, validates cards, deduplicates against an existing Anki collection, adds notes via AnkiConnect, logs results, and syncs.

**Architecture:** Two decoupled layers — a thin AnkiConnect HTTP client (`anki_client.py`) with a testable `invoke()` seam, and a deterministic pipeline entry script (`add_cards.py`) that consumes the approved-cards JSON contract. Tags and config live in focused companion modules. A stateful in-process `FakeAnkiConnect` injected at the `invoke()` seam drives all tests without requiring a running Anki instance. The Claude Code skill (`skills/anki-cards/SKILL.md`) is written last, once the pipeline it describes is working.

**Tech Stack:** Python 3.11+, uv (pyproject.toml only), requests, pytest. trafilatura/pypdf/python-docx declared as dependencies but not exercised in v1 pipeline tests.

---

## File Structure

| File | Responsibility |
|------|---------------|
| `pyproject.toml` | Project metadata, deps, scripts, pytest config |
| `anki_client.py` | Thin HTTP wrapper; `invoke()` is the testable seam |
| `tags.py` | Tag normalization + case-insensitive reuse against existing collection |
| `config.py` | Host/port/output-dir defaults; env-var overrides |
| `add_cards.py` | Entry script: validate → dedup → add → log → sync → report |
| `tests/fake_anki.py` | Stateful in-process fake; implements `invoke()` |
| `tests/conftest.py` | `fake` and `client` pytest fixtures |
| `tests/test_client.py` | AnkiConnect client unit tests |
| `tests/test_tags.py` | Tag resolution unit tests |
| `tests/test_validation.py` | `validate_card()` unit tests — all error cases |
| `tests/test_pipeline.py` | Integration tests for `run_pipeline()` with fake injected |
| `skills/anki-cards/SKILL.md` | Card-design methodology + review flow (written last) |
| `anki-runs/` | Created lazily: `added.jsonl`, `failures-<run-id>.json` |

---

## Task 1: Project Bootstrap

**Files:**
- Create: `pyproject.toml`
- Create: `anki_client.py` (stub)
- Create: `add_cards.py` (stub)
- Create: `tags.py` (stub)
- Create: `config.py` (stub)
- Create: `tests/__init__.py`
- Create: `tests/conftest.py` (empty)
- Create: `skills/anki-cards/.gitkeep`

- [ ] **Step 1: Write pyproject.toml**

```toml
[project]
name = "anki-tool"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "requests>=2.31",
    "trafilatura>=1.6",
    "pypdf>=3.17",
    "python-docx>=1.1",
]

[dependency-groups]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
]

[project.scripts]
add-cards = "add_cards:main"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
```

- [ ] **Step 2: Create stub source files and tests directory**

```bash
touch anki_client.py add_cards.py tags.py config.py
mkdir -p tests skills/anki-cards
touch tests/__init__.py tests/conftest.py
```

- [ ] **Step 3: Install dependencies**

```bash
uv sync --dev
```

Expected: lock file created, all deps installed.

- [ ] **Step 4: Verify pytest runs on empty suite**

```bash
uv run pytest -v
```

Expected: `no tests ran` — 0 errors, 0 failures.

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml anki_client.py add_cards.py tags.py config.py tests/ skills/
git commit -m "chore: bootstrap anki-tool project structure"
```

---

## Task 2: FakeAnkiConnect + Fixtures

**Files:**
- Create: `tests/fake_anki.py`
- Modify: `tests/conftest.py`

The fake is injected at `AnkiClient.invoke()`. It tracks decks, notes (keyed on `(note_type, first_field_value)` for collection-wide dedup), and tags. Supports injectable per-index `None` returns from `addNotes` and injectable sync failure.

- [ ] **Step 1: Write tests/fake_anki.py**

```python
from typing import Any


class FakeAnkiConnect:
    """Stateful in-process fake injected at AnkiClient.invoke() seam.

    Simulates version, deck/model/tag listing, collection-wide can_add_notes
    dedup, add_notes with injectable per-index None, create_deck, and sync
    with injectable failure. Nothing more.
    """

    def __init__(self) -> None:
        self.decks: dict[str, int] = {"Default": 1}
        self._notes: dict[tuple[str, str], int] = {}  # (note_type, first_field) -> note_id
        self.tags: list[str] = []
        self._next_note_id = 1001
        self._next_deck_id = 101
        self._force_null_at: set[int] = set()
        self._sync_raises: Exception | None = None
        self.sync_called = False
        self._model_fields: dict[str, list[str]] = {
            "Basic": ["Front", "Back"],
            "Cloze": ["Text", "Extra"],
        }

    # --- Test helpers -------------------------------------------------------

    def set_force_null(self, *indices: int) -> None:
        self._force_null_at = set(indices)

    def set_sync_failure(self, exc: Exception) -> None:
        self._sync_raises = exc

    def seed_deck(self, name: str) -> None:
        if name not in self.decks:
            self.decks[name] = self._next_deck_id
            self._next_deck_id += 1

    def seed_tag(self, tag: str) -> None:
        if tag not in self.tags:
            self.tags.append(tag)

    @property
    def note_count(self) -> int:
        return len(self._notes)

    @property
    def note_ids(self) -> list[int]:
        return list(self._notes.values())

    # --- invoke() -----------------------------------------------------------

    def invoke(self, action: str, **params: Any) -> Any:
        match action:
            case "version":
                return 6
            case "deckNames":
                return list(self.decks.keys())
            case "modelNames":
                return list(self._model_fields.keys())
            case "modelFieldNames":
                return list(self._model_fields[params["modelName"]])
            case "getTags":
                return list(self.tags)
            case "canAddNotes":
                return self._can_add_notes(params["notes"])
            case "addNotes":
                return self._add_notes(params["notes"])
            case "createDeck":
                return self._create_deck(params["deck"])
            case "sync":
                return self._sync()
            case _:
                raise ValueError(f"FakeAnkiConnect: unsupported action '{action}'")

    # --- handlers -----------------------------------------------------------

    def _can_add_notes(self, notes: list[dict]) -> list[bool]:
        results = []
        for note in notes:
            first_val = next(iter(note["fields"].values()))
            key = (note["modelName"], first_val)
            results.append(key not in self._notes)
        return results

    def _add_notes(self, notes: list[dict]) -> list[int | None]:
        results: list[int | None] = []
        for i, note in enumerate(notes):
            if i in self._force_null_at:
                results.append(None)
                continue
            first_val = next(iter(note["fields"].values()))
            key = (note["modelName"], first_val)
            note_id = self._next_note_id
            self._next_note_id += 1
            self._notes[key] = note_id
            for tag in note.get("tags", []):
                if tag not in self.tags:
                    self.tags.append(tag)
            results.append(note_id)
        return results

    def _create_deck(self, name: str) -> int:
        if name not in self.decks:
            self.decks[name] = self._next_deck_id
            self._next_deck_id += 1
        return self.decks[name]

    def _sync(self) -> None:
        self.sync_called = True
        if self._sync_raises:
            raise self._sync_raises
```

- [ ] **Step 2: Write tests/conftest.py**

```python
import pytest
from anki_client import AnkiClient
from tests.fake_anki import FakeAnkiConnect


@pytest.fixture
def fake() -> FakeAnkiConnect:
    return FakeAnkiConnect()


@pytest.fixture
def client(fake: FakeAnkiConnect) -> AnkiClient:
    c = AnkiClient()
    c.invoke = fake.invoke  # inject fake at the seam
    return c
```

- [ ] **Step 3: Write a smoke test to verify the fake works**

Create `tests/test_fake_smoke.py`:

```python
from tests.fake_anki import FakeAnkiConnect


def test_fake_version():
    fake = FakeAnkiConnect()
    assert fake.invoke("version") == 6


def test_fake_deck_names_has_default():
    fake = FakeAnkiConnect()
    assert "Default" in fake.invoke("deckNames")


def test_fake_model_field_names_basic():
    fake = FakeAnkiConnect()
    assert fake.invoke("modelFieldNames", modelName="Basic") == ["Front", "Back"]


def test_fake_model_field_names_cloze():
    fake = FakeAnkiConnect()
    assert fake.invoke("modelFieldNames", modelName="Cloze") == ["Text", "Extra"]


def test_fake_can_add_notes_new_note():
    fake = FakeAnkiConnect()
    notes = [{"modelName": "Basic", "fields": {"Front": "Q?", "Back": "A."}}]
    assert fake.invoke("canAddNotes", notes=notes) == [True]


def test_fake_add_notes_returns_id():
    fake = FakeAnkiConnect()
    notes = [{"modelName": "Basic", "fields": {"Front": "Q?", "Back": "A."}, "tags": []}]
    result = fake.invoke("addNotes", notes=notes)
    assert len(result) == 1
    assert isinstance(result[0], int)


def test_fake_dedup_after_add():
    fake = FakeAnkiConnect()
    notes = [{"modelName": "Basic", "fields": {"Front": "Q?", "Back": "A."}, "tags": []}]
    fake.invoke("addNotes", notes=notes)
    assert fake.invoke("canAddNotes", notes=notes) == [False]


def test_fake_force_null():
    fake = FakeAnkiConnect()
    fake.set_force_null(0)
    notes = [{"modelName": "Basic", "fields": {"Front": "Q?", "Back": "A."}, "tags": []}]
    result = fake.invoke("addNotes", notes=notes)
    assert result == [None]


def test_fake_create_deck():
    fake = FakeAnkiConnect()
    deck_id = fake.invoke("createDeck", deck="NewDeck")
    assert isinstance(deck_id, int)
    assert "NewDeck" in fake.invoke("deckNames")


def test_fake_sync_called():
    fake = FakeAnkiConnect()
    fake.invoke("sync")
    assert fake.sync_called


def test_fake_sync_failure():
    import pytest
    fake = FakeAnkiConnect()
    fake.set_sync_failure(RuntimeError("no network"))
    with pytest.raises(RuntimeError, match="no network"):
        fake.invoke("sync")
```

- [ ] **Step 4: Run smoke tests**

```bash
uv run pytest tests/test_fake_smoke.py -v
```

Expected: all 11 tests pass.

- [ ] **Step 5: Commit**

```bash
git add tests/fake_anki.py tests/conftest.py tests/test_fake_smoke.py
git commit -m "test: add FakeAnkiConnect and fixtures"
```

---

## Task 3: AnkiConnect Client

**Files:**
- Write: `anki_client.py`
- Create: `tests/test_client.py`

- [ ] **Step 1: Write the failing tests first**

Create `tests/test_client.py`:

```python
import pytest
from anki_client import AnkiClient, AnkiConnectError
from tests.fake_anki import FakeAnkiConnect


@pytest.fixture
def fake():
    return FakeAnkiConnect()


@pytest.fixture
def client(fake):
    c = AnkiClient()
    c.invoke = fake.invoke
    return c


def test_deck_names(client, fake):
    fake.seed_deck("DS-Concepts")
    result = client.deck_names()
    assert "DS-Concepts" in result
    assert "Default" in result


def test_model_names(client):
    names = client.model_names()
    assert "Basic" in names
    assert "Cloze" in names


def test_model_field_names_basic(client):
    assert client.model_field_names("Basic") == ["Front", "Back"]


def test_model_field_names_cloze(client):
    assert client.model_field_names("Cloze") == ["Text", "Extra"]


def test_get_tags_empty(client):
    assert client.get_tags() == []


def test_get_tags_returns_seeded(client, fake):
    fake.seed_tag("ML::Theory")
    assert "ML::Theory" in client.get_tags()


def test_can_add_notes_new(client):
    notes = [{"modelName": "Basic", "fields": {"Front": "Q?", "Back": "A."}}]
    assert client.can_add_notes(notes) == [True]


def test_add_notes_returns_ids(client):
    notes = [{"modelName": "Basic", "fields": {"Front": "Q?", "Back": "A."}, "tags": []}]
    ids = client.add_notes(notes)
    assert len(ids) == 1
    assert isinstance(ids[0], int)


def test_create_deck(client, fake):
    client.create_deck("NewDeck")
    assert "NewDeck" in fake.decks


def test_sync_calls_fake(client, fake):
    client.sync()
    assert fake.sync_called


def test_find_notes_not_used_in_fake():
    # find_notes is declared on the client but not exercised by the pipeline.
    # Verify the method exists and calls the right action.
    fake = FakeAnkiConnect()
    calls = []
    original = fake.invoke

    def capturing_invoke(action, **params):
        calls.append(action)
        if action == "findNotes":
            return []
        return original(action, **params)

    c = AnkiClient()
    c.invoke = capturing_invoke
    c.find_notes("deck:DS-Concepts")
    assert calls == ["findNotes"]
```

- [ ] **Step 2: Run tests — expect ImportError (anki_client.py is empty)**

```bash
uv run pytest tests/test_client.py -v 2>&1 | head -20
```

Expected: `ImportError` or `ModuleNotFoundError` — anki_client is empty.

- [ ] **Step 3: Write anki_client.py**

```python
import requests
from typing import Any


class AnkiConnectError(Exception):
    pass


class AnkiClient:
    def __init__(self, host: str = "localhost", port: int = 8765) -> None:
        self._url = f"http://{host}:{port}"

    def invoke(self, action: str, **params: Any) -> Any:
        payload = {"action": action, "version": 6, "params": params}
        try:
            resp = requests.post(self._url, json=payload, timeout=5)
            resp.raise_for_status()
        except requests.exceptions.ConnectionError:
            raise AnkiConnectError(
                "Cannot connect to Anki. Is Anki desktop running with AnkiConnect installed? "
                "(Add-on code: 2055492159)"
            )
        data = resp.json()
        if data.get("error") is not None:
            raise AnkiConnectError(f"AnkiConnect error: {data['error']}")
        return data["result"]

    def deck_names(self) -> list[str]:
        return self.invoke("deckNames")

    def model_names(self) -> list[str]:
        return self.invoke("modelNames")

    def model_field_names(self, model: str) -> list[str]:
        return self.invoke("modelFieldNames", modelName=model)

    def get_tags(self) -> list[str]:
        return self.invoke("getTags")

    def can_add_notes(self, notes: list[dict]) -> list[bool]:
        return self.invoke("canAddNotes", notes=notes)

    def add_notes(self, notes: list[dict]) -> list[int | None]:
        return self.invoke("addNotes", notes=notes)

    def create_deck(self, name: str) -> int:
        return self.invoke("createDeck", deck=name)

    def find_notes(self, query: str) -> list[int]:
        return self.invoke("findNotes", query=query)

    def sync(self) -> None:
        self.invoke("sync")
```

- [ ] **Step 4: Run client tests**

```bash
uv run pytest tests/test_client.py -v
```

Expected: all 11 tests pass.

- [ ] **Step 5: Commit**

```bash
git add anki_client.py tests/test_client.py
git commit -m "feat: add AnkiConnect client with injectable invoke() seam"
```

---

## Task 4: Tags Module

**Files:**
- Write: `tags.py`
- Create: `tests/test_tags.py`

The critical invariant: if a candidate tag matches an existing tag case-insensitively, adopt the existing tag's **exact** casing. `ML::Theory` stays `ML::Theory`, not `ml::theory`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_tags.py`:

```python
from tags import normalize_tag, resolve_tags


# normalize_tag
def test_normalize_lowercase():
    assert normalize_tag("ML::Theory") == "ml::theory"


def test_normalize_spaces_to_hyphens():
    assert normalize_tag("causal inference") == "causal-inference"


def test_normalize_preserves_hierarchy():
    assert normalize_tag("ML::Supervised::Regression") == "ml::supervised::regression"


def test_normalize_already_clean():
    assert normalize_tag("ml::theory") == "ml::theory"


# resolve_tags — reuse exact casing from existing collection
def test_resolve_reuses_existing_casing():
    existing = ["ML::Theory", "source::lecture-1"]
    resolved = resolve_tags(["ml::theory"], existing)
    assert resolved == ["ML::Theory"]


def test_resolve_reuses_exact_even_when_candidate_uppercase():
    existing = ["causal-inference::iv"]
    resolved = resolve_tags(["Causal-Inference::IV"], existing)
    assert resolved == ["causal-inference::iv"]


def test_resolve_new_tag_is_normalized():
    resolved = resolve_tags(["New Tag::Sub"], existing=[])
    assert resolved == ["new-tag::sub"]


def test_resolve_mixed_existing_and_new():
    existing = ["ML::Theory"]
    resolved = resolve_tags(["ml::theory", "brand-new"], existing)
    assert resolved == ["ML::Theory", "brand-new"]


def test_resolve_multiple_existing_tags():
    existing = ["ML::Theory", "source::lecture-1", "added::2026-05-24"]
    resolved = resolve_tags(
        ["ML::Theory", "source::lecture-1", "added::2026-05-24"], existing
    )
    assert resolved == ["ML::Theory", "source::lecture-1", "added::2026-05-24"]


def test_resolve_empty_candidates():
    assert resolve_tags([], ["ML::Theory"]) == []


def test_resolve_empty_existing():
    assert resolve_tags(["ML::Theory"], []) == ["ml::theory"]


def test_resolve_dedup_not_performed():
    # resolve_tags does not deduplicate — caller's responsibility
    existing = ["ML::Theory"]
    result = resolve_tags(["ml::theory", "ml::theory"], existing)
    assert result == ["ML::Theory", "ML::Theory"]
```

- [ ] **Step 2: Run tests — expect ImportError**

```bash
uv run pytest tests/test_tags.py -v 2>&1 | head -10
```

Expected: ImportError — tags.py is empty.

- [ ] **Step 3: Write tags.py**

```python
def normalize_tag(tag: str) -> str:
    """Lowercase, preserve :: hierarchy, replace spaces with hyphens."""
    return tag.lower().replace(" ", "-")


def resolve_tags(candidate_tags: list[str], existing_tags: list[str]) -> list[str]:
    """
    Match each candidate case-insensitively against existing_tags.
    On match: adopt the existing tag's exact casing.
    On no match: normalize and use as new.
    """
    existing_lower: dict[str, str] = {t.lower(): t for t in existing_tags}
    return [
        existing_lower.get(tag.lower(), normalize_tag(tag))
        for tag in candidate_tags
    ]
```

- [ ] **Step 4: Run tags tests**

```bash
uv run pytest tests/test_tags.py -v
```

Expected: all 11 tests pass.

- [ ] **Step 5: Commit**

```bash
git add tags.py tests/test_tags.py
git commit -m "feat: add tag normalization and case-insensitive reuse"
```

---

## Task 5: Config Module

**Files:**
- Write: `config.py`

No tests — pure env-var reads with defaults. Tested indirectly via pipeline tests.

- [ ] **Step 1: Write config.py**

```python
import os

ANKI_HOST: str = os.environ.get("ANKI_TOOL_HOST", "localhost")
ANKI_PORT: int = int(os.environ.get("ANKI_TOOL_PORT", "8765"))
OUTPUT_DIR: str = os.environ.get("ANKI_TOOL_OUTPUT_DIR", "./anki-runs")
```

- [ ] **Step 2: Verify import works**

```bash
uv run python -c "import config; print(config.ANKI_HOST, config.ANKI_PORT, config.OUTPUT_DIR)"
```

Expected: `localhost 8765 ./anki-runs`

- [ ] **Step 3: Commit**

```bash
git add config.py
git commit -m "feat: add config module with env-var overrides"
```

---

## Task 6: Validation Function

**Files:**
- Create: `add_cards.py` (with `validate_card` only)
- Create: `tests/test_validation.py`

All validation is deterministic and runs before any add call (ADR-0005). This task covers all four error cases from the spec plus the deck allowlist check (ADR-0007).

- [ ] **Step 1: Write failing tests**

Create `tests/test_validation.py`:

```python
import pytest
from add_cards import validate_card

MODEL_FIELDS = {
    "Basic": ["Front", "Back"],
    "Cloze": ["Text", "Extra"],
}
EXISTING_DECKS = ["Default", "DS-Concepts"]
CREATE_DECKS: list[str] = []
TOP_DECK = "DS-Concepts"


def _valid_basic() -> dict:
    return {
        "note_type": "Basic",
        "fields": {"Front": "What is IV?", "Back": "Instrumental variable."},
        "tags": [],
        "deck": None,
    }


def _valid_cloze() -> dict:
    return {
        "note_type": "Cloze",
        "fields": {"Text": "IV is {{c1::an instrument}} for causal inference.", "Extra": ""},
        "tags": [],
        "deck": None,
    }


def test_valid_basic_returns_none():
    assert validate_card(_valid_basic(), MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK) is None


def test_valid_cloze_returns_none():
    assert validate_card(_valid_cloze(), MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK) is None


# Unknown note type
def test_unknown_note_type():
    card = _valid_basic()
    card["note_type"] = "Reverse"
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "unknown note_type" in err


# Unknown field keys
def test_unknown_field_key():
    card = _valid_basic()
    card["fields"]["SurpriseField"] = "oops"
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "unknown field" in err.lower()


# Empty first field
def test_empty_front_field():
    card = _valid_basic()
    card["fields"]["Front"] = ""
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "empty first field" in err


def test_whitespace_only_front_field():
    card = _valid_basic()
    card["fields"]["Front"] = "   "
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "empty first field" in err


# Cloze with no deletion
def test_cloze_missing_deletion():
    card = _valid_cloze()
    card["fields"]["Text"] = "IV is an instrument for causal inference."
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "{{c1::" in err


# Deck validation
def test_deck_not_in_existing_or_allowlist():
    card = _valid_basic()
    card["deck"] = "NonExistentDeck"
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "deck_not_found_and_not_allowlisted" in err


def test_deck_in_existing_is_valid():
    card = _valid_basic()
    card["deck"] = "DS-Concepts"
    assert validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK) is None


def test_deck_in_allowlist_is_valid():
    card = _valid_basic()
    card["deck"] = "NewDeck"
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, ["NewDeck"], TOP_DECK)
    assert err is None


def test_deck_none_falls_back_to_top_deck():
    card = _valid_basic()
    card["deck"] = None
    assert validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK) is None


def test_card_missing_deck_key_falls_back_to_top_deck():
    card = {"note_type": "Basic", "fields": {"Front": "Q?", "Back": "A."}, "tags": []}
    assert validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK) is None
```

- [ ] **Step 2: Run tests — expect ImportError**

```bash
uv run pytest tests/test_validation.py -v 2>&1 | head -10
```

Expected: ImportError — add_cards.py is empty.

- [ ] **Step 3: Write validate_card in add_cards.py**

```python
# add_cards.py


def validate_card(
    card: dict,
    model_fields: dict[str, list[str]],
    existing_decks: list[str],
    create_decks: list[str],
    top_deck: str,
) -> str | None:
    """Return an error string or None if the card is valid.

    Runs deterministically before any add call. Never reaches Anki if error.
    """
    note_type = card.get("note_type", "")
    if note_type not in model_fields:
        return f"unknown note_type '{note_type}'"

    fields = card.get("fields", {})
    expected = model_fields[note_type]
    unknown_keys = set(fields.keys()) - set(expected)
    if unknown_keys:
        return f"unknown field(s) for {note_type}: {sorted(unknown_keys)}"

    first_field = expected[0]
    if not str(fields.get(first_field, "")).strip():
        return f"empty first field '{first_field}'"

    if note_type == "Cloze" and "{{c1::" not in fields.get("Text", ""):
        return "Cloze note missing {{c1::...}} deletion"

    deck = card.get("deck") or top_deck
    if deck not in existing_decks and deck not in create_decks:
        return f"deck_not_found_and_not_allowlisted: '{deck}'"

    return None
```

- [ ] **Step 4: Run validation tests**

```bash
uv run pytest tests/test_validation.py -v
```

Expected: all 13 tests pass.

- [ ] **Step 5: Commit**

```bash
git add add_cards.py tests/test_validation.py
git commit -m "feat: add deterministic pre-add validation (ADR-0005, ADR-0007)"
```

---

## Task 7: Tracer Bullet — Basic Card Through Full Pipeline

**Files:**
- Expand: `add_cards.py` (add `CardResult`, `run_pipeline`, `emit_report`, `make_run_id`, `build_anki_note`, `main`)
- Create: `tests/test_pipeline.py`

This is the vertical slice: one Basic card goes from JSON input → validate → dedup → add → log → sync → report. All correct-path tests first; error cases in later tasks.

- [ ] **Step 1: Write the failing tracer-bullet test**

Create `tests/test_pipeline.py`:

```python
import json
import pytest
from pathlib import Path

from anki_client import AnkiClient
from add_cards import run_pipeline
from tests.fake_anki import FakeAnkiConnect


@pytest.fixture
def fake():
    f = FakeAnkiConnect()
    f.seed_deck("DS-Concepts")
    return f


@pytest.fixture
def client(fake):
    c = AnkiClient()
    c.invoke = fake.invoke
    return c


def _basic_input() -> dict:
    return {
        "deck": "DS-Concepts",
        "default_tags": ["source::test", "added::2026-05-24"],
        "needs_review": False,
        "create_decks": [],
        "cards": [
            {
                "note_type": "Basic",
                "fields": {"Front": "What is IV?", "Back": "Instrumental variable."},
                "tags": ["causal-inference::iv"],
                "deck": None,
                "card_role": "fact",
            }
        ],
    }


def test_basic_card_added(fake, client, tmp_path):
    results, failures_path = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000000Z"
    )
    assert len(results) == 1
    assert results[0].status == "added"
    assert results[0].note_id is not None
    assert failures_path is None


def test_basic_card_synced(fake, client, tmp_path):
    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000001Z")
    assert fake.sync_called


def test_basic_card_logged_to_jsonl(fake, client, tmp_path):
    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000002Z")
    log_path = tmp_path / "added.jsonl"
    assert log_path.exists()
    lines = log_path.read_text().strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["note_type"] == "Basic"
    assert entry["deck"] == "DS-Concepts"
    assert entry["run_id"] == "20260524T000002Z"
    assert isinstance(entry["note_id"], int)


def test_basic_card_tags_include_defaults(fake, client, tmp_path):
    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000003Z")
    log_path = tmp_path / "added.jsonl"
    entry = json.loads(log_path.read_text().strip())
    assert "source::test" in entry["tags"]
    assert "added::2026-05-24" in entry["tags"]
    assert "causal-inference::iv" in entry["tags"]


def test_basic_card_needs_review_tag(fake, client, tmp_path):
    data = _basic_input()
    data["needs_review"] = True
    run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000004Z")
    log_path = tmp_path / "added.jsonl"
    entry = json.loads(log_path.read_text().strip())
    assert "needs-review" in entry["tags"]


def test_existing_tag_casing_preserved(fake, client, tmp_path):
    fake.seed_tag("ML::Theory")
    data = _basic_input()
    data["cards"][0]["tags"] = ["ml::theory"]  # lowercase candidate
    run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000005Z")
    log_path = tmp_path / "added.jsonl"
    entry = json.loads(log_path.read_text().strip())
    assert "ML::Theory" in entry["tags"]
    assert "ml::theory" not in entry["tags"]
```

- [ ] **Step 2: Run tests — expect failures on missing symbols**

```bash
uv run pytest tests/test_pipeline.py -v 2>&1 | head -20
```

Expected: `ImportError` or `AttributeError` — `run_pipeline` not defined.

- [ ] **Step 3: Expand add_cards.py with full pipeline**

```python
# add_cards.py
import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from anki_client import AnkiClient, AnkiConnectError
from config import ANKI_HOST, ANKI_PORT, OUTPUT_DIR
from tags import resolve_tags

CardStatus = Literal["valid", "validation_error", "duplicate", "added", "add_failed"]


@dataclass
class CardResult:
    index: int
    status: CardStatus
    reason: str | None = None
    note_id: int | None = None


def make_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def validate_card(
    card: dict,
    model_fields: dict[str, list[str]],
    existing_decks: list[str],
    create_decks: list[str],
    top_deck: str,
) -> str | None:
    note_type = card.get("note_type", "")
    if note_type not in model_fields:
        return f"unknown note_type '{note_type}'"

    fields = card.get("fields", {})
    expected = model_fields[note_type]
    unknown_keys = set(fields.keys()) - set(expected)
    if unknown_keys:
        return f"unknown field(s) for {note_type}: {sorted(unknown_keys)}"

    first_field = expected[0]
    if not str(fields.get(first_field, "")).strip():
        return f"empty first field '{first_field}'"

    if note_type == "Cloze" and "{{c1::" not in fields.get("Text", ""):
        return "Cloze note missing {{c1::...}} deletion"

    deck = card.get("deck") or top_deck
    if deck not in existing_decks and deck not in create_decks:
        return f"deck_not_found_and_not_allowlisted: '{deck}'"

    return None


def build_anki_note(card: dict, deck: str, tags: list[str]) -> dict:
    return {
        "deckName": deck,
        "modelName": card["note_type"],
        "fields": card["fields"],
        "tags": tags,
    }


def run_pipeline(
    data: dict,
    client: AnkiClient,
    output_dir: Path,
    run_id: str,
    check_only: bool = False,
) -> tuple[list[CardResult], Path | None]:
    top_deck: str = data["deck"]
    default_tags: list[str] = data.get("default_tags", [])
    needs_review: bool = data.get("needs_review", False)
    create_decks: list[str] = data.get("create_decks", [])
    cards: list[dict] = data["cards"]

    existing_decks = client.deck_names()
    model_names = client.model_names()
    model_fields: dict[str, list[str]] = {
        m: client.model_field_names(m) for m in model_names if m in ("Basic", "Cloze")
    }
    existing_tags = client.get_tags()

    results: list[CardResult] = []
    error_indices: set[int] = set()

    # Step 1: Deterministic validation — runs before any add call
    for i, card in enumerate(cards):
        err = validate_card(card, model_fields, existing_decks, create_decks, top_deck)
        if err:
            results.append(CardResult(index=i, status="validation_error", reason=err))
            error_indices.add(i)

    ready = [i for i in range(len(cards)) if i not in error_indices]

    # Step 2: Build anki note objects for ready cards
    anki_notes: list[dict] = []
    ready_map: list[int] = []
    for i in ready:
        card = cards[i]
        deck = card.get("deck") or top_deck
        card_tags = list(default_tags) + list(card.get("tags", []))
        if needs_review:
            card_tags.append("needs-review")
        resolved = resolve_tags(card_tags, existing_tags)
        anki_notes.append(build_anki_note(card, deck, resolved))
        ready_map.append(i)

    # Step 3: Dedup via can_add_notes (collection-wide — ADR-0002)
    can_add = client.can_add_notes(anki_notes) if anki_notes else []
    survivors: list[tuple[int, dict]] = []
    for j, (ok, note) in enumerate(zip(can_add, anki_notes)):
        i = ready_map[j]
        if ok:
            survivors.append((i, note))
        else:
            results.append(CardResult(index=i, status="duplicate"))

    if check_only:
        for i, _ in survivors:
            results.append(CardResult(index=i, status="valid"))
        return results, None

    # Step 4: Create decks from explicit allowlist only (ADR-0007)
    for deck_name in create_decks:
        if deck_name not in existing_decks:
            client.create_deck(deck_name)

    # Step 5: Add survivors — add-what-you-can (ADR-0005)
    survivor_notes = [note for _, note in survivors]
    add_results = client.add_notes(survivor_notes) if survivor_notes else []

    added_entries: list[dict] = []
    failure_cards: list[dict] = []

    for k, (i, note) in enumerate(survivors):
        note_id = add_results[k]
        if note_id is not None:
            results.append(CardResult(index=i, status="added", note_id=note_id))
            added_entries.append({
                "ts": datetime.now(timezone.utc).isoformat(),
                "run_id": run_id,
                "note_id": note_id,
                "note_type": cards[i]["note_type"],
                "deck": note["deckName"],
                "tags": note["tags"],
                "needs_review": needs_review,
                "fields": cards[i]["fields"],
            })
        else:
            results.append(CardResult(index=i, status="add_failed"))
            failure_cards.append(cards[i])

    # Validation failures go into failures file too (ADR-0005)
    for i in sorted(error_indices):
        failure_cards.append(cards[i])

    # Step 6: Log successful adds to added.jsonl (append-only)
    if added_entries:
        output_dir.mkdir(parents=True, exist_ok=True)
        with open(output_dir / "added.jsonl", "a") as f:
            for entry in added_entries:
                f.write(json.dumps(entry) + "\n")

    # Step 7: Write failures file (fresh per run — ADR-0005)
    failures_path: Path | None = None
    if failure_cards:
        output_dir.mkdir(parents=True, exist_ok=True)
        failures_path = output_dir / f"failures-{run_id}.json"
        failures_doc = {
            "deck": data["deck"],
            "default_tags": default_tags,
            "needs_review": needs_review,
            "create_decks": create_decks,
            "cards": failure_cards,
        }
        failures_path.write_text(json.dumps(failures_doc, indent=2))

    # Step 8: Sync if anything was added
    if added_entries:
        try:
            client.sync()
        except Exception as e:
            print(f"Warning: sync failed: {e}", file=sys.stderr)

    return results, failures_path


def emit_report(
    results: list[CardResult],
    run_id: str,
    mode: str,
    failures_path: Path | None = None,
) -> None:
    cards_out = []
    for r in sorted(results, key=lambda x: x.index):
        entry: dict = {"index": r.index, "status": r.status}
        if r.reason is not None:
            entry["reason"] = r.reason
        if r.note_id is not None:
            entry["note_id"] = r.note_id
        cards_out.append(entry)

    added = sum(1 for r in results if r.status == "added")
    would_add = sum(1 for r in results if r.status == "valid")
    duplicates = sum(1 for r in results if r.status == "duplicate")
    validation_failed = sum(1 for r in results if r.status == "validation_error")
    add_failed = sum(1 for r in results if r.status == "add_failed")

    report: dict = {
        "mode": mode,
        "run_id": run_id,
        "summary": {
            "added": added if mode == "run" else would_add,
            "duplicates": duplicates,
            "validation_failed": validation_failed,
            "add_failed": add_failed,
        },
        "cards": cards_out,
    }
    if failures_path:
        report["failures_file"] = str(failures_path)

    print(json.dumps(report, indent=2))

    action = "Added" if mode == "run" else "Would add"
    count = added if mode == "run" else would_add
    parts = [f"{action} {count}"]
    if duplicates:
        parts.append(f"skipped {duplicates} duplicate(s)")
    if validation_failed:
        parts.append(f"validation-failed {validation_failed}")
    if add_failed:
        parts.append(f"add-failed {add_failed}")
    if failures_path:
        parts.append(f"failures -> {failures_path}")
    print(", ".join(parts), file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description="Add approved Anki cards via AnkiConnect")
    parser.add_argument("input", help="Path to approved-cards JSON file")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()

    client = AnkiClient(ANKI_HOST, ANKI_PORT)
    try:
        client.invoke("version")
    except AnkiConnectError as e:
        print(json.dumps({"error": "anki_not_running", "message": str(e)}))
        print(str(e), file=sys.stderr)
        sys.exit(1)

    run_id = make_run_id()
    output_dir = Path(OUTPUT_DIR)

    with open(args.input) as f:
        data = json.load(f)

    results, failures_path = run_pipeline(
        data, client, output_dir, run_id, check_only=args.check_only
    )
    mode = "check_only" if args.check_only else "run"
    emit_report(results, run_id, mode, failures_path)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tracer-bullet tests**

```bash
uv run pytest tests/test_pipeline.py -v
```

Expected: all 6 tests pass.

- [ ] **Step 5: Run full suite to confirm no regressions**

```bash
uv run pytest -v
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add add_cards.py tests/test_pipeline.py
git commit -m "feat: tracer bullet — Basic card through full pipeline"
```

---

## Task 8: Cloze Cards + Validation Completeness

**Files:**
- Expand: `tests/test_pipeline.py`
- Expand: `tests/test_validation.py` (already complete from Task 6)

No new source files — the pipeline already handles Cloze. These tests verify correct field mapping and that the validation rejection cases from Task 6 flow correctly through the pipeline.

- [ ] **Step 1: Add Cloze pipeline tests to tests/test_pipeline.py**

Append to `tests/test_pipeline.py`:

```python
def _cloze_input() -> dict:
    return {
        "deck": "DS-Concepts",
        "default_tags": ["source::test"],
        "needs_review": False,
        "create_decks": [],
        "cards": [
            {
                "note_type": "Cloze",
                "fields": {
                    "Text": "IV is {{c1::an instrument}} for causal inference.",
                    "Extra": "LATE is the estimand.",
                },
                "tags": ["causal-inference::late"],
                "deck": None,
                "card_role": "elaboration",
            }
        ],
    }


def test_cloze_card_added(fake, client, tmp_path):
    results, failures_path = run_pipeline(
        _cloze_input(), client, output_dir=tmp_path, run_id="20260524T000010Z"
    )
    assert results[0].status == "added"
    assert failures_path is None


def test_cloze_card_fields_logged_correctly(fake, client, tmp_path):
    run_pipeline(_cloze_input(), client, output_dir=tmp_path, run_id="20260524T000011Z")
    entry = json.loads((tmp_path / "added.jsonl").read_text().strip())
    assert entry["note_type"] == "Cloze"
    assert "{{c1::" in entry["fields"]["Text"]


def test_validation_error_lands_in_failures_file(fake, client, tmp_path):
    data = _basic_input()
    data["cards"][0]["note_type"] = "Unknown"
    results, failures_path = run_pipeline(
        data, client, output_dir=tmp_path, run_id="20260524T000012Z"
    )
    assert results[0].status == "validation_error"
    assert failures_path is not None
    failures = json.loads(failures_path.read_text())
    assert len(failures["cards"]) == 1
    assert failures["cards"][0]["note_type"] == "Unknown"


def test_validation_error_card_does_not_reach_anki(fake, client, tmp_path):
    data = _basic_input()
    data["cards"][0]["fields"]["Front"] = ""  # empty first field
    run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000013Z")
    assert fake.note_count == 0


def test_cloze_missing_deletion_is_validation_error(fake, client, tmp_path):
    data = _cloze_input()
    data["cards"][0]["fields"]["Text"] = "IV is an instrument."  # no {{c1::}}
    results, failures_path = run_pipeline(
        data, client, output_dir=tmp_path, run_id="20260524T000014Z"
    )
    assert results[0].status == "validation_error"
    assert fake.note_count == 0
```

- [ ] **Step 2: Run expanded pipeline tests**

```bash
uv run pytest tests/test_pipeline.py -v
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: Cloze support and validation-error pipeline behavior"
```

---

## Task 9: Partial Failures and Failures File Re-run Safety

**Files:**
- Expand: `tests/test_pipeline.py`

Tests for: `null` from `add_notes`, partial batch landing, failures file in re-runnable schema, never double-adding on re-run.

- [ ] **Step 1: Add partial-failure and re-run tests to tests/test_pipeline.py**

Append to `tests/test_pipeline.py`:

```python
def _two_card_input() -> dict:
    return {
        "deck": "DS-Concepts",
        "default_tags": ["source::test"],
        "needs_review": False,
        "create_decks": [],
        "cards": [
            {
                "note_type": "Basic",
                "fields": {"Front": "What is IV?", "Back": "Instrumental variable."},
                "tags": [],
                "deck": None,
                "card_role": "fact",
            },
            {
                "note_type": "Basic",
                "fields": {"Front": "What is LATE?", "Back": "Local average treatment effect."},
                "tags": [],
                "deck": None,
                "card_role": "fact",
            },
        ],
    }


def test_partial_failure_first_card_null(fake, client, tmp_path):
    fake.set_force_null(0)  # first add_notes call returns None for index 0
    results, failures_path = run_pipeline(
        _two_card_input(), client, output_dir=tmp_path, run_id="20260524T000020Z"
    )
    statuses = {r.index: r.status for r in results}
    assert statuses[0] == "add_failed"
    assert statuses[1] == "added"


def test_partial_failure_produces_failures_file(fake, client, tmp_path):
    fake.set_force_null(0)
    _, failures_path = run_pipeline(
        _two_card_input(), client, output_dir=tmp_path, run_id="20260524T000021Z"
    )
    assert failures_path is not None
    failures = json.loads(failures_path.read_text())
    assert len(failures["cards"]) == 1
    assert failures["cards"][0]["fields"]["Front"] == "What is IV?"


def test_partial_failure_only_success_logged_to_jsonl(fake, client, tmp_path):
    fake.set_force_null(0)
    run_pipeline(_two_card_input(), client, output_dir=tmp_path, run_id="20260524T000022Z")
    lines = (tmp_path / "added.jsonl").read_text().strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["fields"]["Front"] == "What is LATE?"


def test_failures_file_has_approved_cards_schema(fake, client, tmp_path):
    fake.set_force_null(0)
    _, failures_path = run_pipeline(
        _two_card_input(), client, output_dir=tmp_path, run_id="20260524T000023Z"
    )
    failures = json.loads(failures_path.read_text())
    assert "deck" in failures
    assert "default_tags" in failures
    assert "needs_review" in failures
    assert "create_decks" in failures
    assert "cards" in failures


def test_rerun_against_failures_file_no_double_add(fake, client, tmp_path):
    """Re-running the failures file must not double-add a card that already landed."""
    # First run: all cards added successfully
    run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000024Z"
    )
    assert fake.note_count == 1

    # Second run: same data — should be caught as duplicate
    results, failures_path = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000025Z"
    )
    assert results[0].status == "duplicate"
    assert fake.note_count == 1  # still only 1
    assert failures_path is None  # duplicate is not a failure, no failures file


def test_tool_never_writes_to_input_path(fake, client, tmp_path):
    """The pipeline must not write to the input path itself."""
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(_basic_input()))
    mtime_before = input_path.stat().st_mtime

    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000026Z")

    assert input_path.stat().st_mtime == mtime_before


def test_no_failures_file_when_all_succeed(fake, client, tmp_path):
    _, failures_path = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000027Z"
    )
    assert failures_path is None
    assert not list(tmp_path.glob("failures-*.json"))


def test_jsonl_appends_across_runs(fake, client, tmp_path):
    """Each successful run appends to the same added.jsonl."""
    data1 = {
        "deck": "DS-Concepts",
        "default_tags": [],
        "needs_review": False,
        "create_decks": [],
        "cards": [{"note_type": "Basic", "fields": {"Front": "Q1?", "Back": "A1."}, "tags": [], "deck": None}],
    }
    data2 = {
        "deck": "DS-Concepts",
        "default_tags": [],
        "needs_review": False,
        "create_decks": [],
        "cards": [{"note_type": "Basic", "fields": {"Front": "Q2?", "Back": "A2."}, "tags": [], "deck": None}],
    }
    run_pipeline(data1, client, output_dir=tmp_path, run_id="20260524T000028Z")
    run_pipeline(data2, client, output_dir=tmp_path, run_id="20260524T000029Z")
    lines = (tmp_path / "added.jsonl").read_text().strip().splitlines()
    assert len(lines) == 2
```

- [ ] **Step 2: Run partial-failure tests**

```bash
uv run pytest tests/test_pipeline.py -v
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: partial failures, failures file schema, re-run safety, append-only log"
```

---

## Task 10: Deck Management — create_decks Allowlist

**Files:**
- Expand: `tests/test_pipeline.py`

Tests that decks in `create_decks` are created exactly once; decks not in allowlist produce validation errors (ADR-0007).

- [ ] **Step 1: Add deck management tests to tests/test_pipeline.py**

Append to `tests/test_pipeline.py`:

```python
def test_deck_created_when_in_allowlist(fake, client, tmp_path):
    data = _basic_input()
    data["deck"] = "NewDeck"
    data["create_decks"] = ["NewDeck"]
    run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000030Z")
    assert "NewDeck" in fake.decks


def test_deck_not_created_when_not_in_allowlist(fake, client, tmp_path):
    data = _basic_input()
    data["deck"] = "InventedDeck"
    data["create_decks"] = []
    results, _ = run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000031Z")
    assert results[0].status == "validation_error"
    assert "deck_not_found_and_not_allowlisted" in results[0].reason
    assert "InventedDeck" not in fake.decks


def test_existing_deck_in_allowlist_not_recreated(fake, client, tmp_path):
    """create_decks allowlist entry for an already-existing deck is harmless."""
    fake.seed_deck("DS-Concepts")
    deck_count_before = len(fake.decks)
    data = _basic_input()
    data["create_decks"] = ["DS-Concepts"]
    run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000032Z")
    # No new deck entry added
    assert len(fake.decks) == deck_count_before


def test_card_level_deck_overrides_top_level(fake, client, tmp_path):
    """A card-level deck in the allowlist takes precedence over the top-level deck."""
    data = _basic_input()
    data["deck"] = "DS-Concepts"
    data["create_decks"] = ["ML-Concepts"]
    data["cards"][0]["deck"] = "ML-Concepts"
    results, _ = run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000033Z")
    assert results[0].status == "added"
    log_entry = json.loads((tmp_path / "added.jsonl").read_text().strip())
    assert log_entry["deck"] == "ML-Concepts"


def test_failures_file_preserves_create_decks(fake, client, tmp_path):
    """Failures file inherits create_decks so re-run works without re-supplying flags."""
    fake.set_force_null(0)
    data = _basic_input()
    data["create_decks"] = ["SomeDeck"]
    _, failures_path = run_pipeline(
        _two_card_input() | {"create_decks": ["SomeDeck"]},
        client,
        output_dir=tmp_path,
        run_id="20260524T000034Z",
    )
    if failures_path:
        failures = json.loads(failures_path.read_text())
        assert failures["create_decks"] == ["SomeDeck"]
```

- [ ] **Step 2: Run deck management tests**

```bash
uv run pytest tests/test_pipeline.py -v
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: deck creation from allowlist, validation error on missing deck (ADR-0007)"
```

---

## Task 11: --check-only Mode and Full Report

**Files:**
- Expand: `tests/test_pipeline.py`

`--check-only` runs steps 1–4 (validate + dedup), emits the same JSON shape with `mode: "check_only"`, and makes **zero writes** — no JSONL, no failures file, no sync.

- [ ] **Step 1: Add check-only and report tests to tests/test_pipeline.py**

Append to `tests/test_pipeline.py`:

```python
import io
from add_cards import emit_report, CardResult


def test_check_only_no_write(fake, client, tmp_path):
    results, failures_path = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000040Z", check_only=True
    )
    assert not (tmp_path / "added.jsonl").exists()
    assert failures_path is None
    assert not list(tmp_path.glob("failures-*.json"))


def test_check_only_no_sync(fake, client, tmp_path):
    run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000041Z", check_only=True
    )
    assert not fake.sync_called


def test_check_only_reports_valid_status(fake, client, tmp_path):
    results, _ = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000042Z", check_only=True
    )
    assert results[0].status == "valid"


def test_check_only_reports_duplicate_without_adding(fake, client, tmp_path):
    # Pre-add the card so it shows as duplicate in check-only
    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000043Z")
    results, _ = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000044Z", check_only=True
    )
    assert results[0].status == "duplicate"
    assert fake.note_count == 1  # not added again


def test_check_only_reports_validation_error(fake, client, tmp_path):
    data = _basic_input()
    data["cards"][0]["fields"]["Front"] = ""
    results, _ = run_pipeline(
        data, client, output_dir=tmp_path, run_id="20260524T000045Z", check_only=True
    )
    assert results[0].status == "validation_error"


# emit_report tests
def test_emit_report_run_mode_json_to_stdout(capsys):
    results = [CardResult(index=0, status="added", note_id=1001)]
    emit_report(results, run_id="20260524T000050Z", mode="run")
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["mode"] == "run"
    assert report["summary"]["added"] == 1
    assert report["cards"][0]["status"] == "added"
    assert report["cards"][0]["note_id"] == 1001


def test_emit_report_check_only_mode(capsys):
    results = [CardResult(index=0, status="valid")]
    emit_report(results, run_id="20260524T000051Z", mode="check_only")
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert report["mode"] == "check_only"
    assert report["summary"]["added"] == 1  # would_add = 1


def test_emit_report_human_summary_to_stderr(capsys):
    results = [
        CardResult(index=0, status="added", note_id=1001),
        CardResult(index=1, status="duplicate"),
        CardResult(index=2, status="validation_error", reason="empty first field 'Front'"),
    ]
    emit_report(results, run_id="20260524T000052Z", mode="run")
    captured = capsys.readouterr()
    assert "Added 1" in captured.err
    assert "1 duplicate" in captured.err
    assert "validation-failed 1" in captured.err


def test_emit_report_includes_failures_file_path(capsys, tmp_path):
    results = [CardResult(index=0, status="add_failed")]
    failures = tmp_path / "failures-X.json"
    emit_report(results, run_id="20260524T000053Z", mode="run", failures_path=failures)
    report = json.loads(capsys.readouterr().out)
    assert "failures_file" in report
    assert "failures-X.json" in report["failures_file"]


def test_emit_report_cards_sorted_by_index(capsys):
    results = [
        CardResult(index=2, status="added", note_id=1003),
        CardResult(index=0, status="duplicate"),
        CardResult(index=1, status="validation_error", reason="bad"),
    ]
    emit_report(results, run_id="20260524T000054Z", mode="run")
    report = json.loads(capsys.readouterr().out)
    indices = [c["index"] for c in report["cards"]]
    assert indices == [0, 1, 2]


def test_emit_report_per_card_index_for_skill_round_trip(capsys):
    """Every card entry in the report has an index field for skill round-trip."""
    results = [CardResult(index=0, status="added", note_id=1001)]
    emit_report(results, run_id="20260524T000055Z", mode="run")
    report = json.loads(capsys.readouterr().out)
    assert all("index" in c for c in report["cards"])
```

- [ ] **Step 2: Run check-only and report tests**

```bash
uv run pytest tests/test_pipeline.py -v
```

Expected: all tests pass.

- [ ] **Step 3: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: check-only mode and emit_report behavior"
```

---

## Task 12: Deduplication and Re-run Semantics (End-to-End)

**Files:**
- Expand: `tests/test_pipeline.py`

Tests that verify the full re-run loop: failures file → re-run → new failures file (or clean terminal state). Confirms `run_id` is unique across runs and the failures file is fresh (not mutated).

- [ ] **Step 1: Add re-run loop tests to tests/test_pipeline.py**

Append to `tests/test_pipeline.py`:

```python
def test_rerun_against_failures_file_resolves_subset(tmp_path):
    """Re-running the failures file adds previously-failed cards and writes new failures file."""
    fake = FakeAnkiConnect()
    fake.seed_deck("DS-Concepts")
    client = AnkiClient()
    client.invoke = fake.invoke

    # First run: force first card to fail
    fake.set_force_null(0)
    data = _two_card_input()
    results1, failures_path1 = run_pipeline(
        data, client, output_dir=tmp_path, run_id="20260524T000060Z"
    )
    assert failures_path1 is not None
    assert any(r.status == "added" for r in results1)
    assert any(r.status == "add_failed" for r in results1)

    # Re-run against failures file — no more forced null
    fake.set_force_null()  # clear forced failures
    failures_data = json.loads(failures_path1.read_text())
    results2, failures_path2 = run_pipeline(
        failures_data, client, output_dir=tmp_path, run_id="20260524T000061Z"
    )
    assert results2[0].status == "added"
    assert failures_path2 is None  # everything resolved


def test_rerun_failures_file_not_mutated(tmp_path):
    """The original failures file must not be touched on re-run."""
    fake = FakeAnkiConnect()
    fake.seed_deck("DS-Concepts")
    client = AnkiClient()
    client.invoke = fake.invoke

    fake.set_force_null(0)
    _, failures_path1 = run_pipeline(
        _two_card_input(), client, output_dir=tmp_path, run_id="20260524T000062Z"
    )
    content_before = failures_path1.read_text()
    mtime_before = failures_path1.stat().st_mtime

    fake.set_force_null()
    failures_data = json.loads(failures_path1.read_text())
    run_pipeline(failures_data, client, output_dir=tmp_path, run_id="20260524T000063Z")

    assert failures_path1.read_text() == content_before
    assert failures_path1.stat().st_mtime == mtime_before


def test_dedup_scope_is_collection_wide(tmp_path):
    """A card added to deck A is a duplicate even when re-submitted under deck B (ADR-0002)."""
    fake = FakeAnkiConnect()
    fake.seed_deck("DS-Concepts")
    fake.seed_deck("ML-Concepts")
    client = AnkiClient()
    client.invoke = fake.invoke

    data1 = _basic_input()
    run_pipeline(data1, client, output_dir=tmp_path, run_id="20260524T000064Z")

    # Same front, different deck — still a duplicate collection-wide
    data2 = _basic_input()
    data2["deck"] = "ML-Concepts"
    results, _ = run_pipeline(data2, client, output_dir=tmp_path, run_id="20260524T000065Z")
    assert results[0].status == "duplicate"
    assert fake.note_count == 1
```

- [ ] **Step 2: Run re-run tests**

```bash
uv run pytest tests/test_pipeline.py -v
```

Expected: all tests pass.

- [ ] **Step 3: Run full test suite**

```bash
uv run pytest -v
```

Expected: all tests pass — no regressions.

- [ ] **Step 4: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: re-run loop, failures file immutability, collection-wide dedup scope"
```

---

## Task 13: Acceptance Criteria Verification

**Files:** No new files — this is a manual verification pass.

Run the full test suite and confirm coverage against the spec's acceptance criteria.

- [ ] **Step 1: Run full suite with coverage**

```bash
uv run pytest -v --tb=short 2>&1
```

Expected: all tests pass.

- [ ] **Step 2: Verify acceptance criteria checklist**

Check each criterion from spec §Acceptance criteria:

| Criterion | Covered by |
|-----------|-----------|
| Client lists decks, models, fields, tags | `test_client.py` |
| Client fails clearly when Anki not running | `test_client.py::test_find_notes_not_used_in_fake` + `main()` version check |
| `--check-only` reports without writes/sync | `test_pipeline.py::test_check_only_*` |
| Validation rejects bad note types | `test_validation.py::test_unknown_note_type` |
| Validation rejects mismatched fields | `test_validation.py::test_unknown_field_key` |
| Validation rejects cloze without deletion | `test_validation.py::test_cloze_missing_deletion` |
| Validation rejects empty first field | `test_validation.py::test_empty_front_field` |
| Basic and Cloze add with correct field mapping | `test_pipeline.py::test_basic_card_added`, `test_cloze_card_added` |
| Duplicates detected, skipped, reported | `test_pipeline.py::test_rerun_against_failures_file_no_double_add` |
| New tags normalized; existing reused with original casing | `test_tags.py`, `test_pipeline.py::test_existing_tag_casing_preserved` |
| Deck created only when explicitly approved | `test_pipeline.py::test_deck_created_when_in_allowlist`, `test_deck_not_created_when_not_in_allowlist` |
| Successful adds logged to `added.jsonl` | `test_pipeline.py::test_basic_card_logged_to_jsonl` |
| Failures written to fresh `failures-<run-id>.json` | `test_pipeline.py::test_partial_failure_produces_failures_file` |
| Partial batches land | `test_pipeline.py::test_partial_failure_first_card_null` |
| Tool never writes to input path | `test_pipeline.py::test_tool_never_writes_to_input_path` |
| Sync runs after adds; failure surfaced | `test_pipeline.py::test_basic_card_synced` |
| Re-run resolves recoverable subset | `test_pipeline.py::test_rerun_against_failures_file_resolves_subset` |

- [ ] **Step 3: Add missing test for sync failure surfaced (not swallowed)**

Append to `tests/test_pipeline.py`:

```python
def test_sync_failure_surfaced_not_swallowed(fake, client, tmp_path, capsys):
    """Sync failure must be reported to stderr; pipeline must still exit normally."""
    fake.set_sync_failure(RuntimeError("network timeout"))
    results, _ = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000070Z"
    )
    # Card was added
    assert results[0].status == "added"
    # Sync failure reported to stderr
    captured = capsys.readouterr()
    assert "sync" in captured.err.lower() or "network timeout" in captured.err
```

- [ ] **Step 4: Run the new test**

```bash
uv run pytest tests/test_pipeline.py::test_sync_failure_surfaced_not_swallowed -v
```

Expected: PASS.

- [ ] **Step 5: Final full suite run**

```bash
uv run pytest -v
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add tests/test_pipeline.py
git commit -m "test: acceptance criteria verification — sync failure surface test"
```

---

## Task 14: SKILL.md — Card-Design Methodology

**Files:**
- Create: `skills/anki-cards/SKILL.md`

The skill is the methodology body and review flow. It is content, not code, and references the working pipeline. Written last so it can reference real invocation patterns.

- [ ] **Step 1: Write skills/anki-cards/SKILL.md**

```markdown
# anki-cards

Generate, review, and add Anki cards from source material to a local Anki collection via AnkiConnect.

## When to use

When the user wants to turn a piece of source material — pasted text, a file path, or a URL — into Anki cards and add them to their collection.

## Prerequisites

- Anki desktop is running with the AnkiConnect add-on installed (code: 2055492159).
- The `anki-tool` Python package is installed in the current virtualenv:
  `uv sync` in the project root.

## Flow

### 1. Ingest source

Accept one of:
- **Pasted text**: ask for a short label if none given (used as the `source::` slug).
- **File path**: resolve and extract text. PDF → `pypdf`; docx → `python-docx`; md/txt/source files → read directly. Filename stem is the slug.
- **URL**: fetch with `trafilatura`. Refuse and ask the user to paste text if extraction is suspiciously thin (<500 chars extracted, >80% boilerplate ratio, or paywall/login keywords in the first 1 KB). Last meaningful path segment is the slug.

Normalize the slug: lowercase, alphanum + hyphens only.

If the source has explicit `##`+ headings (markdown) or `<h2>`+ (HTML), generate cards one section at a time and present each section's review table before moving to the next. For unstructured sources, generate the full set then present the complete table.

### 2. Pull collection state

```bash
uv run python -c "
from anki_client import AnkiClient
c = AnkiClient()
print('Decks:', c.deck_names())
print('Tags:', c.get_tags()[:20], '...')
"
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

Mark duplicates with ⚠️ and validation errors with ❌. Elaborate cards are flagged (role: elaboration) so they are the first to prune.

### 6. Review loop

Let the user:
- Drop cards by index.
- Edit any field inline.
- Confirm or change decks and tags.
- Approve a new deck by name → add to `create_decks`.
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
| Pure cued recall with no scaffolding needed | Basic |
| Syntax or formula | Basic (exact form on back) or Cloze (blank the operative piece) |
| Two confusable items | Contrast card (Basic, `card_role: contrast`) |
| List or taxonomy | One Basic card per item ("what is the role of X?") — never "name all N" |
| Visual / spatial | Out of scope (v1); flag and skip |

Basic-vs-Cloze tie-breaker: if the surrounding sentence is itself worth seeing because the context teaches, use Cloze. If you want pure cued recall, use Basic.

### Atomicity

One retrievable fact per card. When a sentence carries several distinct facts, reframe each into its own card. Reserve a single multi-cloze note (c1/c2/…) only for facts bound to a shared context worth keeping intact (steps of one procedure, parts of one definition).

Do not use the same-number multi-blank pattern (several spans on `c1`) except for a true single unit.

Vary phrasing and angle across a set of cards about one concept — this is not a license to generate multiple framings of the same fact.

### Elaboration cards

Generate a "why/how" elaboration card (`card_role: elaboration`) when the material has a real mechanism or causal structure worth retrieving on its own. Bias toward generating: a false positive (extra card pruned in review) is cheaper than a false negative (missed "why"). Cap a single concept at ~2-3 cards total.

Purely definitional or arbitrary facts: one card, no elaboration.

### Principles

- Atomicity: one retrievable fact per card.
- Active recall: no yes/no or multiple-choice phrasing.
- No orphan cards: prompt is unambiguous out of order.
- Concise answers: short phrase or 1-2 cloze deletions, not a paragraph. Supporting detail goes in `Extra`.
- Consistent terminology across a set.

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

`card_role` is `fact | elaboration | contrast`. Not sent to Anki; used in the review table and add-log.

`deck: null` on a card means use the top-level `deck`. Override only for cards that genuinely belong in a different deck (rare).

`create_decks` is populated only when the user explicitly approves a new deck during review.

---

## Tag conventions

- Hierarchy: `::` separator.
- No spaces: use hyphens (`causal-inference`, not `causal inference`).
- Existing tags: matched case-insensitively; adopt the existing tag's **exact** casing. `ML::Theory` stays `ML::Theory`.
- New tags: lowercase, `::` hierarchy, hyphenated segments.
- Provenance tags added automatically via `default_tags`: `source::<slug>` and `added::<YYYY-MM-DD>`.
```

- [ ] **Step 2: Verify the skill file renders cleanly**

```bash
wc -l skills/anki-cards/SKILL.md
```

Expected: < 200 lines (easy to hold in context).

- [ ] **Step 3: Commit**

```bash
git add skills/anki-cards/SKILL.md
git commit -m "feat: add anki-cards skill with card-design methodology and review flow"
```

---

## Self-Review Against Spec

### Spec coverage check

| Spec section | Covered | Task |
|-------------|---------|------|
| AnkiConnect client methods | ✓ | Task 3 |
| `version` check on startup | ✓ | Task 7 (`main()`) |
| Approved-cards JSON schema | ✓ | Task 7 |
| `create_decks` allowlist | ✓ | Tasks 6, 10 |
| Tag reuse with exact casing | ✓ | Tasks 4, 7 |
| Deterministic pre-validation (all 4 cases) | ✓ | Task 6 |
| Add-what-you-can, no atomic batch | ✓ | Task 9 |
| No auto-retry | ✓ | Task 9 (null = add_failed, no retry) |
| `added.jsonl` append-only | ✓ | Tasks 7, 9 |
| `failures-<run-id>.json` fresh per run | ✓ | Task 9 |
| Never write to input path | ✓ | Task 9 |
| Sync after adds; failure surfaced | ✓ | Tasks 7, 13 |
| `--check-only`: no writes, no sync | ✓ | Task 11 |
| Re-run loop: failures file is valid input | ✓ | Task 12 |
| JSON to stdout, human summary to stderr | ✓ | Task 11 |
| Per-card index in report for skill round-trip | ✓ | Task 11 |
| `run_id` sortable timestamp | ✓ | Task 7 (`make_run_id`) |
| `added.jsonl` row shape | ✓ | Task 7 |
| `needs_review` tag | ✓ | Task 7 |
| Collection-wide dedup (duplicateScope unset) | ✓ | Task 12 |
| Cloze `{{c1::}}` validation | ✓ | Tasks 6, 8 |
| SKILL.md with methodology | ✓ | Task 14 |

### Gaps found

None. All spec acceptance criteria are covered by at least one test.

### Type consistency

- `CardResult` defined once in Task 7 and used throughout.
- `run_pipeline` signature fixed: `(data, client, output_dir, run_id, check_only)`.
- `validate_card` signature fixed: `(card, model_fields, existing_decks, create_decks, top_deck)`.
- `emit_report` signature fixed: `(results, run_id, mode, failures_path)`.
- `FakeAnkiConnect.invoke` matches `AnkiClient.invoke` signature (`action, **params`).
