"""Apertura del PDF: el texto de cada página y su rótulo impreso."""

import importlib
import re
from collections.abc import Callable
from types import ModuleType
from typing import NamedTuple

# Called as progress(done, total) after each page; it may raise to cancel
Progress = Callable[[int, int], None]


class PdfError(Exception):
    """El PDF no existe, no se puede abrir o está cifrado."""


class Document(NamedTuple):
    """Lo que interesa de un PDF.

    texts[i] y labels[i] corresponden ambos a la página secuencial i+1.
    has_labels dice si los rótulos vienen de un árbol /PageLabels real o
    son la numeración secuencial puesta en su lugar.
    """
    texts: list[str]
    labels: list[str]
    has_labels: bool


def load_pymupdf() -> ModuleType | None:
    """Devuelve el módulo de PyMuPDF, o None si no está instalado.

    Se prueba primero “pymupdf”, que es el nombre moderno. El antiguo “fitz”
    sigue funcionando, pero imprime un aviso de obsolescencia en la salida
    ordinaria (que ensuciaría la lista al redirigirla a un archivo) y está
    anunciada su desaparición. Se conserva solo como respaldo para versiones
    antiguas de la biblioteca.

    Se carga con importlib, y no con un `import` corriente, para que
    PyInstaller no lo vea y no lo meta en los ejecutables: añadiría unos
    40 MB, y su licencia (AGPL) es otra.
    """
    for name in ("pymupdf", "fitz"):
        try:
            return importlib.import_module(name)
        except ImportError:
            continue
    return None


def _open(path: str):
    """El lector de pypdf, ya descifrado. Lanza PdfError si no puede."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(path)
    except FileNotFoundError:
        raise PdfError(f"no se encontró el archivo “{path}”.") from None
    except Exception as exc:
        raise PdfError(f"no se pudo abrir “{path}”: {exc}") from None

    if reader.is_encrypted:
        try:
            # An empty user password is common: try it
            reader.decrypt("")
        except Exception:
            raise PdfError(f"“{path}” está cifrado y no se puede abrir.") \
                from None
    return reader


def _labels(reader) -> tuple[list[str], bool]:
    """Los rótulos de las páginas, y si vienen de un árbol real."""
    n = len(reader.pages)
    # pypdf inventa "1", "2", ... cuando el archivo no tiene árbol
    # /PageLabels, así que se consulta el catálogo para saber si los
    # rótulos son reales
    has_labels = "/PageLabels" in reader.trailer["/Root"]
    try:
        labels = [str(x) for x in reader.page_labels]
    except Exception:
        labels = []
    # A broken tree: fall back to the sequential numbers
    if len(labels) != n:
        return [str(i + 1) for i in range(n)], False
    return labels, has_labels


def _texts(path: str, reader, progress: Progress | None) -> list[str]:
    """El texto de cada página, con PyMuPDF si está y si no con pypdf."""
    n = len(reader.pages)

    def tick(i: int) -> None:
        if progress is not None:
            progress(i + 1, n)

    # PyMuPDF extrae bastante mejor, si está instalado
    mupdf = load_pymupdf()
    if mupdf is not None:
        texts = []
        with mupdf.open(path) as doc:
            for i, page in enumerate(doc):
                texts.append(page.get_text("text"))
                tick(i)
        # Si cuenta otras páginas que pypdf, mejor no mezclar
        if len(texts) == n:
            return texts

    texts = []
    for i, page in enumerate(reader.pages):
        texts.append(page.extract_text() or "")
        tick(i)
    return texts


def page_count(path: str) -> tuple[int, list[str], bool]:
    """Lo que se sabe de un PDF sin extraer el texto: (páginas, rótulos,
    tiene_rótulos). Es rápido, y sirve para informar apenas se elige el
    archivo. Lanza PdfError si no puede abrirlo."""
    reader = _open(path)
    labels, has_labels = _labels(reader)
    return len(reader.pages), labels, has_labels


def extract_pages(path: str, progress: Progress | None = None) -> Document:
    """Lee el PDF de `path`. Lanza PdfError si no puede.

    Si se da `progress`, se la llama con (hechas, total) después de cada
    página; puede lanzar una excepción para cancelar la lectura, y esa
    excepción sale tal cual de aquí.
    """
    reader = _open(path)
    labels, has_labels = _labels(reader)
    return Document(_texts(path, reader, progress), labels, has_labels)


# --------------------------------------------------------------------------
# Resumen de los rótulos
# --------------------------------------------------------------------------

_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}
_ROMAN_RE = re.compile(r"^[ivxlcdm]+$", re.IGNORECASE)


def _roman_value(s: str) -> int | None:
    """El valor de un número romano corriente, o None si no lo es."""
    if not _ROMAN_RE.match(s):
        return None
    total = 0
    values = [_ROMAN[c] for c in s.lower()]
    for i, v in enumerate(values):
        # Subtractive notation: a smaller value before a larger one
        if i + 1 < len(values) and v < values[i + 1]:
            total -= v
        else:
            total += v
    return total


def _kind_and_value(label: str) -> tuple[str, int | None]:
    """Clase de rótulo (arábigo, romano en minúscula o mayúscula, otro) y
    su valor numérico."""
    if label.isdigit():
        return "arabic", int(label)
    value = _roman_value(label)
    if value is not None:
        return ("roman-lower" if label.islower() else "roman-upper"), value
    return "other", None


def describe_labels(labels: list[str], limit: int = 6) -> str:
    """Resume la numeración en tramos: “i–xii, 1–300, Lám. IV”.

    Un tramo junta los rótulos seguidos de la misma clase cuyo valor sube
    de uno en uno. Si hay más de `limit` tramos se muestran los primeros y
    se indica cuántos faltan.
    """
    runs: list[tuple[str, str]] = []
    prev: tuple[str, int | None] | None = None
    for label in labels:
        kind, value = _kind_and_value(label)
        # Same kind and the next number: the run goes on
        if (prev is not None and kind != "other" and prev[0] == kind
                and prev[1] is not None and value == prev[1] + 1):
            runs[-1] = (runs[-1][0], label)
        else:
            runs.append((label, label))
        prev = (kind, value)

    parts = [a if a == b else f"{a}–{b}" for a, b in runs]
    if len(parts) > limit:
        hidden = len(parts) - limit
        parts = parts[:limit] + [f"y {hidden} tramos más"]
    return ", ".join(parts)
