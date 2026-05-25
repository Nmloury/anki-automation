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
