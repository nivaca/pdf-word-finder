"""El trabajo en segundo plano de la ventana, sin pantalla: la caché, el
progreso, la cancelación y los errores."""

import os
import time

import pytest

from pdf_word_finder import Options
from pdf_word_finder.gui import worker as w


def wait_for(worker: w.Worker, kinds, timeout=10.0):
    """Los mensajes del hilo hasta el primero de KINDS (incluido)."""
    seen = []
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            msg = worker.messages.get(timeout=0.05)
        except Exception:
            continue
        seen.append(msg)
        if isinstance(msg, kinds):
            return seen
    raise AssertionError(f"no message among {kinds}: {seen}")


def test_run_search_and_errors(labelled_pdf, tmp_path):
    r = w.run_search(labelled_pdf, ["amor"], Options())
    assert [h.label for h in r.hits["amor"]] == ["i", "1", "2"]
    with pytest.raises(w.SearchError, match="mal formada"):
        w.run_search(labelled_pdf, ["re:("], Options())
    with pytest.raises(w.PdfError, match="no se encontró"):
        w.run_search(str(tmp_path / "nope.pdf"), ["amor"], Options())


def test_cache_reuses_until_the_file_changes(labelled_pdf, tmp_path):
    import shutil

    pdf = tmp_path / "copia.pdf"
    shutil.copy(labelled_pdf, pdf)
    cache = w.DocumentCache()
    calls = []
    w.run_search(str(pdf), ["amor"], Options(), cache,
                 lambda d, t: calls.append(d))
    first = len(calls)
    assert first == 7
    # Same file: no page is read again
    w.run_search(str(pdf), ["virtus"], Options(), cache,
                 lambda d, t: calls.append(d))
    assert len(calls) == first
    # Otra fecha de modificación: se relee
    os.utime(pdf, (time.time() + 10, time.time() + 10))
    w.run_search(str(pdf), ["amor"], Options(), cache,
                 lambda d, t: calls.append(d))
    assert len(calls) == 2 * first


def test_worker_progress_and_done(labelled_pdf):
    worker = w.Worker()
    assert worker.start_search(labelled_pdf, ["amor"], Options())
    msgs = wait_for(worker, w.Done)
    progress = [m for m in msgs if isinstance(m, w.Progress)]
    assert [(p.done, p.total) for p in progress] == [(i, 7)
                                                    for i in range(1, 8)]
    done = msgs[-1]
    assert done.result.total() == 3 and done.options == Options()


def test_worker_cancel(labelled_pdf, monkeypatch):
    worker = w.Worker()
    real = worker._progress

    # Se cancela al leer la segunda página, como desde la ventana
    def progress(done, total):
        if done == 2:
            worker.cancel()
        real(done, total)

    monkeypatch.setattr(worker, "_progress", progress)
    assert worker.start_search(labelled_pdf, ["amor"], Options())
    msgs = wait_for(worker, (w.Stopped, w.Done))
    assert isinstance(msgs[-1], w.Stopped)
    assert [m.done for m in msgs if isinstance(m, w.Progress)] == [1]
    # Nothing half-read is kept in the cache
    assert worker.cache.get(labelled_pdf) is None


def test_worker_failure_and_info(labelled_pdf, tmp_path):
    worker = w.Worker()
    worker.start_search(labelled_pdf, ["re:("], Options())
    msg = wait_for(worker, w.Failed)[-1]
    assert "mal formada" in msg.message

    worker.start_info(labelled_pdf)
    info = wait_for(worker, w.Info)[-1]
    assert (info.pages, info.has_labels, info.error) == (7, True, "")
    assert info.labels[:3] == ("i", "ii", "1")

    worker.start_info(str(tmp_path / "nope.pdf"))
    info = wait_for(worker, w.Info)[-1]
    assert info.pages == 0 and "no se encontró" in info.error
