from pathlib import Path

from hme.login import native_login_ready


def test_readiness_requires_an_executable_packaged_helper(tmp_path: Path, monkeypatch):
    helper = tmp_path / "hme-login"
    monkeypatch.setattr("hme.login.native_helper_path", lambda: helper)
    monkeypatch.setattr("hme.login.sys.platform", "darwin")
    assert native_login_ready() is False
    helper.write_text("native helper")
    helper.chmod(0o644)
    assert native_login_ready() is False
    helper.chmod(0o755)
    assert native_login_ready() is True


def test_readiness_rejects_other_platforms(tmp_path: Path, monkeypatch):
    helper = tmp_path / "hme-login"
    helper.touch(mode=0o755)
    monkeypatch.setattr("hme.login.native_helper_path", lambda: helper)
    monkeypatch.setattr("hme.login.sys.platform", "linux")
    assert native_login_ready() is False
