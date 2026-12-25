"""기사 엄선(curation)을 켜면 지시문이 달라지고, 꺼져 있으면 글자까지 그대로다.

꺼진 쪽이 그대로여야 하는 이유: 지시문은 이 프로그램을 불러 쓰는 실행과 함께 쓰는 코드라서, 여기서 문구가
바뀌면 받는 사람의 발송본이 예고 없이 달라진다.
"""
import json
from types import SimpleNamespace

from src import classify as K
from src import coverage as V

OLD_RULE = (
    "섹션별 기사 수 상한은 없다. 섹션 정의와 위 규칙(독자 관련성·중복·과거 기사)을 통과한 기사는 수와 관계없이 모두 싣고, "
    "통과하지 못한 기사는 섹션이 비더라도 싣지 않는다. 상한이 없어도 규칙 2(같은 사건은 1건만)는 섹션을 가리지 않고 "
    "엄격히 적용한다 — 출력 전에 전체 선정 기사를 다시 훑어 섹션을 달리해 같은 사건이 두 번 실리지 않았는지 확인하라."
)
ON = {"enabled": True, "total_limit": 60}
CURATED_CFG = {"curation": {"enabled": True, "total_limit": 60}}
RESULT = {k: [] for k in K.SECTION_KEYS}


def _cands():
    return [{"title": "기사", "link": "https://example.invalid/1", "source": "매체", "keyword": "군사법원",
             "description": "본문"}]


def test_rule_is_unchanged_when_curation_is_off():
    assert K._limits_rule({}) == OLD_RULE
    assert K._limits_rule({}, None) == OLD_RULE
    assert K._limits_rule({}, {"enabled": False, "total_limit": 0}) == OLD_RULE
    assert K._limits_rule({"rulings": 3}) == '섹션별 최대 기사 수: {"rulings": 3}'
    assert K._system({}) == K._system({}, {"enabled": False, "total_limit": 0})


def test_curated_rule_states_the_standard_and_the_total():
    rule = K._limits_rule({}, ON)
    for phrase in ("주요 뉴스", "관심 뉴스", "같은 쟁점", "60건", "규칙 12", "규칙 2"):
        assert phrase in rule, phrase
    assert "모두 싣" not in rule
    assert rule in K._system({}, ON)


def test_curated_rule_without_a_total_names_no_number():
    rule = K._limits_rule({}, {"enabled": True, "total_limit": 0})
    assert "주요 뉴스" in rule and "같은 쟁점" in rule
    assert "건을 넘기지" not in rule and "0건" not in rule


def test_curated_rule_keeps_section_limits_when_both_are_set():
    rule = K._limits_rule({"rulings": 3}, ON)
    assert '섹션별 최대 기사 수: {"rulings": 3}' in rule and "주요 뉴스" in rule


def _claude_system(monkeypatch, config):
    sent = {}

    def fake_create(client, call_kwargs, **extra):
        sent.update(call_kwargs)
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(RESULT))],
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    monkeypatch.setattr(K.anthropic, "Anthropic", lambda: object())
    monkeypatch.setattr(K, "_create", fake_create)
    K._classify_claude(_cands(), {"model": "claude-opus-5-6", **config})
    return sent["system"]


def _gemini_system(monkeypatch, config):
    sent = {}

    def generate_content(**kwargs):
        sent.update(kwargs["config"])
        return SimpleNamespace(text=json.dumps(RESULT), usage_metadata=None)

    from google import genai
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(genai, "Client", lambda **kw: SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    K._classify_gemini(_cands(), dict(config))
    return sent["system_instruction"]


def test_both_providers_send_the_curated_rule(monkeypatch):
    for system in (_claude_system(monkeypatch, CURATED_CFG), _gemini_system(monkeypatch, CURATED_CFG)):
        assert "주요 뉴스" in system and "60건" in system and OLD_RULE not in system


def test_providers_send_the_old_rule_by_default(monkeypatch):
    for config in ({}, {"curation": {"enabled": False, "total_limit": 60}}):
        for system in (_claude_system(monkeypatch, config), _gemini_system(monkeypatch, config)):
            assert OLD_RULE in system and "주요 뉴스" not in system


def _audit_args():
    sections = {"defense_general": [{"title": "실린 기사"}]}
    pool = [{"title": "새 주제", "source": "매체"}]
    return sections, pool, ["어제 기사"]


def test_coverage_prompt_is_unchanged_when_curation_is_off():
    args = _audit_args()
    assert V._prompt(*args) == V._prompt(*args, False)
    assert "꼭 알아야" not in V._prompt(*args)


def test_coverage_prompt_asks_for_major_topics_only_when_curated():
    args = _audit_args()
    curated = V._prompt(*args, True)
    assert "꼭 알아야 할 주요 주제만" in curated
    assert curated.replace(V.CURATED_LINE, "") == V._prompt(*args)  # 한 줄만 더해진다


def test_find_uncovered_passes_the_setting(monkeypatch):
    prompts = []
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(V, "_ask", lambda prompt, config: prompts.append(prompt) or [])
    sections, pool, recent = _audit_args()
    base = {"coverage_audit": {"enabled": True}}
    V.find_uncovered(sections, pool, base, recent)
    V.find_uncovered(sections, pool, {**base, **CURATED_CFG}, recent)
    assert "꼭 알아야" not in prompts[0] and "꼭 알아야 할 주요 주제만" in prompts[1]


def test_curated_rule_keeps_core_content_of_a_military_law_newsletter():
    """엄선 문구가 이 뉴스레터의 핵심 기사를 빼라고 읽히면 안 된다(독립 검토 지적).
    판결·결정과 군 사건·사고는 주요 뉴스로 명시하고, '같은 쟁점'은 좁게 본다 — 재판·수사가 다르면 별개다."""
    rule = K._limits_rule({}, {"enabled": True, "total_limit": 60})
    assert "법리적으로 의미 있는 판결·결정" in rule
    assert "군 사건·사고" in rule
    assert "군·법조와 무관한 일반 사건·사고" in rule and "(일반 사건·사고," not in rule
    assert "별개의 쟁점" in rule


def test_classify_and_coverage_audit_agree_on_military_incidents():
    """분류가 군 사건·사고를 빼고 주제 누락 점검이 되살리는 엇갈림이 없어야 한다 — 두 지시문 모두 주요 뉴스로 꼽는다."""
    assert "군 사건·사고" in V.CURATED_LINE
    assert "군 사건·사고" in K._limits_rule({}, {"enabled": True, "total_limit": 60})
