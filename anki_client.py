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
