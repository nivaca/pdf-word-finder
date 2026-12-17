"""Pantallas de alta resolución (HiDPI).

En una pantalla de 192 dpi (escala 2) la ventana debe verse igual que en
una de 96, solo que el doble de grande. Hacen falta dos cosas:

  - los tamaños en píxeles (márgenes, mínimos de la ventana, anchos de
    ajuste del texto) se multiplican por la escala de la pantalla; para eso
    está px();
  - las fuentes. Tk las mide en puntos y ya las escala, pero si fontconfig
    fija otra dpi para todas las fuentes (dpi=96 en un fonts.conf, por
    ejemplo), Xft las dibuja a esa dpi y salen a la mitad. font_factor()
    pregunta a fontconfig cuál dpi usará, y fit_fonts() compensa.

Las funciones vienen de py-lockkeyboard, del mismo autor y bajo la misma
licencia.
"""

import ctypes
import ctypes.util


def screen_scale(root) -> float:
    """Cuántas veces mayor que una pantalla de 96 dpi es esta (2 en una de
    192 dpi). Tk ya lo sabe por Xft.dpi o por el tamaño de la pantalla."""
    try:
        # tk scaling: pixels per point (1/72 inch)
        dpi = float(root.tk.call("tk", "scaling")) * 72
    except Exception:
        return 1.0
    # Nunca menos que 1: en una pantalla corriente, los tamaños de siempre
    return max(1.0, dpi / 96.0)


def fontconfig_dpi(dpi: float, family: str = "sans") -> float | None:
    """The dpi fontconfig gives a font when Tk offers DPI, or None if
    fontconfig can't be asked (Windows, macOS, or no library)."""
    name = ctypes.util.find_library("fontconfig")
    if not name:
        return None
    try:
        fc = ctypes.CDLL(name)
        fc.FcNameParse.restype = ctypes.c_void_p
        fc.FcNameParse.argtypes = [ctypes.c_char_p]
        fc.FcConfigSubstitute.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_int]
        fc.FcPatternGetDouble.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                          ctypes.c_int,
                                          ctypes.POINTER(ctypes.c_double)]
        fc.FcPatternDestroy.argtypes = [ctypes.c_void_p]
    except (OSError, AttributeError):
        return None
    # El mismo patrón que arma Xft: familia, tamaño en puntos y la dpi de Tk
    spec = f"{family.replace(':', ' ')}:size=12:dpi={dpi:g}"
    pattern = fc.FcNameParse(spec.encode())
    if not pattern:
        return None
    try:
        # FcMatchPattern = 0: the rules applied before the font is chosen
        if not fc.FcConfigSubstitute(None, pattern, 0):
            return None
        value = ctypes.c_double()
        # FcResultMatch = 0
        if fc.FcPatternGetDouble(pattern, b"dpi", 0,
                                 ctypes.byref(value)) != 0:
            return None
        return value.value if value.value > 0 else None
    finally:
        fc.FcPatternDestroy(pattern)


def font_factor(root) -> float:
    """Por cuánto multiplicar los tamaños de las fuentes para que salgan al
    tamaño que Tk espera: 2 si fontconfig fija 96 dpi en una pantalla de
    192."""
    from tkinter import font

    try:
        dpi = float(root.tk.call("tk", "scaling")) * 72
        family = str(font.nametofont("TkDefaultFont", root=root)
                     .actual("family"))
    except Exception:
        return 1.0
    drawn = fontconfig_dpi(dpi, family)
    if not drawn:
        return 1.0
    factor = dpi / drawn
    # Rounding (Xvfb gives the screen in whole millimetres) does not count
    return 1.0 if abs(factor - 1) < 0.05 else factor


def fit_fonts(root, factor: float) -> None:
    """Multiplica por FACTOR el tamaño de las fuentes propias de Tk
    (TkDefaultFont, TkFixedFont y las demás)."""
    from tkinter import font

    if factor == 1.0:
        return
    for name in font.names(root):
        if not name.startswith("Tk"):
            continue
        f = font.nametofont(name, root=root)
        # Negative = pixels, positive = points: both are multiplied alike
        f.configure(size=round(int(f.cget("size")) * factor))


def scalable_fonts(root) -> bool:
    """Si este Tk dibuja fuentes escalables (Xft), y no solo las viejas
    fuentes de mapa de bits de X, que en HiDPI quedan diminutas."""
    from tkinter import font

    family = str(font.nametofont("TkDefaultFont", root=root)
                 .actual("family")).lower()
    # Without Xft, Tk falls back to the bitmap font "fixed"
    return family not in ("fixed", "misc fixed") and bool(
        font.families(root))
