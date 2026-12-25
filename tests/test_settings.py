"""데이터 폴더(NEWSLETTER_DATA_DIR)·운영 설정 파일(NEWSLETTER_CONFIG_OVERRIDE)과 설정 덮어쓰기 시험."""
import logging
from pathlib import Path

import pytest
import yaml

from src import settings as S

ROOT = Path(__file__).parent.parent
DEFAULT = "lookback_hours: 24\nkeywords:\n  defense: [국방부]\ncoverage_audit:\n  enabled: true\n"


def program(tmp_path: Path) -> Path:
    root = tmp_path / "program"
    root.mkdir()
    (root / "config.yaml").write_text(DEFAULT, encoding="utf-8")
    return root


def with_override(tmp_path: Path, text: str) -> S.Paths:
    root, data = program(tmp_path), tmp_path / "data"
    data.mkdir()
    (data / "config.yaml").write_text(text, encoding="utf-8")
    return S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": str(data)})


def test_unset_env_uses_program_folder(tmp_path):
    root = program(tmp_path)
    p = S.resolve_paths(root, {})
    assert (p.data_dir, p.archive_dir, p.out_dir) == (root, root / "newsletters", root / "out")
    assert p.default_config == root / "config.yaml" and p.override_config is None


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_env_counts_as_unset(tmp_path, value):
    root = program(tmp_path)
    assert S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": value}).data_dir == root


def test_data_dir_moves_archive_and_out(tmp_path):
    root, data = program(tmp_path), tmp_path / "data"
    data.mkdir()
    p = S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": str(data)})
    assert (p.data_dir, p.archive_dir, p.out_dir) == (data, data / "newsletters", data / "out")
    assert p.override_config is None
    assert S.load_config(p) == yaml.safe_load(DEFAULT)


def test_missing_data_dir_is_an_error_and_is_not_created(tmp_path):
    missing = tmp_path / "nope"
    with pytest.raises(RuntimeError, match="NEWSLETTER_DATA_DIR"):
        S.resolve_paths(program(tmp_path), {"NEWSLETTER_DATA_DIR": str(missing)})
    assert not missing.exists()


def test_override_replaces_top_level_keys_only(tmp_path):
    cfg = S.load_config(with_override(tmp_path, "lookback_hours: 12\ncoverage_audit:\n  max_pool: 5\n"))
    assert cfg["lookback_hours"] == 12
    assert cfg["coverage_audit"] == {"max_pool": 5}  # 통째로 바뀐다(깊은 병합 아님)
    assert cfg["keywords"] == {"defense": ["국방부"]}  # 적지 않은 항목은 기본값


@pytest.mark.parametrize("text", ["", "# 주석만\n"])
def test_empty_override_changes_nothing(tmp_path, text):
    assert S.load_config(with_override(tmp_path, text)) == yaml.safe_load(DEFAULT)


def test_null_value_keeps_default_and_warns(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        cfg = S.load_config(with_override(tmp_path, "keywords:\n"))
    assert cfg["keywords"] == {"defense": ["국방부"]}
    assert "keywords" in caplog.text


def test_unknown_key_warns_but_applies(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        cfg = S.load_config(with_override(tmp_path, "lookbak_hours: 12\ngemini_content_filter: false\n"))
    assert cfg["lookbak_hours"] == 12 and cfg["gemini_content_filter"] is False
    assert "lookbak_hours" in caplog.text
    assert "gemini_content_filter" not in caplog.text  # 코드가 읽는 선택 키는 경고하지 않는다


@pytest.mark.parametrize("text", ["- a\n- b\n", "keywords: [unclosed\n"])
def test_bad_override_names_the_file(tmp_path, text):
    with pytest.raises(RuntimeError, match="config.yaml"):
        S.load_config(with_override(tmp_path, text))


def test_data_dir_equal_to_program_folder_is_not_an_override(tmp_path):
    root = program(tmp_path)
    p = S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": str(root)})
    assert p.override_config is None and S.load_config(p) == yaml.safe_load(DEFAULT)


def test_real_default_config_loads_unchanged():
    expected = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    assert S.load_config(S.resolve_paths(ROOT, {})) == expected


# ── 환경변수로 지정하는 덮어쓰기 파일(NEWSLETTER_CONFIG_OVERRIDE) ──
# 이 저장소의 매일 발송만 기본 설정과 다른 값을 쓰기 위한 층이다. 받는 사람의 실행은 이 변수를 쓰지 않는다.

def with_operating(tmp_path: Path, text: str, env: dict | None = None) -> S.Paths:
    root = program(tmp_path)
    (root / "ops.yaml").write_text(text, encoding="utf-8")
    return S.resolve_paths(root, {"NEWSLETTER_CONFIG_OVERRIDE": "ops.yaml", **(env or {})})


def test_operating_override_is_off_by_default(tmp_path):
    p = S.resolve_paths(program(tmp_path), {})
    assert p.operating_config is None and S.read_operating(p) == {}


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_operating_env_counts_as_unset(tmp_path, value):
    p = S.resolve_paths(program(tmp_path), {"NEWSLETTER_CONFIG_OVERRIDE": value})
    assert p.operating_config is None and S.load_config(p) == yaml.safe_load(DEFAULT)


def test_operating_override_replaces_top_level_keys(tmp_path):
    p = with_operating(tmp_path, "lookback_hours: 12\ncoverage_audit:\n  max_pool: 5\n")
    assert p.operating_config == p.root / "ops.yaml"  # 상대 경로는 프로그램 폴더 기준
    cfg = S.load_config(p)
    assert cfg["lookback_hours"] == 12 and cfg["coverage_audit"] == {"max_pool": 5}  # 통째로
    assert cfg["keywords"] == {"defense": ["국방부"]}
    assert S.read_operating(p) == {"lookback_hours": 12, "coverage_audit": {"max_pool": 5}}
    assert (p.data_dir, p.archive_dir, p.override_config) == (p.root, p.root / "newsletters", None)  # 위치는 그대로


def test_absolute_operating_path_is_used_as_is(tmp_path):
    root, elsewhere = program(tmp_path), tmp_path / "elsewhere.yaml"
    elsewhere.write_text("lookback_hours: 3\n", encoding="utf-8")
    p = S.resolve_paths(root, {"NEWSLETTER_CONFIG_OVERRIDE": str(elsewhere)})
    assert p.operating_config == elsewhere.resolve() and S.load_config(p)["lookback_hours"] == 3


def test_missing_operating_file_is_an_error_naming_the_variable(tmp_path):
    with pytest.raises(RuntimeError, match="NEWSLETTER_CONFIG_OVERRIDE"):
        S.resolve_paths(program(tmp_path), {"NEWSLETTER_CONFIG_OVERRIDE": "nope.yaml"})


def test_data_folder_override_wins_over_operating_override(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "config.yaml").write_text("lookback_hours: 6\n", encoding="utf-8")
    p = with_operating(tmp_path, "lookback_hours: 12\ncoverage_audit:\n  enabled: false\n",
                       {"NEWSLETTER_DATA_DIR": str(data)})
    cfg = S.load_config(p)
    assert cfg["lookback_hours"] == 6  # 두 층이 모두 있으면 데이터 폴더가 이긴다
    assert cfg["coverage_audit"] == {"enabled": False}  # 데이터 폴더가 적지 않은 키는 운영 파일 값
    assert S.read_override(p) == {"lookback_hours": 6}  # 데이터 폴더 덮어쓰기 보고는 그 폴더 것만
    assert S.read_operating(p) == {"lookback_hours": 12, "coverage_audit": {"enabled": False}}


def test_operating_override_warns_about_unknown_keys_and_keeps_defaults_for_nulls(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        cfg = S.load_config(with_operating(tmp_path, "lookbak_hours: 12\nkeywords:\nclassify_effort: high\n"))
    assert cfg["lookbak_hours"] == 12 and cfg["keywords"] == {"defense": ["국방부"]} and cfg["classify_effort"] == "high"
    assert "lookbak_hours" in caplog.text and "ops.yaml" in caplog.text
    assert "classify_effort" not in caplog.text  # 코드가 읽는 선택 키는 경고하지 않는다


@pytest.mark.parametrize("text", ["- a\n- b\n", "keywords: [unclosed\n"])
def test_bad_operating_file_names_the_file(tmp_path, text):
    with pytest.raises(RuntimeError, match="ops.yaml"):
        S.load_config(with_operating(tmp_path, text))
