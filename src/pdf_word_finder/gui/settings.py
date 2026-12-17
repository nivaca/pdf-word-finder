"""Los ajustes que la ventana recuerda de una vez a otra.

Son las opciones de búsqueda y de informe, la última carpeta usada y el
tamaño de la ventana. Se guardan en JSON, en la carpeta de configuración
del usuario:

    Linux    $XDG_CONFIG_HOME/pdf-word-finder/settings.json
             (~/.config/pdf-word-finder/settings.json)
    Windows  %APPDATA%\\pdf-word-finder\\settings.json
    macOS    ~/Library/Application Support/pdf-word-finder/settings.json

Un archivo dañado o con valores raros no impide abrir la ventana: lo que no
sirve se reemplaza por el valor por omisión.
"""

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP = "pdf-word-finder"

# Los formatos de informe de la ventana
FORMATS = ("list", "detailed", "context")


@dataclass
class Settings:
    # --- búsqueda ---
    ignore_accents: bool = True
    case_sensitive: bool = False
    substring: bool = False
    regex: bool = False
    regex_word: bool = False
    dehyphenate: bool = True
    # --- informe ---
    report_format: str = "list"
    alphabetical: bool = False
    show_logical: bool = False
    context_width: int = 60
    # --- ventana ---
    last_dir: str = ""
    geometry: str = ""

    def cleaned(self) -> "Settings":
        """Una copia con los valores fuera de rango corregidos."""
        s = Settings(**asdict(self))
        if s.report_format not in FORMATS:
            s.report_format = "list"
        # Los mismos límites que el cuadro de la ventana
        s.context_width = min(300, max(10, int(s.context_width)))
        return s


def config_dir() -> Path:
    """La carpeta de configuración del programa, según el sistema."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData"
                                                / "Roaming")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home()
                                                        / ".config")
    return Path(base) / APP


def settings_path() -> Path:
    return config_dir() / "settings.json"


def load(path: Path | None = None) -> Settings:
    """Lee los ajustes; si faltan o están dañados, los de omisión."""
    path = path or settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(data, dict):
        return Settings()
    defaults = Settings()
    values = {}
    for f in fields(Settings):
        # Solo las claves conocidas, y del tipo debido
        value = data.get(f.name, getattr(defaults, f.name))
        expected = type(getattr(defaults, f.name))
        # bool is a subclass of int: don't take True as a width
        if type(value) is not expected:
            value = getattr(defaults, f.name)
        values[f.name] = value
    return Settings(**values).cleaned()


def save(settings: Settings, path: Path | None = None) -> bool:
    """Guarda los ajustes. Devuelve False si no pudo (sin más aviso: no
    poder recordarlos no es motivo para molestar a nadie)."""
    path = path or settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temporary file and rename it, so that a crash never
        # leaves half a file behind
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(settings), indent=2,
                                  ensure_ascii=False) + "\n",
                       encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        return False
