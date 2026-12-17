"""
La interfaz gráfica de pdf-word-finder (tkinter).

© Nicolás Vaughan 2026. Distribuido bajo la licencia GNU GPL, versión 3 o
posterior (véase LICENSE).

No duplica nada del programa de línea de comandos: la búsqueda, el informe y
la exportación son las mismas funciones del paquete. Se divide así:

    app        la ventana
    worker     la lectura y la búsqueda, en segundo plano
    settings   los ajustes que se recuerdan de una vez a otra
    hidpi      las pantallas de alta resolución
    widgets    la ayuda emergente y el cuadro de texto con barra

Se abre con la orden `pdf-word-finder-gui [PDF]` o, sin instalar el paquete,
con `python -m pdf_word_finder.gui` desde la carpeta src/.

Solo requiere tkinter, que viene con Python. En Linux, si falta:
    sudo apt install python3-tk      (Debian, Ubuntu)
    sudo dnf install python3-tkinter (Fedora)
"""

from .app import Window, main

__all__ = ["Window", "main"]
