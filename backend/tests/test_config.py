"""設定固定讀取專案根目錄，測試僅使用暫存的假金鑰。"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import PROJECT_ROOT, Settings


def test_default_env_location_is_project_root() -> None:
    assert Settings.model_config["env_file"] == PROJECT_ROOT / ".env"


@pytest.mark.parametrize("start_directory", [".", "backend"])
def test_env_read_independent_of_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start_directory: str) -> None:
    (tmp_path / "backend").mkdir()
    (tmp_path / ".env").write_text("CLOTHSY_API_KEY=clothsy_dummy_test_only\nLIVE_CREDIT_HARD_CAP=4", encoding="utf-8")
    monkeypatch.setitem(Settings.model_config, "env_file", tmp_path / ".env")
    monkeypatch.delenv("CLOTHSY_API_KEY", raising=False)
    monkeypatch.delenv("LIVE_CREDIT_HARD_CAP", raising=False)
    monkeypatch.chdir(tmp_path / start_directory)
    settings = Settings()
    assert settings.clothsy_api_key is not None
    assert settings.clothsy_api_key.get_secret_value() == "clothsy_dummy_test_only"
    assert settings.live_credit_hard_cap == 4
    assert "clothsy_dummy_test_only" not in repr(settings)


def test_live_constraints_and_rooted_ledger() -> None:
    settings = Settings(_env_file=None, live_credit_db_path="data/test-live.db")
    assert settings.live_credit_db_path == str(PROJECT_ROOT / "data/test-live.db")
    assert settings.live_credit_hard_cap == 6
    with pytest.raises(ValidationError):
        Settings(_env_file=None, clothsy_timeout_seconds=69)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, clothsy_mode="live", clothsy_api_key="dummy", clothsy_poll_interval_seconds=1)


def test_space_host_and_samesite_none_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPACE_HOST", "shangyi7-thrifton.hf.space")
    settings = Settings(_env_file=None, session_cookie_secure=True, session_cookie_samesite="none")
    assert "https://shangyi7-thrifton.hf.space" in settings.cors_origins
    with pytest.raises(ValidationError):
        Settings(_env_file=None, session_cookie_secure=False, session_cookie_samesite="none")
