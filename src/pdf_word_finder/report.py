"""El informe de la búsqueda y su exportación a TXT y CSV.

Lo componen aquí tanto el programa de línea de comandos como la interfaz
gráfica, de modo que no hay dos versiones del informe que puedan divergir.
El informe es una lista de renglones con su clase (Line): la consola los
imprime tal cual, y la ventana usa la clase para darles estilo.
"""

import csv
from typing import Literal, NamedTuple

from .patterns import display_term
from .search import Result
from .text import plural, sort_key

CSV_HEADER = ["termino", "pagina_secuencial", "pagina_rotulada",
              "apariciones", "contexto"]

LEGEND = "Convención: página rotulada [sec. página secuencial]"

# Las clases de renglón de un informe, para que la ventana les dé estilo
Kind = Literal["entry", "heading", "missing", "page", "snippet", "blank",
               "legend"]


class Line(NamedTuple):
    """Un renglón del informe.

    head: cuántos caracteres del principio son el término (para
    destacarlo); term: el término tal como se escribió, con su “re:”.
    """
    kind: Kind
    text: str
    head: int = 0
    term: str = ""


def fmt_page(logical: int, label: str, show_logical: bool) -> str:
    """Devuelve el número rotulado; con show_logical añade el secuencial.

    Se informa el rótulo impreso, que es el que le sirve al lector. El
    número secuencial solo aparece si se pide, y solo cuando difiere.
    """
    if show_logical and label != str(logical):
        return f"{label} [sec. {logical}]"
    return label


def alphabetical_terms(terms: list[str]) -> list[str]:
    return sorted(terms, key=lambda t: sort_key(display_term(t)))


def index_lines(result: Result, show_logical: bool = False,
                alphabetical: bool = False) -> list[Line]:
    """Renglones del formato de lista: “término pág., pág., pág.”."""
    terms = alphabetical_terms(result.terms) if alphabetical else result.terms
    lines = []
    for term in terms:
        hits = result.hits.get(term)
        # Los términos sin apariciones no van en la lista (ver las notas)
        if not hits:
            continue
        shown = display_term(term)
        pages = ", ".join(fmt_page(h.logical, h.label, show_logical)
                          for h in hits)
        lines.append(Line("entry", f"{shown} {pages}", len(shown), term))
    return lines


def detailed_lines(result: Result, show_logical: bool = False,
                   context: bool = True,
                   alphabetical: bool = False) -> list[Line]:
    """Recuento por término y una página por renglón, con los fragmentos
    de contexto debajo de cada página (si los hay y `context` lo pide)."""
    terms = alphabetical_terms(result.terms) if alphabetical else result.terms
    lines: list[Line] = []
    for term in terms:
        hits = result.hits.get(term, [])
        quoted = f"“{display_term(term)}”"
        if not hits:
            lines.append(Line("missing", f"{quoted}: sin apariciones",
                              len(quoted), term))
            continue
        total = sum(h.count for h in hits)
        lines.append(Line(
            "heading",
            f"{quoted}: {total} {plural(total, 'aparición', 'apariciones')}"
            f" en {len(hits)} {plural(len(hits), 'página', 'páginas')}",
            len(quoted), term))
        for h in hits:
            # "×3" only when the page has more than one hit
            times = f" ×{h.count}" if h.count > 1 else ""
            lines.append(Line(
                "page", f"    {fmt_page(h.logical, h.label, show_logical)}"
                        f"{times}", term=term))
            if context:
                lines.extend(Line("snippet", f"        {s}", term=term)
                             for s in h.snippets)
        lines.append(Line("blank", ""))
    if result.has_labels and show_logical:
        lines.append(Line("legend", LEGEND))
    # Sin renglón en blanco al final
    while lines and lines[-1].kind == "blank":
        lines.pop()
    return lines


def report_lines(result: Result, *, show_logical: bool = False,
                 detailed: bool = False, alphabetical: bool = False,
                 context: bool = True) -> list[Line]:
    """Los renglones del informe, en el formato pedido."""
    if detailed:
        return detailed_lines(result, show_logical, context, alphabetical)
    return index_lines(result, show_logical, alphabetical)


def report_notes(result: Result, *, detailed: bool = False) -> list[str]:
    """Las advertencias: falta de rótulos, páginas sin texto y, en el
    formato de lista, los términos sin apariciones."""
    notes: list[str] = []
    if not result.has_labels:
        notes.append("nota: este PDF no tiene árbol /PageLabels; se supone "
                     "que los números rotulados coinciden con los "
                     "secuenciales.")
    if result.empty_pages:
        notes.append(f"nota: {result.empty_pages} de {result.total_pages} "
                     f"{plural(result.total_pages, 'página', 'páginas')} no "
                     f"arrojaron texto (¿digitalización sin OCR?).")
    # El informe detallado ya dice cuáles no aparecen
    if not detailed:
        missing = [display_term(t) for t in result.terms
                   if not result.hits.get(t)]
        if missing:
            notes.append("sin apariciones: " + ", ".join(missing))
    return notes


def build_report(result: Result, *, show_logical: bool = False,
                 detailed: bool = False, alphabetical: bool = False,
                 context: bool = True) -> tuple[str, str]:
    """Arma el informe como texto. Devuelve (informe, notas).

    Formato de lista (por omisión), pensado para copiarse a un índice:

        Sharahzad 3, 5, 23, 34
        Nombre de Dios 5, 23

    Formato detallado, con el recuento por término y una página por
    renglón, que es donde caben los fragmentos de contexto.

    Las notas van aparte: el programa de línea de comandos las manda al
    canal de error, y la interfaz las muestra encima del informe.
    """
    lines = report_lines(result, show_logical=show_logical,
                         detailed=detailed, alphabetical=alphabetical,
                         context=context)
    notes = report_notes(result, detailed=detailed)
    return "\n".join(line.text for line in lines), "\n".join(notes)


def write_txt(path: str, result: Result, show_logical: bool = False) -> int:
    """Escribe la lista alfabetizada en un archivo de texto. Devuelve el
    número de renglones escritos. Lanza OSError si no puede."""
    lines = [line.text for line in
             index_lines(result, show_logical, alphabetical=True)]
    with open(path, "w", encoding="utf-8") as fh:
        # Un salto de renglón al final, salvo si el archivo queda vacío
        fh.write("\n".join(lines) + ("\n" if lines else ""))
    return len(lines)


def write_csv(path: str, result: Result) -> None:
    """Escribe una fila por término y página, en orden alfabético. Lanza
    OSError si no puede."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CSV_HEADER)
        for term in alphabetical_terms(result.terms):
            for h in result.hits.get(term, []):
                # The snippets go in one cell, joined by " | "
                w.writerow([display_term(term), h.logical, h.label, h.count,
                            " | ".join(h.snippets)])
