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
