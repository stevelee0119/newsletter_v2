"""분류 공급자 대체(classify_fallback) — 주 공급자가 실패하면 다른 공급자로 넘긴다.

classify_provider: gemini는 classify_fallback이 false가 아니면 Claude로 대체한다(이전부터 그랬다).
classify_provider: anthropic은 classify_fallback이 true일 때만 Gemini로 대체한다.
대체 경로가 다시 원래 공급자를 부르는 일은 없어야 한다.
"""
import pytest

from src import classify as K

CANDS = [{"title": "기사", "link": "https://example.invalid/1", "source": "매체", "keyword": "군사법원"}]
BASE = {"model": "claude-opus-5-6", "gemini_classify_model": "gemini-4-neon"}
SECTIONS = {k: [] for k in K.SECTION_KEYS}


def _fakes(monkeypatch, claude=None, gemini=None):
    """두 경로를 가짜로 바꾼다. 값이 예외면 던지고, 아니면 그 공급자 이름을 stats에 적고 SECTIONS를 돌려준다."""
    calls = []

    def make(name, outcome, model_key):
        def fake(candidates, config, stats=None, recent_titles=None):
            calls.append(name)
            if isinstance(outcome, Exception):
                raise outcome
            if stats is not None:
                stats.update(provider=name, model=config[model_key])
            return SECTIONS
        return fake

    monkeypatch.setattr(K, "_classify_claude", make("anthropic", claude, "model"))
    monkeypatch.setattr(K, "_classify_gemini", make("gemini", gemini, "gemini_classify_model"))
    return calls


def test_claude_failure_falls_back_to_gemini_when_enabled(monkeypatch):
    calls = _fakes(monkeypatch, claude=RuntimeError("크레딧 소진"))
    stats: dict = {}
    got = K.classify(CANDS, {**BASE, "classify_provider": "anthropic", "classify_fallback": True}, stats)
    assert got is SECTIONS and calls == ["anthropic", "gemini"]
    assert stats["fallback_from"] == "claude-opus-5-6" and "크레딧 소진" in stats["fallback_reason"]
    assert stats["provider"] == "gemini" and stats["model"] == "gemini-4-neon"


@pytest.mark.parametrize("extra", [{}, {"classify_fallback": False}], ids=["unset", "false"])
def test_claude_failure_is_raised_as_is_without_the_opt_in(monkeypatch, extra):
    calls = _fakes(monkeypatch, claude=RuntimeError("크레딧 소진"))
    with pytest.raises(RuntimeError, match="^크레딧 소진$"):
        K.classify(CANDS, {**BASE, "classify_provider": "anthropic", **extra}, {})
    assert calls == ["anthropic"]


def test_both_failing_shows_both_errors_and_does_not_go_back_to_claude(monkeypatch):
    calls = _fakes(monkeypatch, claude=RuntimeError("크레딧 소진"), gemini=RuntimeError("GEMINI_API_KEY 미설정"))
    with pytest.raises(RuntimeError) as err:
        K.classify(CANDS, {**BASE, "classify_provider": "anthropic", "classify_fallback": True}, {})
    assert "크레딧 소진" in str(err.value) and "GEMINI_API_KEY 미설정" in str(err.value)
    assert "claude-opus-5-6" in str(err.value) and "gemini-4-neon" in str(err.value)
    assert calls == ["anthropic", "gemini"]


def test_claude_success_does_not_touch_gemini(monkeypatch):
    calls = _fakes(monkeypatch)
    stats: dict = {}
    K.classify(CANDS, {**BASE, "classify_provider": "anthropic", "classify_fallback": True}, stats)
    assert calls == ["anthropic"] and "fallback_from" not in stats and stats["provider"] == "anthropic"


def test_gemini_failure_still_falls_back_to_claude_by_default(monkeypatch):
    calls = _fakes(monkeypatch, gemini=RuntimeError("503"))
    stats: dict = {}
    got = K.classify(CANDS, {**BASE, "classify_provider": "gemini"}, stats)
    assert got is SECTIONS and calls == ["gemini", "anthropic"]
    assert stats["fallback_from"] == "gemini-4-neon" and stats["provider"] == "anthropic"


def test_gemini_then_claude_failing_raises_the_claude_error_without_going_back(monkeypatch):
    calls = _fakes(monkeypatch, gemini=RuntimeError("503"), claude=RuntimeError("키 없음"))
    with pytest.raises(RuntimeError, match="키 없음"):
        K.classify(CANDS, {**BASE, "classify_provider": "gemini"}, {})
    assert calls == ["gemini", "anthropic"]


def test_gemini_failure_is_raised_as_is_when_fallback_is_off(monkeypatch):
    calls = _fakes(monkeypatch, gemini=RuntimeError("503"))
    with pytest.raises(RuntimeError, match="^503$"):
        K.classify(CANDS, {**BASE, "classify_provider": "gemini", "classify_fallback": False}, {})
    assert calls == ["gemini"]
