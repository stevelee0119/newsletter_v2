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
