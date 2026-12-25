"""Claude 분류 경로는 끝까지 온 응답만 쓴다.

Opus 5.6·Sonnet 5.6은 구조화 출력이 스키마에 맞지 않은 채 HTTP 200으로 끝날 수 있다
(stop_reason=schema_enforcement_failed). 그런 응답이 빈 섹션으로 조립돼 정상 결과처럼 쓰이면 안 된다.
"""
import json
from types import SimpleNamespace

import pytest

from src import classify as K

CFG = {"model": "claude-opus-5-6", "classify_thinking": "adaptive", "classify_effort": "high"}
RESULT = {**{k: [] for k in K.SECTION_KEYS}, K.SECTION_KEYS[0]: [0]}


def _cands():
    return [{"title": f"기사 {i}", "link": f"https://example.invalid/{i}", "source": "매체", "keyword": "군사법원",
             "description": "본문"} for i in range(2)]


def _text(s):
    return SimpleNamespace(type="text", text=s)


def _respond(monkeypatch, stop_reason, content):
    response = SimpleNamespace(stop_reason=stop_reason, content=content,
                               usage=SimpleNamespace(input_tokens=10, output_tokens=5))
    monkeypatch.setattr(K.anthropic, "Anthropic", lambda: object())
    monkeypatch.setattr(K, "_create", lambda client, call_kwargs, **extra: response)


def test_schema_failure_is_an_error(monkeypatch):
    _respond(monkeypatch, "schema_enforcement_failed", [_text(json.dumps(RESULT))])  # 본문이 파싱돼도 쓰지 않는다
    stats: dict = {}
    with pytest.raises(RuntimeError, match="schema_enforcement_failed"):
        K._classify_claude(_cands(), CFG, stats)
    assert stats["stop_reason"] == "schema_enforcement_failed"


def test_truncated_output_is_an_error(monkeypatch):
    _respond(monkeypatch, "max_tokens", [_text(json.dumps(RESULT))])
    with pytest.raises(RuntimeError, match="max_tokens"):
        K._classify_claude(_cands(), CFG)


def test_refusal_message_is_kept(monkeypatch):
    _respond(monkeypatch, "refusal", [])
    with pytest.raises(RuntimeError, match="refusal"):
        K._classify_claude(_cands(), CFG)


def test_json_is_read_from_last_text_block(monkeypatch):
    cands = _cands()
    _respond(monkeypatch, "end_turn", [_text("참고"), _text(json.dumps(RESULT))])
    sections = K._classify_claude(cands, CFG)
    assert isinstance(sections, dict)  # 섹션별 기사만 돌려준다(한 줄 요약은 만들지 않는다)
    assert sections[K.SECTION_KEYS[0]] == [cands[0]]
