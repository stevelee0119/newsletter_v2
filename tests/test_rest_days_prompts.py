"""수집 범위가 하루를 넘는 호(쉰 다음 첫 호)의 LLM 지시문 — '오늘·전날이 아니면 과거 기사'라는 기준을 실제 기간으로 바꾼다."""
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from src import classify as K
from src import dedupe as DD

KST = timezone(timedelta(hours=9))
MON = datetime(2026, 12, 28, 6, 20, tzinfo=KST)
PERIOD = (date(2026, 12, 25), date(2026, 12, 28))
OLD_CLASSIFY = "published(원문 발행 시점, 있으면)가 오늘(KST)·전날이 아니면 탈락시킨다."
OLD_FILTER = "published가 오늘·전날보다 앞이면 stale_ids에 넣는다."
RESULT = {key: [] for key in K.SECTION_KEYS}


def _cands():
    return [{"title": "기사", "link": "https://example.invalid/a", "source": "매체", "keyword": "군사법원",
             "category": "defense"}]


def test_classify_rule_is_unchanged_for_a_one_day_window():
    assert OLD_CLASSIFY in K._system({})
    assert K._system({}) == K._system({}, None, None)


def test_classify_rule_names_the_period_for_a_longer_window():
    system = K._system({}, None, PERIOD)
    assert OLD_CLASSIFY not in system
    assert "2026-12-25부터 오늘(KST, 2026-12-28)까지의 기간 밖이면 탈락시킨다" in system
    assert "과거 기사가 아니" in system  # 금·토에 처음 보도된 사실을 과거 기사로 빼지 않게


def test_classify_does_not_prefer_previews_of_events_already_past():
    """규칙 6은 '오늘 선고'처럼 일정을 미리 알리는 기사를 선호한다 — 사흘치를 다루는 호에서 금요일의 '오늘 선고'는 지난 일이다."""
    assert "예고 기사" in K._system({}, None, PERIOD)
    assert "예고 기사" not in K._system({})


def test_article_list_states_the_period_only_when_longer_than_a_day():
    assert "수집 기간" not in K._articles_message(_cands())
    message = K._articles_message(_cands(), None, PERIOD)
    assert "수집 기간(KST): 2026-12-25 ~ 2026-12-28" in message


def _claude_sent(monkeypatch, config):
    sent = {}

    def fake_create(client, call_kwargs, **extra):
        sent.update(call_kwargs)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(RESULT))],
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    monkeypatch.setattr(K.anthropic, "Anthropic", lambda: object())
    monkeypatch.setattr(K, "_create", fake_create)
    K._classify_claude(_cands(), {"model": "claude-opus-5-6", **config})
    return sent["system"], sent["messages"][0]["content"]


def _gemini_sent(monkeypatch, config):
    sent = {}

    def generate_content(**kwargs):
        sent.update(kwargs["config"])
        sent["contents"] = kwargs["contents"]
        return SimpleNamespace(text=json.dumps(RESULT), usage_metadata=None)

    from google import genai
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(genai, "Client", lambda **kw: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    K._classify_gemini(_cands(), dict(config))
    return sent["system_instruction"], sent["contents"]


def test_both_providers_follow_the_window_in_the_settings(monkeypatch):
    monkeypatch.setattr(K, "_now", lambda: MON)
    for sender in (_claude_sent, _gemini_sent):
        system, message = sender(monkeypatch, {"lookback_hours": 72})
        assert "2026-12-25부터" in system and OLD_CLASSIFY not in system
        assert "수집 기간(KST): 2026-12-25 ~ 2026-12-28" in message
        system, message = sender(monkeypatch, {"lookback_hours": 24})
        assert OLD_CLASSIFY in system and "수집 기간" not in message
        system, message = sender(monkeypatch, {})  # 설정에 없으면 하루
        assert OLD_CLASSIFY in system and "수집 기간" not in message


def test_content_filter_prompt_is_unchanged_for_a_one_day_window():
    prompt = DD._content_filter_prompt([{"id": 0, "title": "기사"}], MON, None)
    assert prompt.startswith("오늘(KST)은 2026-12-28이다. 다음은 오늘 수집된 국방·법무 뉴스 기사 후보 목록이다")
    assert OLD_FILTER in prompt and "수집 기간" not in prompt


def test_content_filter_prompt_names_the_period_for_a_longer_window():
    prompt = DD._content_filter_prompt([{"id": 0, "title": "기사"}], MON, PERIOD)
    assert OLD_FILTER not in prompt
    assert "published가 2026-12-25보다 앞이면 stale_ids에 넣는다." in prompt
    assert "수집 기간은 2026-12-25부터 오늘까지" in prompt


def test_content_filter_reads_the_window_from_the_settings(monkeypatch):
    sent = {}

    def generate_content(**kwargs):
        sent["prompt"] = kwargs["contents"]
        return SimpleNamespace(text=json.dumps({"duplicate_groups": [], "latest_stage_ids": [], "stale_ids": []}),
                               usage_metadata=None)

    from google import genai
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(genai, "Client", lambda **kw: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    monkeypatch.setattr(DD, "_now", lambda: MON)
    DD.gemini_content_dedupe(_cands(), {"lookback_hours": 72})
    assert "published가 2026-12-25보다 앞이면" in sent["prompt"]
    DD.gemini_content_dedupe(_cands(), {"lookback_hours": 24})
    assert OLD_FILTER in sent["prompt"]
