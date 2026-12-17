"""El trabajo de la ventana que corre en segundo plano.

Leer un libro entero lleva varios segundos, así que la extracción y la
búsqueda corren en un hilo aparte. El hilo no toca la ventana (tkinter no
lo admite): deja mensajes en una cola, que la ventana recoge desde el hilo
principal. Este módulo no importa tkinter, de modo que se prueba sin
pantalla.
"""

import os
import queue
import threading
from dataclasses import dataclass

from ..extraction import Document, PdfError, extract_pages, page_count
from ..patterns import PatternError
from ..search import Options, Result, search


class SearchError(Exception):
    """Un error que la ventana muestra tal cual en un cuadro de diálogo."""


class Cancelled(Exception):
    """La lectura se canceló desde la ventana."""


# --- los mensajes que el hilo deja en la cola ----------------------------

@dataclass(frozen=True)
class Progress:
    done: int
    total: int


@dataclass(frozen=True)
class Done:
    result: Result
    options: Options


@dataclass(frozen=True)
class Failed:
    message: str


@dataclass(frozen=True)
class Stopped:
    """La búsqueda terminó por una cancelación."""


@dataclass(frozen=True)
class Info:
    """Lo que se sabe del PDF apenas se elige: páginas y rótulos, o el
    error que impidió saberlo (que la ventana muestra sin diálogo)."""
    path: str
    pages: int = 0
    labels: tuple[str, ...] = ()
    has_labels: bool = False
    error: str = ""


class DocumentCache:
    """Guarda el texto del último PDF leído.

    Cambiar una opción y volver a buscar no relee el archivo; sí lo relee
    si el archivo cambió en el disco (otra fecha de modificación).
    """

    def __init__(self) -> None:
        self._key: tuple[str, float] | None = None
        self._doc: Document | None = None
        self._lock = threading.Lock()

    @staticmethod
    def _key_of(path: str) -> tuple[str, float]:
        try:
            return (os.path.abspath(path), os.path.getmtime(path))
        except OSError:
            # Si el archivo no existe, extract_pages lo dirá
            return (os.path.abspath(path), -1.0)

    def get(self, path: str) -> Document | None:
        with self._lock:
            return self._doc if self._key == self._key_of(path) else None

    def put(self, path: str, doc: Document) -> None:
        # Un PDF a la vez basta
        with self._lock:
            self._key, self._doc = self._key_of(path), doc

    def clear(self) -> None:
        with self._lock:
            self._key = self._doc = None


def run_search(path: str, terms: list[str], opts: Options,
               cache: DocumentCache | None = None,
               progress=None) -> Result:
    """La búsqueda completa, con los errores convertidos en SearchError.

    `progress(hechas, total)` se llama por cada página leída; si lanza
    Cancelled, la lectura se detiene y Cancelled sale de aquí.
    """
    doc = cache.get(path) if cache is not None else None
    if doc is None:
        try:
            doc = extract_pages(path, progress)
        except (PdfError, Cancelled):
            raise
        except Exception as exc:
            # pypdf puede fallar de mil maneras con un archivo dañado
            raise SearchError(f"No se pudo leer el PDF: {exc}") from None
        if cache is not None:
            cache.put(path, doc)
    try:
        return search(doc, terms, opts)
    except PatternError as exc:
        raise SearchError(str(exc)) from None


class Worker:
    """Lanza búsquedas y lecturas en un hilo, una a la vez, y deja sus
    resultados en `self.messages`."""

    def __init__(self) -> None:
        self.messages: queue.Queue = queue.Queue()
        self.cache = DocumentCache()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def cancel(self) -> None:
        self._cancel.set()

    def _progress(self, done: int, total: int) -> None:
        # Se llama desde el hilo de trabajo, tras cada página
        if self._cancel.is_set():
            raise Cancelled()
        self.messages.put(Progress(done, total))

    def start_search(self, path: str, terms: list[str],
                     opts: Options) -> bool:
        """Empieza una búsqueda. Devuelve False si ya hay una en curso."""
        if self.busy:
            return False
        self._cancel.clear()

        def job() -> None:
            try:
                result = run_search(path, terms, opts, self.cache,
                                    self._progress)
                self.messages.put(Done(result, opts))
            except Cancelled:
                self.messages.put(Stopped())
            except (PdfError, SearchError) as exc:
                self.messages.put(Failed(str(exc)))
            except Exception as exc:
                # Safety net: the window must always hear back
                self.messages.put(Failed(f"Error inesperado: {exc}"))

        self._thread = threading.Thread(target=job, daemon=True)
        self._thread.start()
        return True

    def start_info(self, path: str) -> None:
        """Cuenta las páginas y lee los rótulos, sin extraer el texto.

        Corre en su propio hilo, aparte de las búsquedas: es rápido, y su
        resultado solo sirve de aviso.
        """
        def job() -> None:
            try:
                pages, labels, has_labels = page_count(path)
                self.messages.put(Info(path, pages, tuple(labels),
                                       has_labels))
            except Exception as exc:
                # Sin cuadro de diálogo: la ventana lo muestra junto al archivo
                self.messages.put(Info(path, error=str(exc)))

        threading.Thread(target=job, daemon=True).start()
