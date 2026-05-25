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


# ---------------------------------------------------------------------------
# Task 9: Partial failures, failures file schema, re-run safety
# ---------------------------------------------------------------------------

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
    fake.set_force_null(0)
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
    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000024Z")
    assert fake.note_count == 1

    results, failures_path = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000025Z"
    )
    assert results[0].status == "duplicate"
    assert fake.note_count == 1
    assert failures_path is None


def test_tool_never_writes_to_input_path(fake, client, tmp_path):
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(_basic_input()))
    mtime_before = input_path.stat().st_mtime

    run_pipeline(_basic_input(), client, output_dir=tmp_path / "out", run_id="20260524T000026Z")

    assert input_path.stat().st_mtime == mtime_before


def test_no_failures_file_when_all_succeed(fake, client, tmp_path):
    _, failures_path = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000027Z"
    )
    assert failures_path is None
    assert not list(tmp_path.glob("failures-*.json"))


def test_jsonl_appends_across_runs(fake, client, tmp_path):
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


# ---------------------------------------------------------------------------
# Task 10: Deck management — create_decks allowlist (ADR-0007)
# ---------------------------------------------------------------------------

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
    deck_count_before = len(fake.decks)
    data = _basic_input()
    data["create_decks"] = ["DS-Concepts"]
    run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000032Z")
    assert len(fake.decks) == deck_count_before


def test_card_level_deck_overrides_top_level(fake, client, tmp_path):
    fake.seed_deck("ML-Concepts")
    data = _basic_input()
    data["deck"] = "DS-Concepts"
    data["cards"][0]["deck"] = "ML-Concepts"
    results, _ = run_pipeline(data, client, output_dir=tmp_path, run_id="20260524T000033Z")
    assert results[0].status == "added"
    log_entry = json.loads((tmp_path / "added.jsonl").read_text().strip())
    assert log_entry["deck"] == "ML-Concepts"


def test_failures_file_preserves_create_decks(fake, client, tmp_path):
    fake.set_force_null(0)
    data = _two_card_input()
    data["create_decks"] = ["SomeDeck"]
    _, failures_path = run_pipeline(
        data, client, output_dir=tmp_path, run_id="20260524T000034Z"
    )
    if failures_path:
        failures = json.loads(failures_path.read_text())
        assert failures["create_decks"] == ["SomeDeck"]


# ---------------------------------------------------------------------------
# Task 11: --check-only mode and emit_report
# ---------------------------------------------------------------------------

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
    run_pipeline(_basic_input(), client, output_dir=tmp_path, run_id="20260524T000043Z")
    results, _ = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000044Z", check_only=True
    )
    assert results[0].status == "duplicate"
    assert fake.note_count == 1


def test_check_only_reports_validation_error(fake, client, tmp_path):
    data = _basic_input()
    data["cards"][0]["fields"]["Front"] = ""
    results, _ = run_pipeline(
        data, client, output_dir=tmp_path, run_id="20260524T000045Z", check_only=True
    )
    assert results[0].status == "validation_error"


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
    results = [CardResult(index=0, status="added", note_id=1001)]
    emit_report(results, run_id="20260524T000055Z", mode="run")
    report = json.loads(capsys.readouterr().out)
    assert all("index" in c for c in report["cards"])


# ---------------------------------------------------------------------------
# Task 12: Re-run loop, failures file immutability, collection-wide dedup
# ---------------------------------------------------------------------------

def test_rerun_against_failures_file_resolves_subset(tmp_path):
    fake = FakeAnkiConnect()
    fake.seed_deck("DS-Concepts")
    c = AnkiClient()
    c.invoke = fake.invoke

    fake.set_force_null(0)
    results1, failures_path1 = run_pipeline(
        _two_card_input(), c, output_dir=tmp_path, run_id="20260524T000060Z"
    )
    assert failures_path1 is not None
    assert any(r.status == "added" for r in results1)
    assert any(r.status == "add_failed" for r in results1)

    fake.set_force_null()  # clear forced failure
    failures_data = json.loads(failures_path1.read_text())
    results2, failures_path2 = run_pipeline(
        failures_data, c, output_dir=tmp_path, run_id="20260524T000061Z"
    )
    assert results2[0].status == "added"
    assert failures_path2 is None


def test_rerun_failures_file_not_mutated(tmp_path):
    fake = FakeAnkiConnect()
    fake.seed_deck("DS-Concepts")
    c = AnkiClient()
    c.invoke = fake.invoke

    fake.set_force_null(0)
    _, failures_path1 = run_pipeline(
        _two_card_input(), c, output_dir=tmp_path, run_id="20260524T000062Z"
    )
    content_before = failures_path1.read_text()
    mtime_before = failures_path1.stat().st_mtime

    fake.set_force_null()
    failures_data = json.loads(failures_path1.read_text())
    run_pipeline(failures_data, c, output_dir=tmp_path, run_id="20260524T000063Z")

    assert failures_path1.read_text() == content_before
    assert failures_path1.stat().st_mtime == mtime_before


def test_dedup_scope_is_collection_wide(tmp_path):
    fake = FakeAnkiConnect()
    fake.seed_deck("DS-Concepts")
    fake.seed_deck("ML-Concepts")
    c = AnkiClient()
    c.invoke = fake.invoke

    run_pipeline(_basic_input(), c, output_dir=tmp_path, run_id="20260524T000064Z")

    # Same front, different deck — still a duplicate collection-wide (ADR-0002)
    data2 = _basic_input()
    data2["deck"] = "ML-Concepts"
    results, _ = run_pipeline(data2, c, output_dir=tmp_path, run_id="20260524T000065Z")
    assert results[0].status == "duplicate"
    assert fake.note_count == 1


# ---------------------------------------------------------------------------
# Task 13: Acceptance criteria verification — sync failure surface test
# ---------------------------------------------------------------------------

def test_sync_failure_surfaced_not_swallowed(fake, client, tmp_path, capsys):
    fake.set_sync_failure(RuntimeError("network timeout"))
    results, _ = run_pipeline(
        _basic_input(), client, output_dir=tmp_path, run_id="20260524T000070Z"
    )
    assert results[0].status == "added"
    captured = capsys.readouterr()
    assert "sync" in captured.err.lower() or "network timeout" in captured.err
