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


def test_find_notes_calls_correct_action():
    calls: list[str] = []
    fake = FakeAnkiConnect()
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
