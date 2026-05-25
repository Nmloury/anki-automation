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


def test_unknown_note_type():
    card = _valid_basic()
    card["note_type"] = "Reverse"
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "unknown note_type" in err


def test_unknown_field_key():
    card = _valid_basic()
    card["fields"]["SurpriseField"] = "oops"
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "unknown field" in err.lower()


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


def test_cloze_missing_deletion():
    card = _valid_cloze()
    card["fields"]["Text"] = "IV is an instrument for causal inference."
    err = validate_card(card, MODEL_FIELDS, EXISTING_DECKS, CREATE_DECKS, TOP_DECK)
    assert err is not None
    assert "{{c1::" in err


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
