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


# ---------------------------------------------------------------------------
# Task 8: Cloze + validation-error pipeline behavior
# ---------------------------------------------------------------------------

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
