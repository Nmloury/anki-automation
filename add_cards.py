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

    # Step 1: Deterministic validation — all cards checked before any add call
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

    # Step 3: Create decks from explicit allowlist only (ADR-0007)
    # Must happen before can_add_notes — AnkiConnect returns false for notes
    # destined for a deck that doesn't exist yet.
    if not check_only:
        for deck_name in create_decks:
            if deck_name not in existing_decks:
                client.create_deck(deck_name)

    # Step 4: Dedup via can_add_notes — collection-wide (ADR-0002)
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

    # Step 5: Add survivors — add-what-you-can, never atomic (ADR-0005)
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

    # Validation failures go into the failures file too
    for i in sorted(error_indices):
        failure_cards.append(cards[i])

    # Step 6: Log successful adds to added.jsonl (append-only, never overwritten)
    if added_entries:
        output_dir.mkdir(parents=True, exist_ok=True)
        with open(output_dir / "added.jsonl", "a") as f:
            for entry in added_entries:
                f.write(json.dumps(entry) + "\n")

    # Step 7: Write failures file — fresh per run, never mutated (ADR-0005)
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
