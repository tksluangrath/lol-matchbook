"""_default_pgdata(): repo-relative in source mode, a stable per-user dir when frozen.

A PyInstaller build unpacks to a new temp dir each launch, so a file-relative pgdata would be lost.
"""
import sys

from app.db_migrate import _default_pgdata


def test_source_mode_is_repo_relative(monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    result = _default_pgdata()
    assert result.endswith(".pgdata")
    assert "Application Support" not in result


def test_frozen_macos_avoids_application_support_space(monkeypatch):
    # pgserver breaks on a space in the pgdata path, so no "Application Support".
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    result = _default_pgdata()
    assert " " not in result
    assert result.endswith(".lol-matchbook/pgdata")


def test_frozen_windows_uses_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    result = _default_pgdata()
    assert result == str(tmp_path / "lol-matchbook" / "pgdata")


def test_frozen_linux_uses_home_dotdir(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    result = _default_pgdata()
    assert " " not in result
    assert result.endswith(".lol-matchbook/pgdata")
