import pytest

from pdf_word_finder import (Options, PdfError, extract_pages, read_terms,
                             search)


def pages_of(result, term):
    return [h.label for h in result.hits[term]]


def test_extract_labels(labelled_pdf):
    doc = extract_pages(labelled_pdf)
    assert doc.has_labels
    assert doc.labels == ["i", "ii", "1", "2", "3", "4", "5"]
    assert len(doc.texts) == 7


def test_extract_without_labels(plain_pdf):
    doc = extract_pages(plain_pdf)
    assert not doc.has_labels
    assert doc.labels == [str(i) for i in range(1, 8)]


def test_extract_missing_file(tmp_path):
    with pytest.raises(PdfError, match="no se encontró"):
        extract_pages(str(tmp_path / "nope.pdf"))


def test_extract_not_a_pdf(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_text("this is not a PDF")
    with pytest.raises(PdfError, match="no se pudo abrir"):
        extract_pages(str(bad))


def test_search_reports_printed_pages(labelled_pdf):
    r = search(extract_pages(labelled_pdf), ["amor", "Sharahzad"], Options())
    assert pages_of(r, "amor") == ["i", "1", "2"]
    assert pages_of(r, "Sharahzad") == ["ii", "1"]
    assert r.empty_pages == 1 and r.total_pages == 7


def test_search_dehyphenation(labelled_pdf):
    doc = extract_pages(labelled_pdf)
    assert pages_of(search(doc, ["virtus"], Options()), "virtus") == ["1", "5"]
    off = search(doc, ["virtus"], Options(dehyphenate=False))
    assert pages_of(off, "virtus") == ["5"]


def test_search_counts_and_context(labelled_pdf):
    r = search(extract_pages(labelled_pdf), ["re:virtu(s|tem|tis)"],
               Options(context_width=10))
    last = r.hits["re:virtu(s|tem|tis)"][-1]
    assert (last.logical, last.label, last.count) == (7, "5", 3)
    assert len(last.snippets) == 3
    assert last.snippets[0].startswith("Virtus")
    assert r.total() == 4 and r.pages_with_hits() == 2


def test_search_ignore_accents(labelled_pdf):
    r = search(extract_pages(labelled_pdf), ["ambito"],
               Options(ignore_accents=True))
    assert r.hits["ambito"][0].count == 2


def test_read_terms():
    lines = ["amor\n", "# comentario\n", "  virtus  # latín\n", "\n"]
    assert read_terms(lines) == ["amor", "virtus"]


def test_page_count_is_quick_and_right(labelled_pdf, plain_pdf):
    from pdf_word_finder import page_count

    assert page_count(labelled_pdf) == (
        7, ["i", "ii", "1", "2", "3", "4", "5"], True)
    n, _, has_labels = page_count(plain_pdf)
    assert (n, has_labels) == (7, False)


def test_extract_progress_and_cancel(labelled_pdf):
    seen = []
    extract_pages(labelled_pdf, lambda d, t: seen.append((d, t)))
    assert seen == [(i, 7) for i in range(1, 8)]

    class Stop(Exception):
        pass

    def stop_at_three(done, total):
        if done == 3:
            raise Stop

    # The progress function's exception comes out as it is
    with pytest.raises(Stop):
        extract_pages(labelled_pdf, stop_at_three)


@pytest.mark.parametrize("labels, summary", [
    (["i", "ii", "iii", "1", "2", "3"], "i–iii, 1–3"),
    (["C-1", "C-2", "1", "2"], "C-1, C-2, 1–2"),
    (["xii", "1", "2", "Lám. IV", "3", "4"], "xii, 1–2, Lám. IV, 3–4"),
    (["I", "II", "1", "1", "2"], "I–II, 1, 1–2"),
    ([], ""),
])
def test_describe_labels(labels, summary):
    from pdf_word_finder import describe_labels

    assert describe_labels(labels) == summary


def test_describe_labels_limit():
    from pdf_word_finder import describe_labels

    labels = ["A", "B", "C", "D"]
    assert describe_labels(labels, limit=2) == "A, B, y 2 tramos más"
