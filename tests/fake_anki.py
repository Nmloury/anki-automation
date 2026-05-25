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
