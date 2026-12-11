import pytest

from runway.config import load_settings


def test_defaults():
    s = load_settings(env={})
    assert s.reserve_percent == 15
    assert s.finish is True
    assert s.port == 8787


def test_yaml_file_then_env_overrides(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("reserve_percent: 20\nfinish: false\n", encoding="utf-8")
    s = load_settings(str(cfg), env={"RUNWAY_RESERVE_PERCENT": "25", "RUNWAY_FINISH": "on"})
    assert s.reserve_percent == 25  # env beats file
    assert s.finish is True  # env beats file


def test_unknown_key_is_rejected(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("reserv_percent: 20\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown setting"):
        load_settings(str(cfg), env={})


def test_invalid_reserve_is_rejected():
    with pytest.raises(ValueError, match="reserve_percent"):
        load_settings(env={"RUNWAY_RESERVE_PERCENT": "95"})


def test_dotenv_sets_missing_vars_and_keeps_existing(tmp_path, monkeypatch):
    from runway.config import load_dotenv_file

    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nANTHROPIC_API_KEY='from-file'\nexport RUNWAY_TEST_KEEP=from-file\nBROKEN LINE\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("RUNWAY_TEST_KEEP", "from-shell")
    load_dotenv_file(env_file)
    import os

    assert os.environ["ANTHROPIC_API_KEY"] == "from-file"
    assert os.environ["RUNWAY_TEST_KEEP"] == "from-shell"  # shell wins
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def test_bad_boolean_is_rejected():
    with pytest.raises(ValueError, match="boolean"):
        load_settings(env={"RUNWAY_FINISH": "maybe"})
