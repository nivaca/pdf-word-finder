"""Los ajustes de la ventana: dónde se guardan, y que un archivo dañado no
impida abrirla."""

import json

from pdf_word_finder.gui import settings as s


def test_round_trip(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    original = s.Settings(case_sensitive=True, report_format="context",
                          context_width=80, last_dir="/tmp/x",
                          geometry="900x600")
    assert s.save(original, path)
    assert s.load(path) == original
    # No temporary file is left behind
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]


def test_missing_or_damaged_file(tmp_path):
    assert s.load(tmp_path / "nope.json") == s.Settings()
    bad = tmp_path / "bad.json"
    bad.write_text("{ not json")
    assert s.load(bad) == s.Settings()
    bad.write_text("[1, 2]")
    assert s.load(bad) == s.Settings()


def test_wrong_values_fall_back(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "case_sensitive": "yes",       # no es un booleano
        "context_width": True,         # a bool is not a width
        "report_format": "weird",
        "regex": True,
        "unknown": 1,
    }))
    got = s.load(path)
    assert got.case_sensitive is False
    assert got.context_width == 60
    assert got.report_format == "list"
    assert got.regex is True


def test_width_is_clamped(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"context_width": 5000}))
    assert s.load(path).context_width == 300


def test_config_dir_follows_xdg(monkeypatch, tmp_path):
    monkeypatch.setattr(s.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert s.settings_path() == tmp_path / "pdf-word-finder" / "settings.json"


def test_save_failure_is_quiet(tmp_path):
    # A file where the folder should be: it cannot be written
    blocker = tmp_path / "file"
    blocker.write_text("")
    assert s.save(s.Settings(), blocker / "settings.json") is False
