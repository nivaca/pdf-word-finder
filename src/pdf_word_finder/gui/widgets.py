"""Controles pequeños que tkinter no trae: la ayuda emergente y un cuadro
de texto con su barra de desplazamiento."""

import tkinter as tk
from tkinter import ttk

from .hidpi import screen_scale


class Tooltip:
    """Una ayuda que aparece al dejar el puntero sobre un control.

    Sale después de una pausa corta y se va al mover el puntero fuera, al
    hacer clic o al pulsar una tecla.
    """

    DELAY_MS = 600

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self._after: str | None = None
        self._tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")
        widget.bind("<KeyPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        self._after = self.widget.after(self.DELAY_MS, self._show)

    def _cancel(self) -> None:
        if self._after is not None:
            self.widget.after_cancel(self._after)
            self._after = None

    def _show(self) -> None:
        self._after = None
        if self._tip is not None or not self.widget.winfo_viewable():
            return
        scale = screen_scale(self.widget)
        # Below the widget, a little to the right
        x = self.widget.winfo_rootx() + round(12 * scale)
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + \
            round(4 * scale)
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.wm_geometry(f"+{x}+{y}")
        ttk.Label(tip, text=self.text, style="Tooltip.TLabel",
                  justify="left", wraplength=round(320 * scale),
                  padding=(round(6 * scale), round(3 * scale))).pack()
        self._tip = tip

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


class ScrolledText(ttk.Frame):
    """Un tk.Text con barra de desplazamiento vertical (y horizontal, si
    no ajusta los renglones)."""

    def __init__(self, parent: tk.Widget, **text_options) -> None:
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.text = tk.Text(self, **text_options)
        self.text.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(self, orient="vertical",
                            command=self.text.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.text.configure(yscrollcommand=bar.set)
        # Sin ajuste de renglón, también barra horizontal
        if text_options.get("wrap") == "none":
            hbar = ttk.Scrollbar(self, orient="horizontal",
                                 command=self.text.xview)
            hbar.grid(row=1, column=0, sticky="ew")
            self.text.configure(xscrollcommand=hbar.set)
