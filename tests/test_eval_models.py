"""모델 비교 실측 스크립트 시험 — 키 없이 돈다(API를 부르지 않는다)."""
import pytest

from scripts import eval_models as E

CLAUDE_56 = {"claude-opus-5-6", "claude-sonnet-5-6"}


# ---------------- 측정 묶음·조건·단가 ----------------

def test_claude_set():
    s = E.select_set("claude")
    assert list(s.stage2) == ["G-hydrogen"]
    assert list(s.stage3) == ["GN-medium", "O56-high", "S56-high"]
    assert {v["input"] for v in s.stage3.values()} == {"H"}  # 운영 2단계(hydrogen) 결과를 함께 쓴다
    assert (s.judge_stage2, s.stage2_once, s.prod_input, s.e2e) == (False, True, True, False)
    assert s.stage3["O56-high"]["model"] == "claude-opus-5-6"
    assert s.stage3["S56-high"]["model"] == "claude-sonnet-5-6"
    for n in ("O56-high", "S56-high"):
        spec = s.stage3[n]
        assert (spec["classify_thinking"], spec["classify_effort"], spec["classify_max_tokens"]) == ("adaptive", "high", 64000)
    assert s.stage3["GN-medium"]["gemini_classify_model"] == "gemini-4-neon"


def test_claude_set_does_not_change_the_shared_condition_table():
    E.select_set("claude")
    assert E.ALL_STAGE3["GN-medium"]["input"] == "G"


def test_existing_sets_keep_their_conditions():
    c = E.select_set("confirm")
    assert list(c.stage2) == ["G-flash"]
    assert list(c.stage3) == ["GN-medium", "raw-GN-medium", "raw-O-medium"]
    s = E.select_set("stage2")
    assert s.e2e
    assert list(s.stage2) == ["G-flash", "G-hydrogen"]
    assert list(s.stage3) == ["GN-after-flash", "GN-after-hydrogen"]
    assert [v["input"] for v in s.stage3.values()] == ["G", "H"]
    for x in (c, s):
        assert x.judge_stage2 and not x.stage2_once and not x.prod_input
    assert not c.e2e


@pytest.mark.parametrize("name", [None, "", "full", "없는묶음"])
def test_unknown_set_means_all_conditions(name):
    s = E.select_set(name)
    assert s.stage3 == E.ALL_STAGE3 and s.stage2 == E.ALL_STAGE2
    assert s.judge_stage2 and not (s.e2e or s.stage2_once or s.prod_input)


def test_every_condition_model_has_a_price():
    """단가가 없는 모델은 비용이 0으로 나온다 — 조건표에 나오는 모델은 모두 단가표에 있어야 한다."""
    sets = [E.select_set(n) for n in ("full", "confirm", "stage2", "claude")]
    models = {spec[k] for x in sets for table in (x.stage2, x.stage3) for spec in table.values()
              for k in ("model", "gemini_model", "gemini_classify_model") if k in spec}
    assert CLAUDE_56 <= models
    models |= {E.JUDGE_MODEL}
    assert models - set(E.PRICES) == set()


def test_new_model_prices():
    assert E.PRICES["claude-opus-5-6"] == (4.0, 20.0)
    assert E.PRICES["claude-sonnet-5-6"] == (2.0, 10.0)


def test_cost_counts_cache_tokens():
    # 입력 1천 + 캐시 쓰기 100만(1.25배) + 캐시 읽기 100만(Fable 5.2는 0.025배), 출력 1천
    assert E.cost("claude-fable-5-2", 1000, 1000, cache_write=1_000_000, cache_read=1_000_000) == 10.248
    assert E.cost("claude-opus-5-6", 1_000_000, 100_000) == 6.0
    assert E.cost("claude-opus-5-6", 0, 0, cache_read=1_000_000) == 0.2
    assert E.cost("claude-opus-5", 0, 0, cache_read=1_000_000) == 0.5  # 그 밖의 모델은 0.1배


def test_claude_56_conditions_set_thinking_explicitly():
    """5.6 모델은 사고를 끌 수 없고 effort 기본값이 medium이다 — 조건이 둘 다 명시해야 한다."""
    specs = [s for s in E.select_set("claude").stage3.values() if s.get("model") in CLAUDE_56]
    assert len(specs) == 2
    for s in specs:
        assert s["classify_thinking"] == "adaptive" and s.get("classify_effort")


# ---------------- 심사: 캐시 앞부분, 먼저 보내기, 실패 허용 ----------------

import threading  # noqa: E402
from types import SimpleNamespace  # noqa: E402

ARTICLE = {"title": "군사법원 판결", "source": "매체", "keyword": "군사법원", "description": "본문"}


def test_judge_request_caches_only_the_shared_block():
    a = E.judge_request("sys", "후보", "결과A", {"type": "object"})
    b = E.judge_request("sys", "후보", "결과B", {"type": "object"})
    ca, cb = a["messages"][0]["content"], b["messages"][0]["content"]
    assert ca[0] == cb[0] == {"type": "text", "text": "후보", "cache_control": {"type": "ephemeral"}}
    assert ca[1] == {"type": "text", "text": "결과A"} and cb[1] == {"type": "text", "text": "결과B"}
    # 캐시는 앞부분이 글자 하나까지 같아야 읽힌다 — 사용자 메시지 말고는 두 요청이 같아야 한다
    assert {k: v for k, v in a.items() if k != "messages"} == {k: v for k, v in b.items() if k != "messages"}
    assert a["model"] == E.JUDGE_MODEL and a["system"] == "sys"
    assert a["thinking"] == {"type": "adaptive"}
    assert a["output_config"] == {"effort": E.JUDGE_EFFORT, "format": {"type": "json_schema", "schema": {"type": "object"}}}


def _capture_judge_calls(monkeypatch):
    seen = []
    monkeypatch.setattr(E, "_judge_call",
                        lambda system, shared, tail, schema, started=None: (seen.append((system, shared, tail)) or ({}, {})))
    return seen


def test_judge_stage3_shared_prefix_is_identical_across_results(monkeypatch):
    seen = _capture_judge_calls(monkeypatch)
    E.judge_stage3([ARTICLE], {"law_general": [0]}, {}, "2026-12-25")
    E.judge_stage3([ARTICLE], {"rulings": [0]}, {}, "2026-12-25")
    (sys1, shared1, tail1), (sys2, shared2, tail2) = seen
    assert sys1 == sys2 and shared1 == shared2 and tail1 != tail2
    assert "2026-12-25" in shared1 and "군사법원 판결" in shared1
    assert "law_general" in tail1 and "law_general" not in shared1 and "daily_summary" not in tail1


def test_judge_stage2_shares_the_candidate_list(monkeypatch):
    seen = _capture_judge_calls(monkeypatch)
    E.judge_stage2([ARTICLE], [[0, 1]], [2], "2026-12-25")
    E.judge_stage2([ARTICLE], [], [], "2026-12-25")
    assert seen[0][1] == seen[1][1] and "군사법원 판결" in seen[0][1]
    assert "[[0, 1]]" in seen[0][2] and "[2]" in seen[0][2]


def _msg(stop, *texts):
    blocks = [SimpleNamespace(type="thinking", thinking="")] + [SimpleNamespace(type="text", text=t) for t in texts]
    return SimpleNamespace(stop_reason=stop, content=blocks)


def test_judge_verdict_reads_last_text_block_only_on_end_turn():
    assert E.judge_verdict(_msg("end_turn", "메모", '{"a": 1}')) == {"a": 1}
    for stop in ("refusal", "max_tokens", "schema_enforcement_failed"):
        assert E.judge_verdict(_msg(stop, '{"a": 1}')) == {}


def test_judge_verdict_is_empty_when_the_answer_is_unusable():
    assert E.judge_verdict(_msg("end_turn")) == {}           # 텍스트 블록 없음
    assert E.judge_verdict(_msg("end_turn", "깨진 {")) == {}  # JSON 아님


class _FakeStream:
    def __init__(self, events, msg):
        self.events, self.msg = events, msg

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.msg


def test_judge_call_signals_when_the_response_starts_and_reports_cache_use(monkeypatch):
    seen: dict = {}
    started = threading.Event()

    def events():
        yield SimpleNamespace(type="message_start")
        seen["before"] = started.is_set()
        yield SimpleNamespace(type="content_block_start")
        seen["after"] = started.is_set()
        yield SimpleNamespace(type="message_stop")

    usage = SimpleNamespace(input_tokens=100, output_tokens=1000,
                            cache_creation_input_tokens=0, cache_read_input_tokens=1_000_000)
    msg = SimpleNamespace(stop_reason="end_turn", usage=usage, content=[SimpleNamespace(type="text", text='{"a": 1}')])
    client = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: seen.update(kw=kw) or _FakeStream(events(), msg)))
    monkeypatch.setattr(E.anthropic, "Anthropic", lambda: client)

    verdict, meta = E._judge_call("sys", "후보", "결과", {"type": "object"}, started)

    assert verdict == {"a": 1}
    assert seen["before"] is False and seen["after"] is True  # 응답 내용이 흘러나오기 시작한 때에 알린다
    assert (meta["cache_read_tokens"], meta["cache_write_tokens"]) == (1_000_000, 0)
    assert meta["cost_usd"] == E.cost(E.JUDGE_MODEL, 100, 1000, 0, 1_000_000)
    assert seen["kw"] == E.judge_request("sys", "후보", "결과", {"type": "object"})


def test_run_judges_sends_one_first_then_the_rest():
    events = []
    gate = threading.Event()

    def first(started):
        events.append("first-start")
        gate.wait(2)  # 나머지가 기다리지 않고 시작하면 이 사이에 기록된다
        events.append("first-signal")
        started.set()
        return "a"

    def other(name):
        def job(started):
            assert started is None
            events.append(f"{name}-start")
            return name
        return job

    threading.Timer(0.2, gate.set).start()
    assert E.run_judges([("k", first), ("k", other("b")), ("k", other("c"))]) == ["a", "b", "c"]
    assert events[:2] == ["first-start", "first-signal"]
    assert set(events[2:]) == {"b-start", "c-start"}


def test_run_judges_does_not_hang_when_first_job_never_signals():
    out = []
    jobs = [("k", lambda started: "a"), ("k", lambda started: "b")]  # 첫 작업이 심사 호출 전에 끝난 경우
    t = threading.Thread(target=lambda: out.append(E.run_judges(jobs)), daemon=True)
    t.start()
    t.join(5)
    assert not t.is_alive()
    assert out == [["a", "b"]]


def test_run_judges_groups_by_key():
    firsts = []

    def job(name):
        def run(started):
            if started is not None:
                firsts.append(name)
                started.set()
            return name
        return run

    out = E.run_judges([("x", job("x1")), ("y", job("y1")), ("x", job("x2")), ("y", job("y2"))])
    assert out == ["x1", "y1", "x2", "y2"]
    assert sorted(firsts) == ["x1", "y1"]


def test_run_judges_with_no_jobs():
    assert E.run_judges([]) == []


def test_failed_judge_call_leaves_only_that_run_unscored():
    def boom():
        raise RuntimeError("529 overloaded")

    r = E.judged({"cond": "A", "rep": 1}, boom)
    assert r["judge"] == {} and "529" in r["judge_meta"]["error"]
    ok = E.judged({"cond": "A", "rep": 2}, lambda: ({"overall_score": 7}, {"cost_usd": 0.1}))
    assert ok["judge"] == {"overall_score": 7} and ok["judge_meta"] == {"cost_usd": 0.1}


# ---------------- 실행 흐름: 운영과 같은 입력, 사전 점검, 중단 규칙 ----------------

import json  # noqa: E402
from datetime import datetime  # noqa: E402

NOW = datetime(2026, 12, 25, 9, 0, tzinfo=E.KST)


def _art(title, source="한겨레"):
    return {"title": title, "source": source, "keyword": "군사법원", "description": "본문",
            "link": f"https://example.invalid/{title}"}


def _record_pipeline(monkeypatch, dynamic_fails=False):
    """수집~재검증 함수를 기록기로 바꾼다. '다'는 기발송, '라'는 발행일 재검증에서 빠지는 기사."""
    calls: list = []

    def collect(config):
        calls.append(("collect", (config.get("naver_search") or {}).get("enabled", True)))
        return [_art("가"), _art("나", "국방일보"), _art("라", "조선일보")]

    def dynamic(articles, config):
        calls.append(("dynamic",))
        if dynamic_fails:
            raise RuntimeError("검색 실패")
        return [_art("다", "KBS")]

    def dedupe(articles, config):
        calls.append(("dedupe", [a["title"] for a in articles]))
        return list(articles)

    def sent(articles, archive_dir, today_name, days):
        calls.append(("sent", archive_dir, today_name, days))
        return [a for a in articles if a["title"] != "다"]

    def fresh(articles, lookback_hours, **kw):
        calls.append(("fresh", lookback_hours, kw))
        return [a for a in articles if a["title"] != "라"]

    def recent(today_name, days):
        calls.append(("recent", today_name, days))
        return ["어제 실린 기사"]

    monkeypatch.setattr(E, "collect_all", collect)
    monkeypatch.setattr(E, "expand_dynamic", dynamic)
    monkeypatch.setattr(E, "dedupe", dedupe)
    monkeypatch.setattr(E, "resolve_links", lambda articles: calls.append(("resolve",)))
    monkeypatch.setattr(E, "filter_previously_sent", sent)
    monkeypatch.setattr(E, "filter_resolved_freshness", fresh)
    monkeypatch.setattr(E, "_recent_titles", recent)
    return calls


def test_stage2_input_follows_production_order(monkeypatch):
    calls = _record_pipeline(monkeypatch)
    config = {"fallback_media": {"sources": ["국방일보"]}, "lookback_hours": 36, "history_dedupe_days": 5,
              "history_context_days": 3, "freshness_drop_unverified": False}
    pre2, recent = E.stage2_input(config, NOW, prod=True)
    assert [c[0] for c in calls] == ["collect", "dynamic", "dedupe", "resolve", "sent", "fresh", "recent"]
    by = {c[0]: c for c in calls}
    assert by["dedupe"][1] == ["가", "라", "다"]  # 보충 매체(국방일보)는 중복 제거 전에 떼어 둔다
    assert by["sent"][1:] == (E.ARCHIVE_DIR, "2026-12-25.md", 5)
    assert by["fresh"][1:] == (36, {"drop_unverified": False, "defer_unresolved": True, "now": NOW})
    assert by["recent"][1:] == ("2026-12-25.md", 3)
    assert [a["title"] for a in pre2] == ["가"] and recent == ["어제 실린 기사"]


def test_stage2_input_uses_the_same_defaults_as_production(monkeypatch):
    calls = _record_pipeline(monkeypatch)
    E.stage2_input({}, NOW, prod=True)
    by = {c[0]: c for c in calls}
    assert by["dedupe"][1] == ["가", "나", "라", "다"]  # 보충 매체 설정이 없으면 떼지 않는다
    assert by["sent"][3] == 7 and by["recent"][2] == 2
    assert by["fresh"][1:] == (24, {"drop_unverified": True, "defer_unresolved": True, "now": NOW})


def test_stage2_input_survives_dynamic_search_failure(monkeypatch):
    calls = _record_pipeline(monkeypatch, dynamic_fails=True)
    pre2, _ = E.stage2_input({"fallback_media": {"sources": ["국방일보"]}}, NOW, prod=True)
    assert [c[0] for c in calls] == ["collect", "dynamic", "dedupe", "resolve", "sent", "fresh", "recent"]
    assert [a["title"] for a in pre2] == ["가"]


def test_stage2_input_without_prod_is_unchanged(monkeypatch):
    calls = _record_pipeline(monkeypatch)
    pre2, recent = E.stage2_input({"fallback_media": {"sources": ["국방일보"]}}, NOW, prod=False)
    assert [c[0] for c in calls] == ["collect", "dedupe", "resolve"]
    assert [a["title"] for a in pre2] == ["가", "나", "라"] and recent is None


def test_stage3_inputs_uses_hydrogen_output():
    s2 = [{"cond": "G-hydrogen", "rep": 1, "stats": {}, "kept_articles": ["a"]}]
    assert E.stage3_inputs(s2, ["p"], {"x": {"input": "H"}}) == {"H": ["a"]}


def test_stage3_inputs_only_builds_what_conditions_use():
    s2 = [{"cond": "G-flash", "rep": 1, "stats": {}, "kept_articles": ["g"]},
          {"cond": "G-flash", "rep": 2, "stats": {}, "kept_articles": ["g2"]},
          {"cond": "G-hydrogen", "rep": 1, "stats": {"error": "실패"}, "kept_articles": ["p"]}]  # 쓰지 않는 2단계의 실패는 무관
    assert E.stage3_inputs(s2, ["p"], {"a": {"input": "G"}, "b": {"input": "raw"}}) == {"G": ["g"], "raw": ["p"]}


def test_stage3_inputs_refuses_failed_stage2():
    """2단계가 실패하면 걸러지지 않은 후보가 그대로 돌아온다 — 그것을 3단계 입력으로 쓰면 안 된다."""
    s2 = [{"cond": "G-hydrogen", "rep": 1, "stats": {"error": "토큰 사용 0"}, "kept_articles": ["p"]}]
    with pytest.raises(RuntimeError, match="G-hydrogen.*토큰 사용 0"):
        E.stage3_inputs(s2, ["p"], {"x": {"input": "H"}})
    with pytest.raises(RuntimeError, match="G-flash"):  # 필요한 2단계가 아예 돌지 않았다
        E.stage3_inputs(s2, ["p"], {"x": {"input": "G"}})


def test_abort_only_when_a_condition_has_no_successful_run():
    ok = {"cond": "A", "rep": 1, "selected": [], "stats": {}}
    bad = {"cond": "A", "rep": 2, "error": "거부", "stats": {}}
    assert E.abort_reasons([ok, bad], ["A"]) == []
    dead = E.abort_reasons([bad, {**bad, "rep": 3}, {**ok, "cond": "B"}], ["A", "B"])
    assert dead and all("A#" in line and "거부" in line for line in dead)
    swapped = {"cond": "B", "rep": 1, "selected": [], "stats": {"fallback_from": "gemini", "fallback_reason": "키 없음"}}
    assert any("B#1" in line and "키 없음" in line for line in E.abort_reasons([ok, swapped], ["A", "B"]))


def _verdict(dup=0, stale=0, irrelevant=0, misplaced=0, omitted=0, score=7):
    return {"residual_duplicate_pairs": [[0, 1]] * dup, "stale_selected_ids": [0] * stale,
            "irrelevant_selected_ids": [0] * irrelevant, "misplaced": [{"id": 0, "better_section": "rulings"}] * misplaced,
            "important_omitted_ids": [0] * omitted,
            "overall_score": score, "notes": ""}


def test_error_sum_is_mean_of_per_run_totals():
    assert E.error_sum([_verdict(dup=1, omitted=1), _verdict(stale=1, irrelevant=1, misplaced=1, omitted=1)]) == 3.0
    assert E.error_sum([]) is None


def _preflight_calls(monkeypatch, stage3, fail_model=None):
    seen = []

    def fake(cands, cfg, stats=None, recent_titles=None):
        gemini = cfg.get("classify_provider") == "gemini"
        model = cfg["gemini_classify_model"] if gemini else cfg["model"]
        seen.append((cfg["classify_provider"], model, cfg["classify_fallback"], len(cands), cfg.get("classify_effort")))
        if model == fail_model:
            raise RuntimeError("404 model not found")
        return {}, ""

    monkeypatch.setattr(E, "STAGE3", stage3)
    monkeypatch.setattr(E, "classify", fake)
    _fake_judge(monkeypatch)
    return seen


def _fake_judge(monkeypatch, verdict=None, error=None):
    """심사 호출을 가짜로 바꾸고 호출 기록을 돌려준다."""
    calls = []

    def fake(system, shared, tail, schema, started=None):
        calls.append({"system": system, "shared": shared, "tail": tail, "schema": schema})
        if error is not None:
            raise error
        return (_verdict() if verdict is None else verdict), {"cost_usd": 0.01}

    monkeypatch.setattr(E, "_judge_call", fake)
    return calls


def test_preflight_calls_each_model_once_with_the_condition_settings(monkeypatch):
    seen = _preflight_calls(monkeypatch, E.select_set("claude").stage3)
    E.preflight({"model": "claude-sonnet-5-5", "classify_fallback": True})
    assert seen == [("gemini", "gemini-4-neon", False, 3, None),
                    ("anthropic", "claude-opus-5-6", False, 3, "high"),
                    ("anthropic", "claude-sonnet-5-6", False, 3, "high")]


def test_preflight_does_not_repeat_a_model_shared_by_conditions(monkeypatch):
    seen = _preflight_calls(monkeypatch, E.ALL_STAGE3)
    E.preflight({})
    models = [(p, m) for p, m, *_ in seen]
    assert len(models) == len(set(models)) and ("anthropic", "claude-sonnet-5-5") in models


def test_preflight_stops_before_collection_on_failure(monkeypatch):
    _preflight_calls(monkeypatch, E.select_set("claude").stage3, fail_model="claude-opus-5-6")
    with pytest.raises(SystemExit, match="claude-opus-5-6"):
        E.preflight({})


def test_run_stage3_passes_recent_titles(monkeypatch):
    got: dict = {}

    def fake(cands, cfg, stats=None, recent_titles=None):
        got.update(recent=recent_titles, cfg=cfg)
        return {"law_general": [cands[0]]}

    monkeypatch.setattr(E, "STAGE3", {"X": {"input": "H", "classify_provider": "gemini", "gemini_classify_model": "gemini-4-neon"}})
    monkeypatch.setattr(E, "classify", fake)
    art = _art("가")
    r = E.run_stage3("X", [art], {}, 1, recent=["어제 실린 기사"])
    assert got["recent"] == ["어제 실린 기사"] and "input" not in got["cfg"]
    assert r["sections_ids"] == {"law_general": [0]} and r["selected"] == [art["link"]] and "summary" not in r


# ---------------- 전체 흐름(모든 외부 호출을 가짜로) ----------------

def _fake_run(monkeypatch, tmp_path, eval_set, classify_fails=()):
    """main()을 API 없이 끝까지 돌린다. classify_fails: 실패시킬 (모델, 회차) 목록."""
    s = E.select_set(eval_set)
    log = {"stage2": [], "classify": [], "judge": []}
    for key in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"):
        monkeypatch.setenv(key, "x")
    for name, value in (("SET", s), ("STAGE2", s.stage2), ("STAGE3", s.stage3), ("E2E", s.e2e),
                        ("REPEATS", 2), ("OUT", tmp_path)):
        monkeypatch.setattr(E, name, value)
    monkeypatch.setattr(E, "preflight", lambda config: None)
    monkeypatch.setattr(E, "stage2_input",
                        lambda config, now, prod: ([_art(t) for t in "가나다라"], ["어제 실린 기사"] if prod else None))
    monkeypatch.setattr(E, "format_newsletter", lambda sections, config, now: "조판본")

    def dedupe2(cands, cfg, stats=None):
        log["stage2"].append(cfg["gemini_model"])
        stats.update(model=cfg["gemini_model"], input_tokens=1000, output_tokens=10, thinking_tokens=5,
                     duplicate_groups=[[0, 1]], stale_ids=[3], latency_s=1.0)
        return cands[:3]  # '라'를 뺀다

    seen_per_model: dict = {}
    counting = threading.Lock()  # 3단계는 여러 스레드에서 함께 돈다

    def classify(cands, cfg, stats=None, recent_titles=None):
        gemini = cfg.get("classify_provider") == "gemini"
        model = cfg["gemini_classify_model"] if gemini else cfg["model"]
        with counting:
            n = seen_per_model[model] = seen_per_model.get(model, 0) + 1
        log["classify"].append((model, len(cands), recent_titles))
        stats.update(model=model, input_tokens=1000, output_tokens=100, latency_s=2.0)
        if (model, n) in classify_fails or (model, "all") in classify_fails:
            raise RuntimeError("stop_reason=refusal")
        return {"law_general": [cands[0]], "rulings": [cands[1]]}

    def judge_call(system, shared, tail, schema, started=None):
        log["judge"].append((shared, tail, started is not None))
        if started is not None:
            started.set()
        meta = {"stop_reason": "end_turn", "input_tokens": 10, "output_tokens": 100, "cost_usd": 0.5,
                "cache_write_tokens": 2000 if started is not None else 0,
                "cache_read_tokens": 0 if started is not None else 2000}
        if schema is E.J2_SCHEMA:
            return {"group_verdicts": [{"group_index": 0, "same_event": True}],
                    "stale_verdicts": [{"id": 3, "truly_stale": True}], "missed_duplicate_groups": [], "notes": ""}, meta
        return _verdict(dup=1, omitted=1), meta

    monkeypatch.setattr(E, "gemini_content_dedupe", dedupe2)
    monkeypatch.setattr(E, "classify", classify)
    monkeypatch.setattr(E, "_judge_call", judge_call)
    return log


def test_claude_set_runs_end_to_end(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude")
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert log["stage2"] == ["gemini-4-hydrogen"]  # 2단계는 1회만
    assert sorted(c[0] for c in log["classify"]) == sorted(["gemini-4-neon", "claude-opus-5-6", "claude-sonnet-5-6"] * 2)
    assert all(n == 3 and recent == ["어제 실린 기사"] for _, n, recent in log["classify"])  # hydrogen 통과분 + 최근 제목
    assert len(log["judge"]) == 6  # 3단계 6건만 채점(2단계 판정은 채점하지 않는다)
    assert len({shared for shared, _, _ in log["judge"]}) == 1 and '"라"' not in log["judge"][0][0]
    assert sum(first for _, _, first in log["judge"]) == 1  # 같은 후보 목록 — 한 건만 먼저 보낸다
    assert [r["cond"] for r in report["stage3"]] == ["GN-medium", "O56-high", "S56-high"]
    assert all(r["error_sum"] == 2.0 and r["ok"] == 2 for r in report["stage3"])
    assert report["ref"] == "GN-medium" and report["stage3"][1]["overlap_vs_ref"] == 1.0
    assert (report["judge_cache_write_tokens"], report["judge_cache_read_tokens"]) == (2000, 10000)
    assert report["judge_cost_usd"] == 3.0 and report["failed_runs"] == []
    assert report["stage3_inputs"] == {"H": 3} and report["stage2_input"] == 4
    assert report["stage2"][0]["cond"] == "G-hydrogen" and report["stage2"][0]["kept"] == 3
    md = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "판정오류합" in md and "| O56-high | H |" in md
    assert (tmp_path / "newsletter_O56-high_2.txt").read_text(encoding="utf-8") == "조판본"
    assert not (tmp_path / "aborted.txt").exists()


def test_one_failed_run_is_reported_and_the_rest_are_judged(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude", classify_fails={("claude-opus-5-6", 2)})
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert len(log["judge"]) == 5
    opus = report["stage3"][1]
    assert (opus["runs"], opus["ok"], len(opus["errors"])) == (2, 1, 1)
    assert len(report["failed_runs"]) == 1 and "O56-high" in report["failed_runs"][0] and "refusal" in report["failed_runs"][0]
    assert "실패한 실행 1건" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_a_condition_with_no_successful_run_stops_before_judging(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude", classify_fails={("claude-opus-5-6", "all")})
    with pytest.raises(SystemExit):
        E.main()
    assert log["judge"] == []
    assert "O56-high" in (tmp_path / "aborted.txt").read_text(encoding="utf-8")


def test_failed_stage2_stops_before_stage3(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude")

    def broken(cands, cfg, stats=None):
        return cands  # 필터가 건너뛰어져 토큰 사용이 없다

    monkeypatch.setattr(E, "gemini_content_dedupe", broken)
    with pytest.raises(SystemExit):
        E.main()
    assert log["classify"] == [] and "G-hydrogen" in (tmp_path / "aborted.txt").read_text(encoding="utf-8")


def test_confirm_set_still_runs_end_to_end(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "confirm")
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert log["stage2"] == ["gemini-3.8-flash"] * 2  # 반복 횟수만큼
    assert [(m, n, recent) for m, n, recent in log["classify"] if m == "claude-opus-5-5"] == [("claude-opus-5-5", 4, None)] * 2
    assert len(log["judge"]) == 6 + 2  # 3단계 6건 + 2단계 2건
    assert [r["cond"] for r in report["stage3"]] == ["GN-medium", "raw-GN-medium", "raw-O-medium"]
    assert [r["input"] for r in report["stage3"]] == ["G", "raw", "raw"]
    assert report["stage3_inputs"] == {"G": 3, "raw": 4} and report["stage3_input"] == 3
    assert report["stage2"][0]["groups_correct"] == "2/2" and report["stage2"][0]["stale_correct"] == "2/2"


def test_stage2_set_judges_against_candidates_before_stage2(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "stage2")
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert sorted(log["stage2"]) == ["gemini-3.8-flash"] * 2 + ["gemini-4-hydrogen"] * 2
    stage3_judged = [shared for shared, tail, _ in log["judge"] if "편집 결과" in tail]
    assert len(stage3_judged) == 4 and all('"라"' in shared for shared in stage3_judged)  # 2단계 이전 전체 후보 기준
    assert [r["cond"] for r in report["stage3"]] == ["GN-after-flash", "GN-after-hydrogen"]
    assert report["stage3_inputs"] == {"G": 3, "H": 3}


# ---------------- 검토에서 나온 보완 ----------------

import yaml  # noqa: E402

FULL_STAGE3 = ["S-off", "S-low", "S-medium", "H-off", "O-medium", "F5-medium", "O5-medium", "GH-medium", "GN-medium",
               "raw-S-off", "raw-S-medium", "raw-O-medium", "raw-GN-medium"]


@pytest.mark.parametrize("name", [None, "", "full", "없는묶음"])
def test_full_set_keeps_its_thirteen_conditions(name):
    """새 묶음 때문에 기존 전체 묶음의 조건(=실행 비용)이 늘면 안 된다."""
    assert list(E.select_set(name).stage3) == FULL_STAGE3


def _step_env(workflow: str, run: str) -> dict:
    doc = yaml.safe_load((E.ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8"))
    for job in doc["jobs"].values():
        for step in job["steps"]:
            if step.get("run") == run:
                return step.get("env") or {}
    raise AssertionError(f"{workflow}에 '{run}' 단계가 없다")


def test_model_eval_gets_every_secret_the_production_generate_step_gets():
    """운영 생성 단계가 받는 키를 측정이 받지 못하면(예: 네이버 검색) 운영과 다른 후보로 재게 된다."""
    prod = {k: v for k, v in _step_env("newsletter.yml", "python -m src.main generate").items() if "secrets." in str(v)}
    assert {"GEMINI_API_KEY", "NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"} <= set(prod)
    got = _step_env("model-eval.yml", "python -m scripts.eval_models")
    assert {k: got.get(k) for k in prod} == prod


def test_missing_collection_keys():
    assert E.missing_collection_keys({}, {}) == ["NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"]
    assert E.missing_collection_keys({}, {"NAVER_CLIENT_ID": "a"}) == ["NAVER_CLIENT_SECRET"]
    assert E.missing_collection_keys({}, {"NAVER_CLIENT_ID": "a", "NAVER_CLIENT_SECRET": "b"}) == []
    assert E.missing_collection_keys({"naver_search": {"enabled": False}}, {}) == []  # 운영도 쓰지 않는 설정이면 필요 없다


def test_claude_set_stops_before_any_paid_call_without_the_naver_keys(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude")
    monkeypatch.delenv("NAVER_CLIENT_SECRET")
    checked = []
    monkeypatch.setattr(E, "preflight", lambda config: checked.append(1))
    with pytest.raises(SystemExit, match="NAVER_CLIENT_SECRET"):
        E.main()
    assert checked == [] and log == {"stage2": [], "classify": [], "judge": []}


def test_existing_sets_run_without_the_naver_keys(monkeypatch, tmp_path):
    _fake_run(monkeypatch, tmp_path, "confirm")
    monkeypatch.delenv("NAVER_CLIENT_ID")
    monkeypatch.delenv("NAVER_CLIENT_SECRET")
    E.main()
    assert (tmp_path / "report.json").exists()


def test_existing_sets_collect_without_naver_search_as_before(monkeypatch):
    """기존 묶음은 12-12 측정과 같은 후보 풀로 잰다 — 워크플로가 네이버 키를 넘겨도 네이버 검색을 쓰지 않는다."""
    calls = _record_pipeline(monkeypatch)
    config = {"naver_search": {"enabled": True, "max_pages": 5}}
    E.stage2_input(config, NOW, prod=False)
    assert calls[0] == ("collect", False)
    assert config["naver_search"]["enabled"] is True  # 넘겨받은 설정은 바꾸지 않는다
    calls.clear()
    E.stage2_input(config, NOW, prod=True)
    assert calls[0] == ("collect", True)


def test_report_counts_candidates_from_naver_search(monkeypatch, tmp_path):
    _fake_run(monkeypatch, tmp_path, "claude")
    arts = [{**_art("가"), "via": "naver"}, {**_art("나"), "via": "naver"}, _art("다"), _art("라")]
    monkeypatch.setattr(E, "stage2_input", lambda config, now, prod: (arts, ["어제 실린 기사"]))
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["stage2_input_naver"] == 2
    assert "네이버 검색 2건" in (tmp_path / "report.md").read_text(encoding="utf-8")


# --- 심사가 최근 발송 제목을 본다 ---

def test_judge_gets_recent_titles_and_the_rule_only_when_the_editor_got_them(monkeypatch):
    seen = _capture_judge_calls(monkeypatch)
    E.judge_stage3([ARTICLE], {"rulings": [0]}, {}, "2026-12-25")
    E.judge_stage3([ARTICLE], {"rulings": [0]}, {}, "2026-12-25", recent=[])
    E.judge_stage3([ARTICLE], {"rulings": [0]}, {}, "2026-12-25", recent=["어제 실린 기사"])
    (plain_sys, plain_shared, plain_tail), empty, (sys2, shared2, tail2) = seen
    assert empty == (plain_sys, plain_shared, plain_tail)  # 운영처럼 빈 목록은 없는 것과 같다
    assert "recently_sent" not in plain_sys and "recently_sent" not in plain_shared
    assert shared2.startswith(plain_shared) and "recently_sent" in shared2 and "어제 실린 기사" in shared2
    assert "recently_sent" in sys2 and sys2.replace(E.J3_RECENT_RULE, "") == plain_sys
    assert tail2 == plain_tail  # 호출마다 달라지는 부분에는 넣지 않는다(캐시)


def test_claude_set_judge_sees_recent_titles_and_other_sets_do_not(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude")
    E.main()
    assert all("어제 실린 기사" in shared for shared, _, _ in log["judge"])
    log = _fake_run(monkeypatch, tmp_path, "confirm")
    E.main()
    assert log["judge"] and not any("recently_sent" in shared for shared, _, _ in log["judge"])


# --- 심사 모델 사전 점검, 심사 전 저장, 채점 없는 실행 ---

def test_preflight_calls_the_judge_once_in_the_real_request_shape(monkeypatch):
    _preflight_calls(monkeypatch, E.select_set("claude").stage3)
    calls = _fake_judge(monkeypatch)
    E.preflight({})
    assert len(calls) == 1 and calls[0]["schema"] is E.J3_SCHEMA and "사전 점검" in calls[0]["shared"]


def test_preflight_stops_when_the_judge_call_fails(monkeypatch):
    _preflight_calls(monkeypatch, E.select_set("claude").stage3)
    _fake_judge(monkeypatch, error=RuntimeError("404 model not found"))
    with pytest.raises(SystemExit, match=f"{E.JUDGE_MODEL}.*404"):
        E.preflight({})


def test_preflight_stops_when_the_judge_answer_is_unusable(monkeypatch):
    _preflight_calls(monkeypatch, E.select_set("claude").stage3)
    _fake_judge(monkeypatch, verdict={})
    with pytest.raises(SystemExit, match=E.JUDGE_MODEL):
        E.preflight({})


def test_judge_verdict_is_empty_when_a_required_key_is_missing():
    msg = _msg("end_turn", '{"overall_score": 7}')
    assert E.judge_verdict(msg, required=("overall_score", "notes")) == {}
    assert E.judge_verdict(msg, required=("overall_score",)) == {"overall_score": 7}
    assert E.judge_verdict(_msg("end_turn", "[1, 2]"), required=("overall_score",)) == {}  # 객체가 아닌 응답


def test_judge_call_checks_the_schema_required_keys(monkeypatch):
    usage = SimpleNamespace(input_tokens=1, output_tokens=1, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    msg = SimpleNamespace(stop_reason="end_turn", usage=usage, content=[SimpleNamespace(type="text", text='{"a": 1}')])
    client = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: _FakeStream(iter(()), msg)))
    monkeypatch.setattr(E.anthropic, "Anthropic", lambda: client)
    assert E._judge_call("sys", "후보", "결과", {"type": "object", "required": ["a", "b"]})[0] == {}
    assert E._judge_call("sys", "후보", "결과", {"type": "object", "required": ["a"]})[0] == {"a": 1}


def test_stage3_results_are_saved_before_judging_and_no_scored_run_is_a_failure(monkeypatch, tmp_path):
    _fake_run(monkeypatch, tmp_path, "claude")
    on_disk = []

    def judge_call(system, shared, tail, schema, started=None):
        on_disk.append((tmp_path / "stage3_raw.json").exists() and (tmp_path / "newsletter_S56-high_1.txt").exists())
        raise RuntimeError("529 overloaded")

    monkeypatch.setattr(E, "_judge_call", judge_call)
    with pytest.raises(SystemExit, match="채점된 실행이 없"):
        E.main()
    assert len(on_disk) == 6 and all(on_disk)  # 심사가 시작되기 전에 3단계 결과가 남아 있다
    raw = json.loads((tmp_path / "stage3_raw.json").read_text(encoding="utf-8"))
    assert len(raw) == 6 and all(r["sections_ids"] and "_sections" not in r for r in raw)
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))  # 보고서는 남긴다
    assert len(report["unscored_runs"]) == 6 and all(r["ok"] == 0 for r in report["stage3"])


def test_one_failed_judge_call_leaves_only_that_run_unscored_in_the_report(monkeypatch, tmp_path):
    _fake_run(monkeypatch, tmp_path, "claude")
    working = E._judge_call
    count = {"n": 0}
    lock = threading.Lock()

    def flaky(system, shared, tail, schema, started=None):
        with lock:
            count["n"] += 1
            fail = count["n"] == 3
        if fail:
            raise RuntimeError("529 overloaded")
        return working(system, shared, tail, schema, started)

    monkeypatch.setattr(E, "_judge_call", flaky)
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert len(report["unscored_runs"]) == 1 and sorted(r["ok"] for r in report["stage3"]) == [1, 2, 2]
    assert "심사가 실패해 채점되지 않은 실행 1건" in (tmp_path / "report.md").read_text(encoding="utf-8")


# --- 먼저 보낸 심사 호출이 응답 전에 실패했을 때 ---

def test_run_judges_sends_the_next_one_first_when_the_head_ends_before_its_response_starts():
    """먼저 보낸 호출이 캐시를 쓰지 못하고 끝났는데 나머지를 한꺼번에 보내면 모두가 캐시 쓰기 값을 낸다."""
    events = []
    gate = threading.Event()

    def dead(started):
        events.append("dead")
        return "x"

    def second(started):
        assert started is not None
        events.append("second-start")
        gate.wait(2)
        events.append("second-signal")
        started.set()
        return "b"

    def third(started):
        assert started is None
        events.append("third-start")
        return "c"

    threading.Timer(0.2, gate.set).start()
    assert E.run_judges([("k", dead), ("k", second), ("k", third)]) == ["x", "b", "c"]
    assert events == ["dead", "second-start", "second-signal", "third-start"]


def test_run_judges_gives_up_going_first_after_three_tries():
    got = []

    def job(name):
        def run(started):
            got.append((name, started is not None))
            return name
        return run

    assert E.run_judges([("k", job(n)) for n in "abcde"]) == list("abcde")
    assert sorted(got) == [("a", True), ("b", True), ("c", True), ("d", False), ("e", False)]


# ---------------- 한 줄 요약 제거(2026-12-25 사용자 지시) ----------------

def test_judge_is_not_asked_about_a_summary():
    """3단계가 요약을 만들지 않으므로 심사도 요약을 받지 않고 채점하지 않는다."""
    assert not {"summary_factual", "summary_score"} & set(E.J3_SCHEMA["properties"])
    assert not {"summary_factual", "summary_score"} & set(E.J3_SCHEMA["required"])
    system = E.J3_SYSTEM.format(section_desc="", limits="", recent_rule=E.J3_RECENT_RULE)
    assert "daily_summary" not in system and "summary_" not in system
    assert E.J3_RECENT_RULE in system  # 최근 발송 규칙은 그대로 붙는다


def test_report_has_no_summary_column(monkeypatch, tmp_path):
    log = _fake_run(monkeypatch, tmp_path, "claude")
    E.main()
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert all("daily_summary" not in tail for _, tail, _ in log["judge"])
    assert all("summary" not in r for r in report["raw_stage3"])
    assert all(not {"summary_score", "summary_factual"} & set(r) for r in report["stage3"])
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "요약(5)" not in text and "## 3단계 분류\n" in text
    header = next(line for line in text.splitlines() if line.startswith("| 조건 | 입력 |"))
    rows = [line for line in text.splitlines() if line.startswith("| GN-medium |") or line.startswith("| O56-high |")]
    assert rows and all(line.count("|") == header.count("|") for line in rows)  # 머리와 행의 칸 수가 같다

