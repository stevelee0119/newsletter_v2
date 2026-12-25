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


# ---------------- 재전송(claude_classify_attempts) ----------------

def _response(stop_reason, content):
    return SimpleNamespace(stop_reason=stop_reason, content=content,
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


GOOD = [_text(json.dumps(RESULT))]


def _sequence(monkeypatch, *outcomes):
    """_create가 outcomes를 차례로 내게 하고(예외는 던진다), 보낸 요청과 대기 시간을 기록한다."""
    calls, sleeps = [], []
    remaining = list(outcomes)

    def fake_create(client, call_kwargs, **extra):
        calls.append(call_kwargs["model"])
        out = remaining.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    monkeypatch.setattr(K.anthropic, "Anthropic", lambda: object())
    monkeypatch.setattr(K, "_create", fake_create)
    monkeypatch.setattr(K.time, "sleep", sleeps.append)
    return calls, sleeps


def _status_error(status):
    response = SimpleNamespace(status_code=status, headers={}, request=SimpleNamespace())
    return K.anthropic.APIStatusError(f"HTTP {status}", response=response, body=None)


def test_incomplete_response_is_sent_again_to_the_same_model(monkeypatch):
    cands = _cands()
    calls, sleeps = _sequence(monkeypatch, _response("schema_enforcement_failed", GOOD), _response("end_turn", GOOD))
    stats: dict = {}
    sections = K._classify_claude(cands, {**CFG, "claude_classify_attempts": 2}, stats)
    assert sections[K.SECTION_KEYS[0]] == [cands[0]]
    assert calls == ["claude-opus-5-6", "claude-opus-5-6"] and sleeps == [15.0]
    assert stats["attempts"] == 2 and stats["stop_reason"] == "end_turn"


def test_one_attempt_is_the_default(monkeypatch):
    calls, sleeps = _sequence(monkeypatch, _response("schema_enforcement_failed", GOOD), _response("end_turn", GOOD))
    stats: dict = {}
    with pytest.raises(RuntimeError, match="schema_enforcement_failed"):
        K._classify_claude(_cands(), CFG, stats)
    assert len(calls) == 1 and sleeps == [] and stats["attempts"] == 1


def test_refusal_is_not_sent_again(monkeypatch):
    calls, sleeps = _sequence(monkeypatch, _response("refusal", []), _response("end_turn", GOOD))
    with pytest.raises(RuntimeError, match="refusal"):
        K._classify_claude(_cands(), {**CFG, "claude_classify_attempts": 3})
    assert len(calls) == 1 and sleeps == []


@pytest.mark.parametrize("first", [
    _response("max_tokens", GOOD),                       # 출력 한도에서 끊김
    _response("end_turn", []),                           # 텍스트 블록 없음
    _response("end_turn", [_text('{"special_counsel": [0')]),  # JSON이 끝나지 않음
], ids=["max_tokens", "no-text", "bad-json"])
def test_unusable_responses_are_sent_again(monkeypatch, first):
    cands = _cands()
    calls, _ = _sequence(monkeypatch, first, _response("end_turn", GOOD))
    sections = K._classify_claude(cands, {**CFG, "claude_classify_attempts": 2})
    assert len(calls) == 2 and sections[K.SECTION_KEYS[0]] == [cands[0]]


def test_transient_api_error_is_sent_again(monkeypatch):
    cands = _cands()
    calls, sleeps = _sequence(monkeypatch, _status_error(529), _response("end_turn", GOOD))
    stats: dict = {}
    sections = K._classify_claude(cands, {**CFG, "claude_classify_attempts": 2}, stats)
    assert len(calls) == 2 and sleeps == [15.0] and stats["attempts"] == 2
    assert sections[K.SECTION_KEYS[0]] == [cands[0]]


def test_permanent_api_error_is_not_sent_again(monkeypatch):
    calls, sleeps = _sequence(monkeypatch, _status_error(401), _response("end_turn", GOOD))
    with pytest.raises(K.anthropic.APIStatusError):
        K._classify_claude(_cands(), {**CFG, "claude_classify_attempts": 3})
    assert len(calls) == 1 and sleeps == []


def test_last_error_is_raised_and_the_wait_doubles(monkeypatch):
    calls, sleeps = _sequence(monkeypatch, _response("max_tokens", GOOD), _status_error(500),
                              _response("schema_enforcement_failed", GOOD))
    with pytest.raises(RuntimeError, match="schema_enforcement_failed"):
        K._classify_claude(_cands(), {**CFG, "claude_classify_attempts": 3, "claude_classify_retry_delay": 2})
    assert len(calls) == 3 and sleeps == [2.0, 4.0]


@pytest.mark.parametrize("status,expected", [
    (200, True),   # 스트림 도중 온 오류는 처음 응답의 상태(200)를 달고 온다
    (408, True), (409, True), (429, True), (500, True), (529, True),
    (400, False), (401, False), (403, False), (404, False),
])
def test_which_status_errors_are_worth_sending_again(status, expected):
    assert K._claude_retryable(_status_error(status)) is expected


def test_connection_errors_are_worth_sending_again_and_other_errors_are_not():
    assert K._claude_retryable(K.anthropic.APIConnectionError(request=SimpleNamespace())) is True
    assert K._claude_retryable(K.anthropic.APITimeoutError(request=SimpleNamespace())) is True
    # 키가 없으면 SDK가 요청을 보내기 전에 TypeError를 낸다 — 기다렸다 다시 보내도 같다
    assert K._claude_retryable(TypeError("Could not resolve authentication method")) is False
    assert K._claude_retryable(RuntimeError("그 밖의 오류")) is False
