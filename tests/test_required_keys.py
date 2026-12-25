"""분류에 꼭 필요한 키가 없으면 수집을 시작하기 전에 멈춘다.

받는 사람이 가장 흔히 하는 실수(키 미등록·이름 오타)를 수 분간 수집한 뒤가 아니라 시작할 때 알려 준다.
"""
from pathlib import Path

import pytest
import yaml

from src import classify as K

CFG = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text(encoding="utf-8"))


def test_default_config_without_gemini_key_is_reported():
    assert K.missing_classify_key(CFG, {}) == "GEMINI_API_KEY"


def test_empty_key_counts_as_missing():  # Actions는 없는 secret을 빈 문자열로 넘긴다
    assert K.missing_classify_key(CFG, {"GEMINI_API_KEY": ""}) == "GEMINI_API_KEY"


def test_present_key_is_fine():
    assert K.missing_classify_key(CFG, {"GEMINI_API_KEY": "x"}) is None


def test_fallback_to_claude_is_not_prejudged():
    assert K.missing_classify_key({**CFG, "classify_fallback": True}, {}) is None


def test_claude_provider_is_not_prejudged():
    assert K.missing_classify_key({**CFG, "classify_provider": "anthropic"}, {}) is None


def test_generate_stops_before_collecting_when_the_key_is_missing(tmp_path, monkeypatch):
    from src import main as M

    def collected(config):
        raise AssertionError("키를 확인하기 전에 수집을 시작했다")

    monkeypatch.setattr(M, "ARCHIVE_DIR", tmp_path / "newsletters")
    monkeypatch.setattr(M, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(M, "collect_all", collected)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("FORCE_GENERATE", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        M.generate()
    assert list(tmp_path.iterdir()) == []  # 아무것도 만들지 않는다
