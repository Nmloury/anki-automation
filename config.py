import os

ANKI_HOST: str = os.environ.get("ANKI_TOOL_HOST", "localhost")
ANKI_PORT: int = int(os.environ.get("ANKI_TOOL_PORT", "8765"))
OUTPUT_DIR: str = os.environ.get("ANKI_TOOL_OUTPUT_DIR", "./anki-runs")
