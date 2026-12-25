"""데이터 폴더(NEWSLETTER_DATA_DIR)와 설정 덮어쓰기 시험."""
import logging
from pathlib import Path

import pytest
import yaml

from src import settings as S

ROOT = Path(__file__).parent.parent
DEFAULT = "lookback_hours: 24\nkeywords:\n  defense: [국방부]\nfrontpage:\n  enabled: true\n"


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
    cfg = S.load_config(with_override(tmp_path, "lookback_hours: 12\nfrontpage:\n  timeout_seconds: 5\n"))
    assert cfg["lookback_hours"] == 12
    assert cfg["frontpage"] == {"timeout_seconds": 5}  # 통째로 바뀐다(깊은 병합 아님)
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
