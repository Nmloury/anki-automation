import pytest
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
    fake = FakeAnkiConnect()
    fake.set_sync_failure(RuntimeError("no network"))
    with pytest.raises(RuntimeError, match="no network"):
        fake.invoke("sync")
