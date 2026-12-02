import os
from pathlib import Path


def data_directory() -> Path:
    """Sempre fora do executável; demonstração recebe caminho próprio no main."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "HorizonteFinancas"

