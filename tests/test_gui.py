"""La ventana, en una pantalla virtual (Xvfb) propia: nada aparece en el
escritorio. Se prueba como la usaría alguien (elegir el PDF, escribir los
términos, buscar, cambiar opciones) y que en una pantalla de 192 dpi se vea
el doble de grande, fuentes incluidas."""

import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")

from pdf_word_finder import build_report, extract_pages, search  # noqa: E402
from pdf_word_finder.gui import app, hidpi  # noqa: E402
from pdf_word_finder.gui import settings as settings_mod  # noqa: E402
from pdf_word_finder.search import Options  # noqa: E402

SRC = str(Path(app.__file__).resolve().parents[2])


# --- displays ---------------------------------------------------------------

def display_works(number: int) -> bool:
    """Si Tk puede abrir una ventana en :NUMBER (en otro proceso)."""
    probe = "import tkinter; tkinter.Tk().destroy()"
    try:
        done = subprocess.run([sys.executable, "-c", probe],
                              env={**os.environ, "DISPLAY": f":{number}"},
                              capture_output=True, timeout=10)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


def start_xvfb(number: int, dpi: int):
    # With -dpi, the screen reports that size in millimetres: Tk and Xft
    # read it from there
    xvfb = subprocess.Popen(
        ["Xvfb", f":{number}", "-screen", "0", "2400x1800x24", "-dpi",
         str(dpi), "-nolisten", "tcp"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.monotonic() + 5
    while time.monotonic() < end and xvfb.poll() is None:
        if display_works(number):
            return xvfb
        time.sleep(0.1)
    xvfb.terminate()
    xvfb.wait()
    return None


def xvfb_display(dpi: int):
    """Un Xvfb en un número al azar, probado; (proceso, número) o skip."""
    if not shutil.which("Xvfb"):
        pytest.skip("Xvfb is not installed")
    # Random numbers: two test runs side by side must not collide
    for number in random.sample(range(100, 900), 4):
        xvfb = start_xvfb(number, dpi)
        if xvfb:
            return xvfb, number
    pytest.skip("Xvfb started, but no window could be opened on it")


@pytest.fixture(scope="module")
def display():
    xvfb, number = xvfb_display(96)
    old = os.environ.get("DISPLAY")
    os.environ["DISPLAY"] = f":{number}"
    yield number
    xvfb.terminate()
    xvfb.wait()
    if old is None:
        del os.environ["DISPLAY"]
    else:
        os.environ["DISPLAY"] = old


@pytest.fixture(scope="module")
def hidpi_display():
    """Una segunda pantalla, de 192 dpi, como la de un portátil HiDPI."""
    xvfb, number = xvfb_display(192)
    yield number
    xvfb.terminate()
    xvfb.wait()


# --- the window -------------------------------------------------------------

@pytest.fixture
def win(display, tmp_path, monkeypatch):
    """Una ventana con sus ajustes en una carpeta temporal, y sin cuadros
    de diálogo de verdad: se anotan en win.dialogs."""
    dialogs = []
    monkeypatch.setattr(app.messagebox, "showerror",
                        lambda *a, **k: dialogs.append(("error", a)))
    root = tk.Tk()
    window = app.Window(root, settings_mod.Settings(),
                        settings_file=tmp_path / "settings.json")
    window.dialogs = dialogs
    root.update()
    yield window
    try:
        # quit(), and not destroy(): it also stops the polling
        window.quit()
    except tk.TclError:
        # Already closed by the test
        pass


def pump(window, until, timeout=10.0):
    """Atiende los eventos de la ventana hasta que UNTIL() sea cierto."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        window.root.update()
        if until():
            return
        time.sleep(0.01)
    raise AssertionError("timed out")


def searched(window, pdf, terms):
    """Elige el PDF, escribe los términos, busca y espera el resultado."""
    window.set_pdf(pdf)
    window.set_terms(terms)
    window.search()
    pump(window, lambda: window.result is not None
         and not window.worker.busy)


def results_text(window) -> str:
    return window.results.get("1.0", "end-1c")


def test_first_view(win):
    # Before any search: the explanation, and nothing to save or copy
    assert results_text(win) == app.PLACEHOLDER
    assert win.btn_txt.instate(["disabled"])
    assert win.btn_copy.instate(["disabled"])
    assert not win.notes.winfo_ismapped()
    assert win.var_count.get() == "ningún término"


def test_pdf_info(win, labelled_pdf, plain_pdf, tmp_path):
    win.set_pdf(labelled_pdf)
    pump(win, lambda: "páginas" in win.var_info.get())
    assert win.var_info.get() == \
        "7 páginas · numeración impresa: i–ii, 1–5"
    assert win.root.title() == "rotulado.pdf — pdf-word-finder"
    win.set_pdf(plain_pdf)
    pump(win, lambda: "sin numeración" in win.var_info.get())
    # A path that does not exist: said next to it, with no dialog
    win.set_pdf(str(tmp_path / "nope.pdf"))
    pump(win, lambda: "No se encontró" in win.var_info.get())
    assert win.dialogs == []


def test_search_shows_the_same_report_as_the_console(win, labelled_pdf):
    searched(win, labelled_pdf, "amor\n# nada\nSharahzad\nzzz\n")
    expected, _ = build_report(search(extract_pages(labelled_pdf),
                                      ["amor", "Sharahzad", "zzz"],
                                      Options()))
    assert results_text(win) == expected
    assert win.var_count.get() == "3 términos"
    # The notes go to the band above, not into the results
    assert win.notes.winfo_ismapped()
    notes = win.notes_label.cget("text")
    assert "Sin apariciones: zzz" in notes
    assert "Nota: 1 de 7 páginas no arrojaron texto" in notes
    assert win.var_summary.get() == (
        "5 apariciones en 4 de 7 páginas · 2 de 3 términos encontrados")
    assert win.btn_txt.instate(["!disabled"])
    # The term is in bold
    start, end = win.results.tag_ranges("term")[:2]
    assert win.results.get(start, end) == "amor"


def test_report_options_redraw_without_searching(win, labelled_pdf,
                                                 monkeypatch):
    searched(win, labelled_pdf, "re:virtu(s|tem|tis)\namor")
    starts = []
    monkeypatch.setattr(win.worker, "start_search",
                        lambda *a: starts.append(a) or True)
    win.var_format.set("detailed")
    assert results_text(win).startswith(
        "“virtu(s|tem|tis)”: 4 apariciones en 2 páginas\n    1\n")
    # Con contexto: los fragmentos, con las coincidencias resaltadas
    win.var_format.set("context")
    assert "Virtus, virtutem" in results_text(win)
    marked = win.results.tag_ranges("match")
    words = {win.results.get(a, b).lower()
             for a, b in zip(marked[::2], marked[1::2])}
    assert {"virtus", "virtutem", "virtutis", "amor"} <= words
    win.var_alpha.set(True)
    assert results_text(win).startswith("“amor”")
    win.var_format.set("list")
    win.var_logical.set(True)
    assert results_text(win).splitlines()[0] == \
        "amor i [sec. 1], 1 [sec. 3], 2 [sec. 4]"
    # None of this searched again
    win.root.after(500, lambda: None)
    pump(win, lambda: True)
    assert starts == []


def test_search_options_search_again(win, labelled_pdf):
    searched(win, labelled_pdf, "Amor")
    assert win.result.total() == 3
    first = win.result
    win.search_vars["case_sensitive"].set(True)
    # A moment later, by itself, and without reading the PDF again
    pump(win, lambda: win.result is not first and not win.worker.busy)
    assert win.result.total() == 0
    assert results_text(win) == "Ningún término aparece en el PDF."
    assert win.btn_txt.instate(["disabled"])
    assert win.btn_copy.instate(["!disabled"])


def test_stale_results_are_marked(win, labelled_pdf):
    searched(win, labelled_pdf, "amor")
    win.terms.insert("end", "\nvirtus")
    win.terms.event_generate("<<Modified>>")
    win.root.update()
    assert "Los términos cambiaron" in win.var_summary.get()
    assert win.var_count.get() == "2 términos"


def test_missing_input_is_said_in_the_status_bar(win, labelled_pdf):
    win.search()
    assert win.var_status.get() == "Elija primero un PDF."
    win.set_pdf(labelled_pdf)
    win.search()
    assert win.var_status.get() == "Escriba al menos un término."
    assert win.dialogs == [] and not win.worker.busy


def test_bad_regex_shows_a_dialog(win, labelled_pdf):
    win.set_pdf(labelled_pdf)
    win.set_terms("re:(")
    win.search()
    pump(win, lambda: win.dialogs)
    assert "mal formada" in win.dialogs[0][1][1]
    assert win.btn_search.instate(["!disabled"])


def test_cancel(win, labelled_pdf, monkeypatch):
    import threading

    real = win.worker._progress
    reached, go = threading.Event(), threading.Event()

    # El hilo se detiene en la primera página hasta que la ventana cancele
    def progress(done, total):
        if done == 1:
            reached.set()
            go.wait(5)
        real(done, total)

    monkeypatch.setattr(win.worker, "_progress", progress)
    win.set_pdf(labelled_pdf)
    win.set_terms("amor")
    win.search()
    assert win.btn_cancel.instate(["!disabled"])
    pump(win, reached.is_set)
    win.cancel()
    assert win.var_status.get() == "Cancelando…"
    go.set()
    pump(win, lambda: win.var_status.get() == "Búsqueda cancelada.")
    assert win.result is None
    assert win.btn_cancel.instate(["disabled"])
    assert win.btn_search.instate(["!disabled"])


def test_copy_and_save(win, labelled_pdf, tmp_path, monkeypatch):
    searched(win, labelled_pdf, "amor\nvirtus")
    win.copy()
    assert win.root.clipboard_get() == "amor i, 1, 2\nvirtus 1, 5"
    out = tmp_path / "lista.txt"
    names = []

    def ask(**options):
        names.append(options["initialfile"])
        return str(out)

    monkeypatch.setattr(app.filedialog, "asksaveasfilename", ask)
    win.save_txt()
    assert out.read_text(encoding="utf-8") == "amor i, 1, 2\nvirtus 1, 5\n"
    # The name offered comes from the PDF's
    assert names == ["rotulado-indice.txt"]
    out = tmp_path / "datos.csv"
    win.save_csv()
    assert out.read_text(encoding="utf-8").startswith("termino,")


def test_shortcuts_do_not_type_in_the_terms_box(win):
    """Tk's Text binds Ctrl+O (a new line) and Ctrl+Enter itself: the terms
    box needs bindings of its own, which run first and stop the key."""
    terms = win.terms
    # Own bindings come before the Text class ones
    tags = terms.bindtags()
    assert tags.index(str(terms)) < tags.index("Text")
    for seq in ("<Control-Key-o>", "<Control-Key-Return>", "<Key-F5>",
                "<Control-Key-l>"):
        script = terms.bind(seq)
        assert script, seq
        # The script Tkinter makes ends in “if {"[...]" == "break"} break”
        assert "break" in script


def test_settings_are_remembered(win, labelled_pdf, tmp_path):
    win.set_pdf(labelled_pdf)
    win.search_vars["case_sensitive"].set(True)
    win.var_format.set("context")
    win.var_width.set("90")
    win.quit()
    saved = settings_mod.load(tmp_path / "settings.json")
    assert saved.case_sensitive is True
    assert saved.report_format == "context"
    assert saved.context_width == 90
    assert saved.last_dir == str(Path(labelled_pdf).parent)
    assert "x" in saved.geometry


def test_width_spinbox_only_with_context(win):
    assert win.spin_width.instate(["disabled"])
    win.var_format.set("context")
    assert win.spin_width.instate(["!disabled"])


def test_command_line_arguments():
    args = app.build_parser().parse_args(["libro.pdf", "--words-file",
                                          "t.txt"])
    assert (args.pdf, args.words_file) == ("libro.pdf", "t.txt")


# --- HiDPI ------------------------------------------------------------------

# Mide la ventana en otro proceso, pues fontconfig lee su configuración una
# sola vez
MEASURE = """
import tkinter as tk
from pdf_word_finder.gui import app, settings
root = tk.Tk()
w = app.Window(root, settings.Settings(geometry="1x1"),
               settings_file=__import__("pathlib").Path("/nonexistent/x"))
root.update_idletasks()
print(w.font_factor, root.winfo_reqwidth(), root.winfo_reqheight(),
      w.btn_search.winfo_reqheight(), w.results.winfo_reqheight())
root.destroy()
"""

FONTS_CONF = """<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <include ignore_missing="yes">/etc/fonts/fonts.conf</include>
  {rule}
</fontconfig>
"""
DPI_RULE = ('<match target="pattern"><edit mode="assign" name="dpi">'
            '<double>96</double></edit></match>')


def fontconfig_env(conf: Path) -> dict[str, str]:
    """El entorno con CONF como única configuración de fontconfig.

    /etc/fonts/fonts.conf also reads ~/.config/fontconfig/fonts.conf (which may
    set the dpi itself): so a home of its own, next to CONF."""
    cache = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return {**os.environ, "FONTCONFIG_FILE": str(conf),
            "HOME": str(conf.parent),
            "XDG_CONFIG_HOME": str(conf.parent / "config"),
            "XDG_CACHE_HOME": cache, "PYTHONPATH": SRC}


def measure(number: int, conf: Path) -> list[float]:
    env = {**fontconfig_env(conf), "DISPLAY": f":{number}"}
    done = subprocess.run([sys.executable, "-c", MEASURE], env=env,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return [float(x) for x in done.stdout.split()]


def test_twice_as_big_at_192_dpi(display, hidpi_display, tmp_path):
    plain = tmp_path / "plain.conf"
    plain.write_text(FONTS_CONF.format(rule=""))
    small = measure(display, plain)
    large = measure(hidpi_display, plain)
    assert small[0] == large[0] == 1.0
    # The window, the button and the results box: all twice as big
    for i in (1, 2, 3, 4):
        assert large[i] == pytest.approx(2 * small[i], rel=0.12), \
            (i, small, large)


def test_fonts_fixed_when_fontconfig_sets_dpi(hidpi_display, tmp_path):
    """With fonts.conf setting 96 dpi, Xft drew the text at half size on a
    192 dpi screen; the window must make it up, and look as without the
    rule."""
    plain, fixed = tmp_path / "plain.conf", tmp_path / "fixed.conf"
    plain.write_text(FONTS_CONF.format(rule=""))
    fixed.write_text(FONTS_CONF.format(rule=DPI_RULE))
    without = measure(hidpi_display, plain)
    with_rule = measure(hidpi_display, fixed)
    assert without[0] == 1.0
    assert with_rule[0] == pytest.approx(2.0, rel=0.02)
    for i in (1, 2, 3, 4):
        assert with_rule[i] == pytest.approx(without[i], rel=0.12), \
            (i, without, with_rule)


def test_screen_scale_never_below_one():
    class Root:
        def __init__(self, dpi):
            # Solo lo que usa screen_scale: tk scaling, en píxeles por punto
            self.tk = self
            self.dpi = dpi

        def call(self, *args):
            assert args == ("tk", "scaling")
            return self.dpi / 72

    assert hidpi.screen_scale(Root(72)) == 1.0
    assert hidpi.screen_scale(Root(96)) == 1.0
    assert hidpi.screen_scale(Root(192)) == 2.0


def test_fonts_are_scalable(display):
    root = tk.Tk()
    try:
        # The Tk of these tests (the system's, with Xft) must have them
        assert hidpi.scalable_fonts(root)
    finally:
        root.destroy()
