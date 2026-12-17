"""La ventana de pdf-word-finder.

A la izquierda, el archivo, los términos y las opciones; a la derecha, los
resultados, con las advertencias en una franja aparte. La búsqueda corre en
segundo plano (worker.py), con una barra de progreso y un botón para
cancelarla. Las opciones del informe (formato, orden, página secuencial)
cambian lo que se muestra sin volver a buscar; las de búsqueda vuelven a
buscar solas, sin releer el PDF, si ya hay resultados.
"""

import argparse
import os
import platform
import queue
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, messagebox, ttk

from .. import __copyright__, __license__, __version__
from ..extraction import describe_labels, load_pymupdf
from ..patterns import PatternError, build_pattern
from ..report import Line, report_lines, report_notes
from ..search import Options, Result, read_terms
from ..text import plural
from . import settings as settings_mod
from .hidpi import fit_fonts, font_factor, scalable_fonts, screen_scale
from .widgets import ScrolledText, Tooltip
from .worker import Done, Failed, Info, Progress, Stopped, Worker

# --- colours (the window always uses a light theme) -----------------------
MUTED = "#5f6368"
ERROR = "#b3261e"
NOTE_BG = "#fff4ce"
NOTE_FG = "#5c4300"
MATCH_BG = "#ffe08a"
TOOLTIP_BG = "#ffffe6"

# Lo que dice el cuadro de resultados antes de la primera búsqueda
PLACEHOLDER = (
    "Elija un PDF, escriba los términos (uno por renglón) y pulse Buscar "
    "(Ctrl+Intro).\n\n"
    "Cada término sale en un renglón con las páginas en que aparece, con "
    "el número impreso en la página, listo para copiarse a un índice:\n\n"
    "    Sharahzad 3, 5, 23, 34\n"
    "    Nombre de Dios 5, 23")

# Ayuda de cada opción, para las ayudas emergentes
TIPS = {
    "ignore_accents": "“busqueda” encuentra también “búsqueda”, y al revés.",
    "case_sensitive": "“Amor” ya no encuentra “amor”.",
    "substring": "Encuentra el término también dentro de otras palabras: "
                 "“amor” encuentra “amoroso”.",
    "dehyphenate": "Vuelve a unir las palabras partidas por un guion al "
                   "final del renglón (“vir-” + “tus” = “virtus”).",
    "regex": "Trata todos los términos como expresiones regulares, sin "
             "necesidad de escribir “re:” delante de cada uno.",
    "regex_word": "Exige que las expresiones regulares coincidan con "
                  "palabras completas, como los términos corrientes.",
    "list": "Un renglón por término con sus páginas, listo para un índice.",
    "detailed": "El número de apariciones de cada término y una página "
                "por renglón.",
    "context": "Como el detallado, con un fragmento del texto alrededor "
               "de cada aparición.",
    "alphabetical": "Ordena los términos con el alfabeto español (la ñ "
                    "después de la n); si no, en el orden en que se "
                    "escribieron.",
    "show_logical": "Añade entre corchetes la posición de la página en el "
                    "archivo cuando difiere del número impreso.",
}

TERMS_HELP = """\
Un término por renglón. Un renglón vacío no cuenta, y “#” inicia un \
comentario hasta el final del renglón.

Palabras y frases
    amor
    de rerum natura
Por omisión se buscan palabras completas: “amor” no encuentra “amoroso” \
(para eso está “Buscar dentro de las palabras”). Una frase se encuentra \
aunque esté partida entre dos renglones.

Expresiones regulares
    re:virtu(s|tem|tis)
    re:Marcolph\\w*
“re:” al principio convierte el término en una expresión regular (de \
Python). La opción “Todos los términos son expresiones regulares” evita \
escribirlo en cada renglón.

Listas
“Cargar lista…” añade los términos de un archivo de texto (UTF-8), con el \
mismo formato.\
"""


def system_name() -> str:
    """El sistema operativo, para los datos técnicos."""
    s = platform.system()
    if s == "Darwin":
        name = f"macOS {platform.mac_ver()[0]}"
    elif s == "Windows":
        name = f"Windows {platform.release()}"
    else:
        name = f"{s} {platform.release().split('-')[0]}"
    return f"{name} ({platform.machine()})"


def technical_data() -> str:
    """Lo que hace falta saber si algo va mal y hay que preguntar."""
    lines = [f"pdf-word-finder {__version__}",
             f"Python {sys.version.split()[0]}",
             f"Tcl/Tk {tk.TkVersion}"]
    try:
        import pypdf
        lines.append(f"pypdf {pypdf.__version__}")
    except Exception:
        lines.append("pypdf: no encontrado")
    # Ask the extraction itself, so the window cannot disagree with it
    mupdf = load_pymupdf()
    if mupdf is None:
        lines.append("PyMuPDF: no instalado (se extrae con pypdf)")
    else:
        v = getattr(mupdf, "__version__", "") or ""
        if not v:
            # Old versions keep it elsewhere
            try:
                v = getattr(mupdf, "version", ("",))[0] or ""
            except Exception:
                v = ""
        lines.append(f"PyMuPDF {v}".strip() + " (extractor en uso)")
    lines.append("ejecutable autónomo (PyInstaller)"
                 if getattr(sys, "frozen", False)
                 else "ejecutado desde el código fuente")
    lines.append(f"sistema: {system_name()}")
    return "\n".join(lines)


class Window:
    """La ventana principal."""

    def __init__(self, root: tk.Tk, settings: settings_mod.Settings | None
                 = None, settings_file: Path | None = None) -> None:
        self.root = root
        self.settings_file = settings_file
        self.settings = (settings or settings_mod.Settings()).cleaned()
        self.worker = Worker()
        # El último resultado, y las opciones con que se obtuvo
        self.result: Result | None = None
        self.result_options: Options | None = None
        # La búsqueda pendiente cuando cambia una opción (un id de after)
        self._pending: str | None = None
        self._terms_changed = False
        self._info_path = ""

        # Los tamaños en píxeles están pensados para 96 dpi y se
        # multiplican por la escala de la pantalla
        self.scale = screen_scale(root)
        # Y si fontconfig dibuja las fuentes a otra dpi, se corrigen
        self.font_factor = font_factor(root)
        fit_fonts(root, self.font_factor)

        self._styles()
        self._variables()
        self._menu()
        self._layout()
        self._bindings()

        root.title("pdf-word-finder")
        root.minsize(self.px(760), self.px(520))
        if self.settings.geometry:
            try:
                root.geometry(self.settings.geometry)
            except tk.TclError:
                pass
        else:
            root.geometry(f"{self.px(1100)}x{self.px(720)}")
        root.protocol("WM_DELETE_WINDOW", self.quit)

        self._show_placeholder()
        self._poll()

    # -- sizes and styles ---------------------------------------------------

    def px(self, n: float) -> int:
        """N píxeles de una pantalla de 96 dpi, en esta pantalla."""
        return round(n * self.scale)

    def _styles(self) -> None:
        style = ttk.Style(self.root)
        # El tema “default” de Linux es feo; “clam” se ve mejor. En Windows
        # y macOS se deja el tema nativo
        if style.theme_use() == "default" and "clam" in style.theme_names():
            style.theme_use("clam")

        base = font.nametofont("TkDefaultFont", root=self.root)
        self.font_bold = base.copy()
        self.font_bold.configure(weight="bold")
        self.font_title = base.copy()
        self.font_title.configure(size=round(int(base.cget("size")) * 1.6),
                                  weight="bold")
        self.font_italic = base.copy()
        self.font_italic.configure(slant="italic")
        fixed = font.nametofont("TkFixedFont", root=self.root)
        self.font_fixed_bold = fixed.copy()
        self.font_fixed_bold.configure(weight="bold")

        style.configure("Accent.TButton", font=self.font_bold,
                        padding=(self.px(14), self.px(4)))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Error.TLabel", foreground=ERROR)
        style.configure("Title.TLabel", font=self.font_title)
        style.configure("Note.TFrame", background=NOTE_BG)
        style.configure("Note.TLabel", background=NOTE_BG,
                        foreground=NOTE_FG)
        style.configure("Tooltip.TLabel", background=TOOLTIP_BG,
                        foreground="black", relief="solid", borderwidth=1)
        style.configure("Status.Horizontal.TProgressbar",
                        thickness=self.px(8))

    def _variables(self) -> None:
        s = self.settings
        self.var_path = tk.StringVar()
        self.var_info = tk.StringVar()
        self.var_count = tk.StringVar(value="ningún término")
        self.var_summary = tk.StringVar()
        self.var_status = tk.StringVar(value="Listo.")
        # Opciones de búsqueda: cambiar una vuelve a buscar
        self.search_vars = {
            name: tk.BooleanVar(value=getattr(s, name))
            for name in ("ignore_accents", "case_sensitive", "substring",
                         "dehyphenate", "regex", "regex_word")}
        # Opciones del informe: cambiar una solo vuelve a dibujar
        self.var_format = tk.StringVar(value=s.report_format)
        self.var_alpha = tk.BooleanVar(value=s.alphabetical)
        self.var_logical = tk.BooleanVar(value=s.show_logical)
        self.var_width = tk.StringVar(value=str(s.context_width))

        for var in self.search_vars.values():
            var.trace_add("write", lambda *_: self._search_options_changed())
        for var in (self.var_format, self.var_alpha, self.var_logical):
            var.trace_add("write", lambda *_: self._report_options_changed())
        self.var_width.trace_add("write", lambda *_: self._width_changed())

    # -- menu -----------------------------------------------------------------

    def _menu(self) -> None:
        bar = tk.Menu(self.root)
        self.root.configure(menu=bar)
        # macOS dice Cmd donde los demás dicen Ctrl
        mod = "Cmd" if sys.platform == "darwin" else "Ctrl"

        archivo = tk.Menu(bar, tearoff=False)
        archivo.add_command(label="Abrir PDF…", accelerator=f"{mod}+O",
                            command=self.choose_pdf)
        archivo.add_command(label="Cargar lista de términos…",
                            accelerator=f"{mod}+L", command=self.load_terms)
        archivo.add_separator()
        archivo.add_command(label="Guardar la lista (TXT)…",
                            accelerator=f"{mod}+S", command=self.save_txt)
        archivo.add_command(label="Exportar los resultados (CSV)…",
                            accelerator=f"{mod}+Mayús+S",
                            command=self.save_csv)
        archivo.add_separator()
        archivo.add_command(label="Salir", accelerator=f"{mod}+Q",
                            command=self.quit)
        bar.add_cascade(label="Archivo", menu=archivo)
        self.menu_file = archivo

        editar = tk.Menu(bar, tearoff=False)
        editar.add_command(label="Copiar el informe",
                           accelerator=f"{mod}+Mayús+C", command=self.copy)
        editar.add_separator()
        editar.add_command(label="Borrar los términos",
                           command=self.clear_terms)
        editar.add_command(label="Empezar de nuevo", command=self.clear_all)
        bar.add_cascade(label="Editar", menu=editar)

        buscar = tk.Menu(bar, tearoff=False)
        buscar.add_command(label="Buscar", accelerator=f"{mod}+Intro",
                           command=self.search)
        buscar.add_command(label="Cancelar", accelerator="Esc",
                           command=self.cancel)
        bar.add_cascade(label="Buscar", menu=buscar)

        ayuda = tk.Menu(bar, tearoff=False)
        ayuda.add_command(label="Cómo escribir los términos",
                          accelerator="F1", command=self.show_help)
        ayuda.add_command(label="Acerca de pdf-word-finder",
                          command=self.show_about)
        bar.add_cascade(label="Ayuda", menu=ayuda)

    # -- layout ---------------------------------------------------------------

    def _layout(self) -> None:
        px = self.px
        outer = ttk.Frame(self.root, padding=(px(10), px(10), px(10), 0))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        # --- el archivo, arriba, a todo lo ancho ---
        top = ttk.Frame(outer)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="PDF:", font=self.font_bold).grid(
            row=0, column=0, padx=(0, px(6)))
        self.entry_path = ttk.Entry(top, textvariable=self.var_path)
        self.entry_path.grid(row=0, column=1, sticky="ew")
        ttk.Button(top, text="Abrir…", command=self.choose_pdf).grid(
            row=0, column=2, padx=(px(6), 0))
        self.label_info = ttk.Label(outer, textvariable=self.var_info,
                                    style="Muted.TLabel")
        self.label_info.grid(row=1, column=0, sticky="w",
                             pady=(px(3), px(8)))

        # --- the two panes, with a sash that can be moved ---
        panes = ttk.PanedWindow(outer, orient="horizontal")
        panes.grid(row=2, column=0, sticky="nsew")
        left = ttk.Frame(panes, padding=(0, 0, px(8), 0))
        right = ttk.Frame(panes, padding=(px(8), 0, 0, 0))
        panes.add(left, weight=0)
        panes.add(right, weight=1)
        self._left_pane(left)
        self._right_pane(right)

        # --- barra de estado ---
        status = ttk.Frame(self.root, padding=(px(10), px(4)))
        status.pack(fill="x", side="bottom", before=outer)
        status.columnconfigure(0, weight=1)
        ttk.Label(status, textvariable=self.var_status,
                  style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.progress = ttk.Progressbar(
            status, length=px(180), mode="determinate",
            style="Status.Horizontal.TProgressbar")
        self.progress.grid(row=0, column=1, padx=(px(8), 0))
        self.progress.grid_remove()

    def _left_pane(self, left: ttk.Frame) -> None:
        px = self.px
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        # --- términos ---
        terms = ttk.LabelFrame(left, text="Términos", padding=px(8))
        terms.grid(row=0, column=0, sticky="nsew")
        terms.columnconfigure(0, weight=1)
        terms.rowconfigure(1, weight=1)
        ttk.Label(terms, style="Muted.TLabel", wraplength=px(330),
                  justify="left",
                  text="Uno por renglón. “re:” al principio para una "
                       "expresión regular; “#” inicia un comentario. "
                       "F1: más ayuda.").grid(row=0, column=0, sticky="w",
                                              pady=(0, px(4)))
        box = ScrolledText(terms, width=30, height=12, wrap="none",
                           undo=True, font="TkFixedFont")
        box.grid(row=1, column=0, sticky="nsew")
        self.terms = box.text
        row = ttk.Frame(terms)
        row.grid(row=2, column=0, sticky="ew", pady=(px(6), 0))
        row.columnconfigure(0, weight=1)
        ttk.Label(row, textvariable=self.var_count,
                  style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(row, text="Cargar lista…",
                   command=self.load_terms).grid(row=0, column=1)

        # --- opciones de búsqueda ---
        opts = ttk.LabelFrame(left, text="Búsqueda", padding=px(8))
        opts.grid(row=1, column=0, sticky="ew", pady=(px(8), 0))
        labels = [
            ("ignore_accents", "Ignorar las tildes"),
            ("case_sensitive", "Distinguir mayúsculas"),
            ("substring", "Buscar dentro de las palabras"),
            ("dehyphenate", "Unir las palabras partidas por un guion"),
            ("regex", "Todos los términos son expresiones regulares"),
            ("regex_word", "Expresiones regulares: solo palabras completas"),
        ]
        for i, (name, text) in enumerate(labels):
            check = ttk.Checkbutton(opts, text=text,
                                    variable=self.search_vars[name])
            check.grid(row=i, column=0, sticky="w")
            Tooltip(check, TIPS[name])

        # --- buscar y cancelar ---
        buttons = ttk.Frame(left)
        buttons.grid(row=2, column=0, sticky="ew", pady=(px(10), px(4)))
        buttons.columnconfigure(0, weight=1)
        self.btn_search = ttk.Button(buttons, text="Buscar",
                                     style="Accent.TButton",
                                     command=self.search)
        self.btn_search.grid(row=0, column=0, sticky="ew")
        self.btn_cancel = ttk.Button(buttons, text="Cancelar",
                                     command=self.cancel)
        self.btn_cancel.grid(row=0, column=1, padx=(px(6), 0))
        self.btn_cancel.state(["disabled"])

    def _right_pane(self, right: ttk.Frame) -> None:
        px = self.px
        right.columnconfigure(0, weight=1)
        right.rowconfigure(3, weight=1)

        # --- the report options, over what they change ---
        bar = ttk.Frame(right)
        bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(bar, text="Informe:", font=self.font_bold).pack(
            side="left", padx=(0, px(6)))
        formats = [("list", "Lista"), ("detailed", "Detallado"),
                   ("context", "Con contexto")]
        for value, text in formats:
            radio = ttk.Radiobutton(bar, text=text, value=value,
                                    variable=self.var_format)
            radio.pack(side="left", padx=(0, px(8)))
            Tooltip(radio, TIPS[value])
        # Cuántos caracteres de contexto: solo con el contexto
        self.spin_width = ttk.Spinbox(bar, from_=10, to=300, increment=10,
                                      width=4, textvariable=self.var_width)
        self.spin_width.pack(side="left")
        self.label_width = ttk.Label(bar, text="caracteres a cada lado")
        self.label_width.pack(side="left", padx=(px(4), 0))
        Tooltip(self.spin_width, "Cuántos caracteres del texto se muestran "
                                 "a cada lado de la aparición.")

        bar2 = ttk.Frame(right)
        bar2.grid(row=1, column=0, sticky="ew", pady=(px(4), px(6)))
        for var, name, text in [
                (self.var_alpha, "alphabetical", "Orden alfabético"),
                (self.var_logical, "show_logical", "Página secuencial")]:
            check = ttk.Checkbutton(bar2, text=text, variable=var)
            check.pack(side="left", padx=(0, px(10)))
            Tooltip(check, TIPS[name])
        # Los botones, a la derecha de la misma franja
        self.btn_csv = ttk.Button(bar2, text="Exportar CSV…",
                                  command=self.save_csv)
        self.btn_csv.pack(side="right")
        self.btn_txt = ttk.Button(bar2, text="Guardar TXT…",
                                  command=self.save_txt)
        self.btn_txt.pack(side="right", padx=(0, px(6)))
        self.btn_copy = ttk.Button(bar2, text="Copiar", command=self.copy)
        self.btn_copy.pack(side="right", padx=(0, px(6)))
        Tooltip(self.btn_copy, "Copia el informe al portapapeles, tal como "
                               "se ve (sin las advertencias).")
        Tooltip(self.btn_txt, "Guarda la lista, en orden alfabético, en un "
                              "archivo de texto.")
        Tooltip(self.btn_csv, "Una fila por término y página, para una hoja "
                              "de cálculo.")

        # Las advertencias, en una franja que solo aparece si las hay
        self.notes = ttk.Frame(right, style="Note.TFrame", padding=px(8))
        self.notes.grid(row=2, column=0, sticky="ew", pady=(0, px(6)))
        self.notes.columnconfigure(0, weight=1)
        self.notes_label = ttk.Label(self.notes, style="Note.TLabel",
                                     justify="left")
        self.notes_label.grid(row=0, column=0, sticky="ew")
        # Wrap the notes to the width of the pane
        self.notes.bind("<Configure>", lambda e: self.notes_label.configure(
            wraplength=max(e.width - px(20), px(100))))
        self.notes.grid_remove()

        box = ScrolledText(right, wrap="word", state="disabled",
                           font="TkFixedFont", padx=px(6), pady=px(6),
                           cursor="arrow")
        box.grid(row=3, column=0, sticky="nsew")
        self.results = box.text
        self.results.tag_configure("term", font=self.font_fixed_bold)
        self.results.tag_configure("missing", foreground=MUTED)
        self.results.tag_configure("snippet", foreground=MUTED)
        self.results.tag_configure("match", background=MATCH_BG,
                                   foreground="black")
        self.results.tag_configure("legend", foreground=MUTED)
        self.results.tag_configure("placeholder", foreground=MUTED,
                                   font="TkDefaultFont")

        # El resumen, debajo, con todo el ancho para él
        self.label_summary = ttk.Label(right, textvariable=self.var_summary)
        self.label_summary.grid(row=4, column=0, sticky="w",
                                pady=(px(6), px(4)))
        self._update_width_state()
        self._update_result_buttons()

    def _bindings(self) -> None:
        mod = "Command" if sys.platform == "darwin" else "Control"
        shortcuts = {
            f"<{mod}-o>": self.choose_pdf,
            f"<{mod}-l>": self.load_terms,
            f"<{mod}-s>": self.save_txt,
            f"<{mod}-S>": self.save_csv,
            f"<{mod}-C>": self.copy,
            f"<{mod}-q>": self.quit,
            f"<{mod}-Return>": self.search,
            f"<{mod}-KP_Enter>": self.search,
            "<F1>": self.show_help,
            "<F5>": self.search,
            "<Escape>": self.cancel,
        }
        def handler_for(action):
            def handler(_event=None) -> str:
                action()
                # "break": the key goes no further. The terms box needs
                # it, as Tk's Text binds Ctrl+O (a new line) and Ctrl+Enter
                return "break"
            return handler

        for seq, action in shortcuts.items():
            handler = handler_for(action)
            self.root.bind_all(seq, handler)
            self.terms.bind(seq, handler)
        self.entry_path.bind("<Return>", lambda e: self._path_entered())
        self.entry_path.bind("<FocusOut>", lambda e: self._path_entered())
        self.terms.bind("<<Modified>>", self._terms_modified)

    # -- the PDF --------------------------------------------------------------

    def choose_pdf(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Abrir un PDF",
            initialdir=self.settings.last_dir or None,
            filetypes=[("Archivos PDF", "*.pdf *.PDF"), ("Todos", "*")])
        if path:
            self.set_pdf(path)

    def set_pdf(self, path: str) -> None:
        """Toma un PDF nuevo: lo muestra y pide sus páginas y rótulos."""
        self.var_path.set(path)
        self.settings.last_dir = str(Path(path).parent)
        self._path_entered()

    def _path_entered(self) -> None:
        path = self.var_path.get().strip()
        if not path or path == self._info_path:
            return
        self._info_path = path
        name = Path(path).name
        self.root.title(f"{name} — pdf-word-finder")
        self.label_info.configure(style="Muted.TLabel")
        self.var_info.set("Leyendo el PDF…")
        self.worker.start_info(path)
        # Los resultados de otro PDF ya no valen
        if self.result is not None:
            self._mark_stale("El PDF cambió desde la última búsqueda.")

    def _show_info(self, info: Info) -> None:
        # Una respuesta tardía, de un archivo que ya no está elegido
        if info.path != self._info_path:
            return
        if info.error:
            self.label_info.configure(style="Error.TLabel")
            self.var_info.set(info.error[0].upper() + info.error[1:])
            return
        pages = f"{info.pages} {plural(info.pages, 'página', 'páginas')}"
        if info.has_labels:
            text = f"{pages} · numeración impresa: " \
                   f"{describe_labels(list(info.labels))}"
        else:
            text = f"{pages} · sin numeración impresa (árbol /PageLabels): " \
                   f"se usa la secuencial"
        self.label_info.configure(style="Muted.TLabel")
        self.var_info.set(text)

    # -- terms ----------------------------------------------------------------

    def term_list(self) -> list[str]:
        return read_terms(self.terms.get("1.0", "end").splitlines())

    def set_terms(self, text: str) -> None:
        self.terms.delete("1.0", "end")
        self.terms.insert("1.0", text)
        self._terms_modified()

    def _terms_modified(self, _event=None) -> None:
        # <<Modified>> fires once until the flag is reset
        self.terms.edit_modified(False)
        n = len(self.term_list())
        self.var_count.set("ningún término" if n == 0 else
                           f"{n} {plural(n, 'término', 'términos')}")
        if self.result is not None:
            self._mark_stale("Los términos cambiaron desde la última "
                             "búsqueda.")

    def load_terms(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root, title="Cargar una lista de términos",
            initialdir=self.settings.last_dir or None,
            filetypes=[("Texto", "*.txt"), ("Todos", "*")])
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            messagebox.showerror("No se pudo leer la lista",
                                 f"{path}\n\n{exc}", parent=self.root)
            return
        # Se añaden después de lo que ya hay
        current = self.terms.get("1.0", "end").strip()
        self.terms.insert("end", ("\n" if current else "") + content)
        self._terms_modified()
        n = len(read_terms(content.splitlines()))
        self.var_status.set(f"Lista cargada: {n} "
                            f"{plural(n, 'término', 'términos')} de "
                            f"{Path(path).name}.")

    def clear_terms(self) -> None:
        self.set_terms("")
        self.terms.focus_set()

    def clear_all(self) -> None:
        self.cancel()
        self.set_terms("")
        self.result = self.result_options = None
        self._set_notes([])
        self.var_summary.set("")
        self._show_placeholder()
        self._update_result_buttons()
        self.var_status.set("Listo.")

    # -- options --------------------------------------------------------------

    def options(self) -> Options:
        """Las opciones de búsqueda tal como están en la ventana.

        Siempre se piden los fragmentos de contexto: así pasar al informe
        con contexto no obliga a buscar de nuevo.
        """
        v = {name: var.get() for name, var in self.search_vars.items()}
        return Options(regex=v["regex"], regex_word=v["regex_word"],
                       substring=v["substring"],
                       case_sensitive=v["case_sensitive"],
                       ignore_accents=v["ignore_accents"],
                       dehyphenate=v["dehyphenate"],
                       context_width=self.context_width())

    def context_width(self) -> int:
        try:
            value = int(self.var_width.get())
        except ValueError:
            # Mientras se escribe, el cuadro puede quedar vacío
            return self.settings.context_width
        return min(300, max(10, value))

    def _search_options_changed(self) -> None:
        # Solo vale la pena volver a buscar si ya hay un resultado
        if self.result is not None:
            self._schedule_search()

    def _report_options_changed(self) -> None:
        self._update_width_state()
        self.render()

    def _width_changed(self) -> None:
        if self.result is not None and self.var_format.get() == "context":
            self._schedule_search()

    def _update_width_state(self) -> None:
        on = self.var_format.get() == "context"
        self.spin_width.state(["!disabled"] if on else ["disabled"])
        self.label_width.state(["!disabled"] if on else ["disabled"])

    def _schedule_search(self) -> None:
        """Busca de nuevo dentro de un momento, para no hacerlo una vez por
        cada tecla o cada clic seguido."""
        if self._pending is not None:
            self.root.after_cancel(self._pending)
        self._pending = self.root.after(350, self._run_pending)

    def _run_pending(self) -> None:
        self._pending = None
        if self.worker.busy:
            # Se intenta de nuevo cuando termine la búsqueda en curso
            self._schedule_search()
            return
        self.search(quiet=True)

    # -- searching ------------------------------------------------------------

    def search(self, quiet: bool = False) -> None:
        """Empieza la búsqueda. Si falta algo, lo dice en la barra de estado
        y lleva el foco adonde hay que completarlo."""
        if self.worker.busy:
            return
        path = self.var_path.get().strip()
        if not path:
            if not quiet:
                self._complain("Elija primero un PDF.", self.entry_path)
            return
        terms = self.term_list()
        if not terms:
            if not quiet:
                self._complain("Escriba al menos un término.", self.terms)
            return
        self._path_entered()
        opts = self.options()
        if not self.worker.start_search(path, terms, opts):
            return
        self.btn_search.state(["disabled"])
        self.btn_cancel.state(["!disabled"])
        self.var_status.set("Buscando…")
        # Sin longitud conocida hasta leer la primera página
        self.progress.configure(mode="indeterminate")
        self.progress.grid()
        self.progress.start(15)

    def cancel(self) -> None:
        if self.worker.busy:
            self.worker.cancel()
            self.var_status.set("Cancelando…")

    def _complain(self, message: str, widget: tk.Widget) -> None:
        self.root.bell()
        self.var_status.set(message)
        widget.focus_set()

    def _poll(self) -> None:
        """Recoge los mensajes del hilo de trabajo (cada 50 ms)."""
        try:
            while True:
                self._handle(self.worker.messages.get_nowait())
        except queue.Empty:
            pass
        self._poll_id = self.root.after(50, self._poll)

    def _handle(self, message) -> None:
        match message:
            case Progress(done, total):
                if str(self.progress.cget("mode")) != "determinate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate",
                                            maximum=total)
                self.progress.configure(value=done)
                self.var_status.set(f"Leyendo la página {done} de {total}…")
            case Done(result, options):
                self._search_ended()
                self.result, self.result_options = result, options
                self.render()
                self.var_status.set("Búsqueda terminada.")
            case Failed(text):
                self._search_ended()
                self.var_status.set("No se pudo buscar.")
                messagebox.showerror("pdf-word-finder",
                                     text[0].upper() + text[1:],
                                     parent=self.root)
            case Stopped():
                self._search_ended()
                self.var_status.set("Búsqueda cancelada.")
            case Info():
                self._show_info(message)

    def _search_ended(self) -> None:
        self.progress.stop()
        self.progress.grid_remove()
        self.btn_search.state(["!disabled"])
        self.btn_cancel.state(["disabled"])

    # -- results --------------------------------------------------------------

    def report_settings(self) -> dict:
        fmt = self.var_format.get()
        return {"show_logical": self.var_logical.get(),
                "detailed": fmt != "list",
                "alphabetical": self.var_alpha.get(),
                "context": fmt == "context"}

    def render(self) -> None:
        """Dibuja el último resultado con las opciones de informe actuales."""
        if self.result is None:
            return
        rs = self.report_settings()
        lines = report_lines(self.result, **rs)
        self._set_notes(report_notes(self.result, detailed=rs["detailed"]))
        self._write_lines(lines)
        self._update_summary()
        self._update_result_buttons()

    def _write_lines(self, lines: list[Line]) -> None:
        t = self.results
        t.configure(state="normal")
        t.delete("1.0", "end")
        patterns = self._patterns()
        for i, line in enumerate(lines):
            start = t.index("end-1c")
            t.insert("end", line.text, (line.kind,))
            # The term itself, in bold
            if line.head:
                t.tag_add("term", start, f"{start}+{line.head}c")
            # Las coincidencias, resaltadas dentro de los fragmentos
            if line.kind == "snippet" and line.term in patterns:
                for m in patterns[line.term].finditer(line.text):
                    t.tag_add("match", f"{start}+{m.start()}c",
                              f"{start}+{m.end()}c")
            if i < len(lines) - 1:
                t.insert("end", "\n")
        if not lines:
            t.insert("end", "Ningún término aparece en el PDF.",
                     ("placeholder",))
        t.configure(state="disabled")

    def _patterns(self) -> dict:
        """Los patrones de la última búsqueda, para resaltar en el
        contexto."""
        if self.result is None or self.result_options is None:
            return {}
        o = self.result_options
        patterns = {}
        for term in self.result.terms:
            try:
                patterns[term] = build_pattern(
                    term, as_regex=o.regex, substring=o.substring,
                    case_sensitive=o.case_sensitive,
                    ignore_accents=o.ignore_accents,
                    regex_word=o.regex_word)
            except PatternError:
                # Cannot happen after a good search; nothing to highlight
                pass
        return patterns

    def _show_placeholder(self) -> None:
        t = self.results
        t.configure(state="normal")
        t.delete("1.0", "end")
        t.insert("1.0", PLACEHOLDER, ("placeholder",))
        t.configure(state="disabled")

    def _set_notes(self, notes: list[str]) -> None:
        if notes:
            # “nota: …” → “Nota: …”, as a sentence
            self.notes_label.configure(text="\n".join(
                n[0].upper() + n[1:] for n in notes))
            self.notes.grid()
        else:
            self.notes.grid_remove()

    def _update_summary(self) -> None:
        r = self.result
        if r is None:
            self.var_summary.set("")
            return
        self.label_summary.configure(style="TLabel")
        total, pages = r.total(), r.pages_with_hits()
        found = sum(1 for t in r.terms if r.hits.get(t))
        self.var_summary.set(
            f"{total} {plural(total, 'aparición', 'apariciones')} en "
            f"{pages} de {r.total_pages} "
            f"{plural(r.total_pages, 'página', 'páginas')} · "
            f"{found} de {len(r.terms)} "
            f"{plural(len(r.terms), 'término', 'términos')} "
            f"{plural(found, 'encontrado', 'encontrados')}")

    def _mark_stale(self, why: str) -> None:
        self.label_summary.configure(style="Error.TLabel")
        self.var_summary.set(f"{why} Pulse Buscar para actualizar.")

    def _update_result_buttons(self) -> None:
        has = self.result is not None and self.result.total() > 0
        for b in (self.btn_txt, self.btn_csv):
            b.state(["!disabled"] if has else ["disabled"])
        self.btn_copy.state(["!disabled"] if self.result is not None
                            else ["disabled"])
        state = "normal" if has else "disabled"
        # Entries 3 and 4 of the File menu: TXT and CSV
        self.menu_file.entryconfigure(3, state=state)
        self.menu_file.entryconfigure(4, state=state)

    def report_text(self) -> str:
        """El informe como texto, tal como se ve (y como lo imprime la
        consola)."""
        if self.result is None:
            return ""
        lines = report_lines(self.result, **self.report_settings())
        return "\n".join(line.text for line in lines)

    def copy(self) -> None:
        text = self.report_text()
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.var_status.set("Informe copiado al portapapeles.")

    def _default_name(self, suffix: str) -> str:
        stem = Path(self.var_path.get().strip()).stem or "resultados"
        return f"{stem}-indice{suffix}"

    def save_txt(self) -> None:
        if self.result is None or not self.result.total():
            return
        from ..report import write_txt
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Guardar la lista alfabetizada",
            initialdir=self.settings.last_dir or None,
            initialfile=self._default_name(".txt"),
            defaultextension=".txt",
            filetypes=[("Texto", "*.txt"), ("Todos", "*")])
        if not path:
            return
        try:
            n = write_txt(path, self.result, self.var_logical.get())
        except OSError as exc:
            messagebox.showerror("No se pudo guardar", f"{path}\n\n{exc}",
                                 parent=self.root)
            return
        self.var_status.set(f"Lista de {n} "
                            f"{plural(n, 'entrada', 'entradas')} guardada "
                            f"en {path}.")

    def save_csv(self) -> None:
        if self.result is None or not self.result.total():
            return
        from ..report import write_csv
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Exportar los resultados",
            initialdir=self.settings.last_dir or None,
            initialfile=self._default_name(".csv"),
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv"), ("Todos", "*")])
        if not path:
            return
        try:
            write_csv(path, self.result)
        except OSError as exc:
            messagebox.showerror("No se pudo exportar", f"{path}\n\n{exc}",
                                 parent=self.root)
            return
        self.var_status.set(f"Resultados exportados a {path}.")

    # -- dialogs --------------------------------------------------------------

    def _dialog(self, title: str) -> tuple[tk.Toplevel, ttk.Frame]:
        """Una ventana secundaria, modal y centrada sobre la principal."""
        win = tk.Toplevel(self.root)
        win.title(title)
        win.transient(self.root)
        win.resizable(False, False)
        frame = ttk.Frame(win, padding=self.px(18))
        frame.pack(fill="both", expand=True)
        win.bind("<Escape>", lambda e: win.destroy())
        return win, frame

    def _center(self, win: tk.Toplevel) -> None:
        win.update_idletasks()
        r = self.root
        x = r.winfo_rootx() + (r.winfo_width() - win.winfo_width()) // 2
        y = r.winfo_rooty() + (r.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        try:
            win.grab_set()
        except tk.TclError:
            # Not viewable yet on some window managers
            pass

    def show_help(self) -> None:
        win, frame = self._dialog("Cómo escribir los términos")
        ttk.Label(frame, text="Cómo escribir los términos",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text=TERMS_HELP, justify="left",
                  wraplength=self.px(480)).pack(anchor="w",
                                                pady=(self.px(8), 0))
        close = ttk.Button(frame, text="Cerrar", command=win.destroy)
        close.pack(anchor="e", pady=(self.px(14), 0))
        close.focus_set()
        self._center(win)

    def show_about(self) -> None:
        px = self.px
        win, frame = self._dialog("Acerca de pdf-word-finder")
        ttk.Label(frame, text="pdf-word-finder",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(frame, text=f"Versión {__version__}",
                  style="Muted.TLabel").pack(anchor="w", pady=(px(2), px(10)))
        ttk.Label(
            frame, justify="left", wraplength=px(440),
            text="Busca palabras, frases o expresiones regulares en un PDF e "
                 "informa en qué páginas aparecen, con el número impreso en "
                 "la página y no su posición en el archivo.\n\n"
                 f"{__copyright__}\n"
                 f"Licencia {__license__}: puede usarse, modificarse y "
                 "distribuirse libremente, siempre que las versiones que se "
                 "distribuyan conserven esta misma licencia y vayan "
                 "acompañadas de su código fuente. Se entrega sin garantía "
                 "de ninguna clase.").pack(anchor="w")
        ttk.Separator(frame).pack(fill="x", pady=px(12))
        ttk.Label(frame, text="Datos técnicos",
                  font=self.font_bold).pack(anchor="w")
        data = technical_data()
        ttk.Label(frame, text=data, justify="left",
                  font="TkFixedFont").pack(anchor="w", pady=(px(4), 0))
        buttons = ttk.Frame(frame)
        buttons.pack(anchor="e", pady=(px(16), 0))

        def copy_data() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(data)
            self.var_status.set("Datos técnicos copiados al portapapeles.")

        ttk.Button(buttons, text="Copiar los datos técnicos",
                   command=copy_data).pack(side="left", padx=(0, px(6)))
        close = ttk.Button(buttons, text="Cerrar", command=win.destroy)
        close.pack(side="left")
        close.focus_set()
        self._center(win)

    # -- closing --------------------------------------------------------------

    def current_settings(self) -> settings_mod.Settings:
        """Los ajustes tal como están ahora en la ventana."""
        s = self.settings
        for name, var in self.search_vars.items():
            setattr(s, name, var.get())
        s.report_format = self.var_format.get()
        s.alphabetical = self.var_alpha.get()
        s.show_logical = self.var_logical.get()
        s.context_width = self.context_width()
        # Only the size: the window manager decides where it goes
        s.geometry = f"{self.root.winfo_width()}x{self.root.winfo_height()}"
        return s.cleaned()

    def quit(self) -> None:
        self.worker.cancel()
        # Nothing may run on a destroyed window
        for after_id in (self._pending, self._poll_id):
            if after_id is not None:
                self.root.after_cancel(after_id)
        settings_mod.save(self.current_settings(), self.settings_file)
        self.root.destroy()


def build_parser() -> argparse.ArgumentParser:
    from .. import _argparse_es  # noqa: F401  (mensajes en español)
    ap = argparse.ArgumentParser(
        prog="pdf-word-finder-gui",
        description="La ventana de pdf-word-finder.")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {__version__}")
    ap.add_argument("pdf", nargs="?", help="el PDF que se abre al empezar")
    ap.add_argument("--words-file", metavar="ARCHIVO",
                    help="una lista de términos que se carga al empezar")
    return ap


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    # La clase de la ventana: así el escritorio la junta con su entrada
    # del menú
    root = tk.Tk(className="pdf-word-finder")
    # A Tk without Xft (the one in uv's Python, say) has no scalable fonts:
    # on a HiDPI screen the text comes out tiny
    if not scalable_fonts(root):
        print("pdf-word-finder: this Tk has no scalable fonts (it was built "
              "without Xft), so the text may look tiny on a HiDPI screen; "
              "run it with the system's Python (python3-tkinter).",
              file=sys.stderr)
    window = Window(root, settings_mod.load())
    if args.pdf:
        window.set_pdf(os.path.abspath(args.pdf))
    if args.words_file:
        try:
            window.set_terms(Path(args.words_file).read_text(
                encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            window.var_status.set(f"No se pudo leer la lista: {exc}")
    window.terms.focus_set()
    root.mainloop()
