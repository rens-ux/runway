import os

import pytest

from runway.config import load_dotenv_file, load_settings


def test_defaults():
    s = load_settings(env={})
    assert s.finish is True
    assert s.first_share_percent == 50
    assert s.max_steps == 4
    assert s.plan is True
    assert s.plan_percent == 15
    assert s.port == 8787


def test_invalid_plan_percent_is_rejected():
    with pytest.raises(ValueError, match="plan_percent"):
        load_settings(env={"RUNWAY_PLAN_PERCENT": "60"})


def test_yaml_file_then_env_overrides(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("max_steps: 3\nfinish: false\n", encoding="utf-8")
    s = load_settings(str(cfg), env={"RUNWAY_MAX_STEPS": "5", "RUNWAY_FINISH": "on"})
    assert s.max_steps == 5  # env beats file
    assert s.finish is True  # env beats file


def test_unknown_key_is_rejected(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("max_step: 3\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown setting"):
        load_settings(str(cfg), env={})


def test_old_reserve_setting_is_rejected(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("reserve_percent: 15\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown setting"):
        load_settings(str(cfg), env={})


def test_invalid_first_share_is_rejected():
    with pytest.raises(ValueError, match="first_share_percent"):
        load_settings(env={"RUNWAY_FIRST_SHARE_PERCENT": "95"})


def test_bad_boolean_is_rejected():
    with pytest.raises(ValueError, match="boolean"):
        load_settings(env={"RUNWAY_FINISH": "maybe"})


def test_dotenv_sets_missing_vars_and_keeps_existing(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nANTHROPIC_API_KEY='from-file'\nexport RUNWAY_TEST_KEEP=from-file\nBROKEN LINE\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("RUNWAY_TEST_KEEP", "from-shell")
    load_dotenv_file(env_file)
    assert os.environ["ANTHROPIC_API_KEY"] == "from-file"
    assert os.environ["RUNWAY_TEST_KEEP"] == "from-shell"  # shell wins
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
