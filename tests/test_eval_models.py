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
    models = {spec[k] for table in (E.ALL_STAGE2, E.ALL_STAGE3) for spec in table.values()
              for k in ("model", "gemini_model", "gemini_classify_model") if k in spec}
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
    specs = [s for s in E.ALL_STAGE3.values() if s.get("model") in CLAUDE_56]
    assert specs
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
    E.judge_stage3([ARTICLE], {"law_general": [0]}, "요약 A", {}, "2026-12-25")
    E.judge_stage3([ARTICLE], {"rulings": [0]}, "요약 B", {}, "2026-12-25")
    (sys1, shared1, tail1), (sys2, shared2, tail2) = seen
    assert sys1 == sys2 and shared1 == shared2 and tail1 != tail2
    assert "2026-12-25" in shared1 and "군사법원 판결" in shared1
    assert "요약 A" in tail1 and "law_general" in tail1 and "요약 A" not in shared1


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
