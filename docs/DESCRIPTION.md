How pdf-word-finder was made
============================

pdf-word-finder searches a PDF for a list of words, phrases or regular
expressions and tells on which pages each one appears. What makes it
different from the search of a PDF viewer is the page number it gives: the
number printed on the page, taken from the `/PageLabels` tree of the file,
and not the position of the page inside the file. In an ordinary book the
two numbers differ (the front matter in Roman numerals, the body starting
again at 1), and only the printed one is useful to make an index or to find
a passage in the paper book. Nicolas Vaughan made it in August 2026, for
this kind of work: the indexes of names and terms of an edition. It has a
command line program and a small window. Here I explain how it was made,
in seven stages.

pdf-word-finder is free software, under the GNU General Public License,
version 3 or later. It reads the PDF with pypdf (BSD-3-Clause), which uses
cryptography (Apache-2.0 or BSD-3-Clause) for encrypted files; it runs on
Python (PSF License), and the window uses Tcl/Tk (TCL License). If PyMuPDF
(AGPL-3.0) is installed, the program uses it to extract the text, but it
never goes inside the packages. The executables are made with PyInstaller
(GPL-2.0-or-later, with an exception for its bootloader).
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) lists all the software
it uses, with versions and licenses.

Nicolas Vaughan is Associate Professor of Literature at the School of Arts
and Humanities of the Universidad de los Andes, Bogotá, Colombia.

1. A first version
------------------

The first version (1.1, 18 August 2026) was one script for the command
line and a second one for the window. The main problem was the page
numbers. pypdf gives the labels of the pages, but when the file has no
`/PageLabels` tree it invents "1, 2, 3...", and these look exactly like
real labels. So the program looks in the catalogue of the PDF to know if
the tree exists, and when it does not, it says so in a note, instead of
pretending. With `--show-logical` it adds the position in the file, in
brackets, which is useful to check a label that seems wrong.

The text of a PDF needs some cleaning before searching. Ligatures are
undone (NFKC normalization), words divided by a hyphen at the end of a
line are joined again, and a phrase can be split between two lines. Whole
words are found with lookarounds and not with `\b`, which fails next to an
apostrophe or a hyphen. Terms can be regular expressions, all of them with
`--regex` or one by one with the prefix `re:`.

The output has the form of an index: one line for each term, with its
pages separated by commas. Notes and terms not found go to the error
output, so that the standard output, redirected to a file, is a clean
index. `--detailed` gives instead the count of each term and one page for
each line, where the fragments of context fit. The messages of `argparse`
were translated to Spanish by replacing its `gettext` functions with a
small table, so no catalogue files are needed.

2. A better window, and executables
-----------------------------------

Version 1.2 added the alphabetical order (`--sort`), with the Spanish
alphabet: accents and capitals do not count, but ñ goes after n. The list
can be saved as a text file (`--txt`). The window got an About box, with
the versions of Python, Tcl/Tk, pypdf and PyMuPDF. This is not decoration:
when somebody says that the program does not find a word that is there,
the first question is which library extracted the text. The search runs in
a separate thread, so the window does not freeze with a long book, and the
extracted text stays in memory for the next search. PyMuPDF is imported as
`pymupdf`, because the old name `fitz` prints a warning in the standard
output, which would go inside a redirected index.

To give the program to people without Python I made executables with
PyInstaller. This needed one change of names: the scripts had hyphens,
and a file with a hyphen in its name cannot be imported. With underscores
the window imports the command line program in the normal way, and
PyInstaller finds it, and pypdf with it, without any declaration by hand.
The executables are a folder and not one single file. One file unpacks
itself in a temporary folder every time it runs (on my machine it started
in 264 ms, against 79 ms for the folder), and some antivirus programs
treat this as suspicious. A GitHub workflow built the packages for
Windows, macOS and Linux.

3. Colleagues on Windows
------------------------

The executables had a problem on Windows: Defender blocked them often,
with a message ("Windows cannot access the specified file") that looks
like a problem of permissions. The answer was not to send an executable.
`pdf-word-finder.bat` (versions 1.2 to 1.23) is a launcher that installs
Python with winget, or from the Store, if it is missing, installs pypdf,
and opens the window. It asks before installing Python, but not before
installing pypdf.

Windows gave some surprises. Windows 11 has a fake `python`, an empty file
that only opens the Store, so `where python` finds it; the launcher tests
Python by running it. winget has one identifier for each series of Python
(`Python.Python.3.14`, `3.15`...) and none for "the newest", so the
launcher tries them from the highest down. A console window does not see a
Python installed after it opened, so the launcher looks for it in the
folders where it is usually installed, and goes on. The file has no
accents, because the console does not use UTF-8, and it has CRLF line
endings.

4. One version number
---------------------

Up to 1.23 the version was written in several places, and they did not
always agree. In 1.4 it has only one place, `__version__`, and the window
and the PyInstaller recipe read it from there. The GitHub workflow was
taken out of the repository; since then each package is built on its own
system.

5. License and documentation
----------------------------

In October and November 2026 (version 1.5) the license changed from MIT
to the GNU GPL, version 3 or later. The README, which is in Spanish, got an
English translation, and the project got changelogs in both languages.
`crear-acceso-directo.bat` puts a shortcut in the Windows Start menu, which
runs `pythonw.exe` directly: no console window stays behind, and Windows
does not block it as a downloaded `.bat`. `subir_version.py` changes the
version in all the places of the READMEs and checks that they agree with
the program. The list of the open-source software in the packages, with
their licenses, was taken from the package actually built, not from
memory, because the libraries inside depend on the system where it is
built.

6. A package
------------

Version 1.6 (21 November 2026) reorganized the code. The two scripts
became the package `src/pdf_word_finder/`, with one module for each task:
`extraction` opens the PDF, `text` normalizes the text and gives the
alphabetical order, `patterns` makes the regular expressions, `search`
does the search, `report` makes the report and the exports, and `cli` and
`gui` are the two interfaces. Before, the window had its own copy of the
search loop and of the CSV export; now both interfaces call the same
functions. The functions raised `SystemExit` when a PDF could not be
opened, and the window had to catch it so as not to close; now they raise
their own exceptions, and each interface shows them in its own way.

A `pyproject.toml` makes it installable, with the commands
`pdf-word-finder` and `pdf-word-finder-gui`. The program needs Python 3.14
or later, and with an older one it says so in one line, instead of failing
with a syntax error. The Windows launchers moved to `windows/`, and treat
an older Python as no Python. The PyInstaller recipe moved to
`packaging/`, with two small files to start the executables, because a
module of a package cannot run alone. The recipe had never been in the
repository: the `.gitignore` excluded all `.spec` files. A new script,
`scripts/construir.py`, builds the executables and packs them with the
license and the documentation.

7. A new window
---------------

The window of 1.6 still had the shape of the first version: one column of
controls, a button to search, and the report in a box. Each change of
option meant a new search, and nothing said what the PDF was like until the
search was over. For version 1.7 (17 December 2026) I rewrote it, as a
subpackage, `src/pdf_word_finder/gui/`, of five modules.

The window now has two panes. On the left are the PDF, the terms and the
search options; on the right, the report options over the results. These
two kinds of option work differently, and this was the main decision. A
report option (list, detailed, with context, alphabetical order, the
sequential page) does not search again: the window keeps the last result
and composes the report anew, at once. A search option does search again,
by itself, a moment after the change. It does not read the PDF again,
because the extracted text stays in memory with the modification time of
the file. For the same reason the window always asks for the context
snippets: going to the report with context costs nothing.

To make this possible, `report.py` gives the report as typed lines (a
heading, a page, a snippet, a term without hits), and the window only
gives them a style: the term in bold, each hit highlighted inside its
snippet, the warnings in a yellow band apart. The text is the same as in
the console, which the tests compare. The search runs in a thread that
reports each page read; the window shows a progress bar, and “Cancelar”
sets a signal that the thread checks after each page. As soon as a PDF is
chosen, a second thread reads only its page count and its labels, so the
window can say, before any search, “7 páginas · numeración impresa: i–ii,
1–5”. This was the question I always had before searching a new PDF.

There are menus and keyboard shortcuts, help texts on the options, a page
that explains how to write the terms (F1), and the window remembers its
options, its size and the last folder in a small JSON file. A missing PDF
or missing terms are told in the status bar, not in a dialog.

The other half of the work was the HiDPI screen of my laptop, with a scale
of 2. All the sizes in pixels are now multiplied by the scale of the
screen. The fonts were a harder problem: my `fonts.conf` fixes the dpi at
96, and with it Tk 9 draws the text at half its size. The window asks
fontconfig, through ctypes, at what dpi it draws, and corrects the fonts by
the difference; this method comes from another program of mine,
py-lockkeyboard. The Python that `uv` downloads has a Tk without Xft, with
tiny bitmap fonts, so `pyproject.toml` now asks `uv` for the system's
Python, and the window warns when it gets such a Tk. I also replaced the
Spanish angle quotes of the messages and of the reports by “ ”.

Version 1.7 was also the first signed release: the tag, the ZIP and the
list of its checksums carry my signature, and the public key goes with
them. It was also the first one kept on Zenodo, with the source and the
same signed files, under the DOI 10.5281/zenodo.25329096, which always
leads to the newest version. The deposit took three attempts, because
Zenodo's servers failed in the middle of the upload; the files already
there were checked and kept, and only the missing ones were sent again.

Testing
-------

There are 102 tests (`tests/`, with pytest), which run with Python 3.14,
the oldest supported, and with Python 3.15; `scripts/test.py` runs each
file in a process of its own, all at once, in about seven seconds. They
make their own small PDFs, with and without a `/PageLabels` tree, so the
repository keeps no PDF. They check the normalization of the text and the
Spanish order, the patterns (whole words, phrases, regular expressions,
accents), the extraction of labels, the summary of the numbering, the
progress of the extraction and its cancellation, the errors of a missing or
broken file, the search, both reports and their typed lines, the TXT and CSV
exports, and the command line with its errors and its Spanish help. Others
check the search in the background (the cache, the progress, the
cancellation) and the settings file, also when it is damaged. The 21
tests of `tools/zenodo.py` sign with a key made for them and upload to a
fake Zenodo that runs in the test.

The window is tested on a virtual screen (Xvfb) of its own, so nothing
appears on the desktop. The tests use it as a person would: they choose a
PDF, write terms, search, change options, cancel, copy and save, and check
that the window shows the same report as the console. Two screens, of 96
and 192 dpi, check that the window, its buttons and its text are twice as
big on the second, and that they stay the same when fontconfig is set to
96 dpi. I also looked at screenshots of the window at 192 dpi.

Before the reorganization of 1.6, I saved the output of the old program
for 18 cases (options, formats, exports and errors) and compared it with
the new one: they differ only in the example of the help. The Linux
package was built and its window started. The Windows launchers were not
tested on Windows for this version. The program now has 35 files of code,
around 5,800 lines: 2,439 in the package, 875 in `tools/zenodo.py` and
1,567 in the tests.
