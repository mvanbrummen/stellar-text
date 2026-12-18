"""Tests for session persistence (session.py).

Covers the hot-exit contract: atomic saves, failures that never take the
editor down, tolerant loads (a malformed file is simply "no session"), and
the STELLAR_SESSION_FILE override that keeps tests away from the real
session file.
"""

import json
import os

from session import SESSION_VERSION, SessionStore, default_session_path


def test_roundtrip(tmp_path):
    path = str(tmp_path / "session.json")
    store = SessionStore(path)
    state = {"tabs": [{"path": "/x/y.py", "content": "hi\n"}], "active": 0}
    assert store.save(state) is True
    loaded = store.load()
    assert loaded["tabs"] == state["tabs"]
    assert loaded["active"] == 0
    # The version is stamped in on save.
    assert loaded["version"] == SESSION_VERSION
    with open(path) as f:
        assert json.load(f) == loaded


def test_save_creates_missing_parent_directories(tmp_path):
    path = str(tmp_path / "deep" / "nested" / "session.json")
    assert SessionStore(path).save({"tabs": []}) is True
    assert os.path.exists(path)


def test_save_failure_is_not_fatal_and_leaves_no_temp_files(tmp_path):
    # A path that is an existing directory makes the atomic replace fail.
    target = tmp_path / "not-a-file"
    target.mkdir()
    store = SessionStore(str(target))
    assert store.save({"tabs": []}) is False
    # The failed save must not leave its temp file behind.
    assert os.listdir(tmp_path) == ["not-a-file"]


def test_load_returns_none_without_a_valid_session(tmp_path):
    path = tmp_path / "session.json"
    store = SessionStore(str(path))

    # No file at all.
    assert store.load() is None

    # Truncated / malformed JSON (what a crash mid-write could leave).
    path.write_text("{not json")
    assert store.load() is None

    # Wrong shape: not a dict, no "tabs" key, "tabs" not a list.
    path.write_text("[1, 2, 3]")
    assert store.load() is None
    path.write_text('{"version": 1}')
    assert store.load() is None
    path.write_text('{"version": 1, "tabs": {}}')
    assert store.load() is None


def test_clear(tmp_path):
    path = str(tmp_path / "session.json")
    store = SessionStore(path)
    store.save({"tabs": []})
    store.clear()
    assert not os.path.exists(path)
    # Clearing a session that does not exist is a no-op, not an error.
    store.clear()


def test_clear_failure_is_not_fatal(tmp_path):
    # unlink() on a directory fails; clear() must swallow it.
    SessionStore(str(tmp_path)).clear()


def test_default_session_path_override(monkeypatch, tmp_path):
    override = str(tmp_path / "custom-session.json")
    monkeypatch.setenv("STELLAR_SESSION_FILE", override)
    assert default_session_path() == override


def test_default_session_path_uses_xdg_data_home(monkeypatch, tmp_path):
    monkeypatch.delenv("STELLAR_SESSION_FILE", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert default_session_path() == os.path.join(
        str(tmp_path / "xdg"), "stellar-text", "session.json")


def test_default_session_path_falls_back_to_home(monkeypatch):
    monkeypatch.delenv("STELLAR_SESSION_FILE", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert default_session_path() == os.path.join(
        os.path.expanduser("~"), ".local", "share",
        "stellar-text", "session.json")