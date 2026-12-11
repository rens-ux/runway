import pytest

from runway.config import load_settings


def test_defaults():
    s = load_settings(env={})
    assert s.reserve_percent == 15
    assert s.finish and s.compress
    assert s.port == 8787


def test_yaml_file_then_env_overrides(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("reserve_percent: 20\ncompress: false\n", encoding="utf-8")
    s = load_settings(str(cfg), env={"RUNWAY_RESERVE_PERCENT": "25", "RUNWAY_FINISH": "off"})
    assert s.reserve_percent == 25  # env beats file
    assert s.compress is False  # from file
    assert s.finish is False  # from env


def test_unknown_key_is_rejected(tmp_path):
    cfg = tmp_path / "runway.yaml"
    cfg.write_text("reserv_percent: 20\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown setting"):
        load_settings(str(cfg), env={})


def test_invalid_reserve_is_rejected():
    with pytest.raises(ValueError, match="reserve_percent"):
        load_settings(env={"RUNWAY_RESERVE_PERCENT": "95"})


def test_bad_boolean_is_rejected():
    with pytest.raises(ValueError, match="boolean"):
        load_settings(env={"RUNWAY_FINISH": "maybe"})
