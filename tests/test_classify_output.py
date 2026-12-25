"""3단계 분류는 섹션별 기사만 낸다 — 한 줄 요약(daily_summary)은 만들지 않는다(2026-12-25 사용자 지시).

요약은 발송본에 실리지 않던 출력이었다. 지시문·응답 형식·응답 검사·호출부 어디에도 남지 않아야 한다.
"""
import ast
import json
from pathlib import Path
from types import SimpleNamespace

from src import classify as K

ROOT = Path(__file__).resolve().parent.parent


def test_schema_asks_only_for_sections():
    schema = K._schema()
    assert list(schema["properties"]) == list(K.SECTION_KEYS)
    assert schema["required"] == list(K.SECTION_KEYS)


def test_prompt_does_not_ask_for_a_summary():
    system = K._system({})
    assert "daily_summary" not in system
    assert "130자" not in system


def test_assemble_returns_sections_only():
    cands = [{"title": "가"}, {"title": "나"}]
    result = {**{k: [] for k in K.SECTION_KEYS}, K.SECTION_KEYS[0]: [1, 0, 1, 9]}
    sections = K._assemble(result, cands, {})
    assert isinstance(sections, dict) and list(sections) == list(K.SECTION_KEYS)
    assert sections[K.SECTION_KEYS[0]] == [cands[1], cands[0]]  # 중복 id·범위 밖 id는 버린다


def _gemini_client(payload: dict):
    response = SimpleNamespace(text=json.dumps(payload), usage_metadata=None)
    return SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kwargs: response))


def test_gemini_response_without_summary_is_accepted():
    payload = {k: [] for k in K.SECTION_KEYS}
    _, result = K._gemini_call(_gemini_client(payload), "gemini-4-neon", "MEDIUM", [{"title": "가", "source": "매체",
                               "keyword": "군사법원", "description": "본문"}], {})
    assert result == payload


def test_gemini_response_missing_a_section_is_still_an_error():
    payload = {k: [] for k in K.SECTION_KEYS[1:]}
    try:
        K._gemini_call(_gemini_client(payload), "gemini-4-neon", "MEDIUM", [{"title": "가", "source": "매체",
                       "keyword": "군사법원", "description": "본문"}], {})
    except K._GeminiResponseError as e:
        assert K.SECTION_KEYS[0] in str(e)
    else:
        raise AssertionError("섹션이 빠진 응답을 받아들였다")


def _classify_call_targets(path: Path) -> list[ast.expr]:
    """파일에서 classify(...) 호출 결과를 받는 대입문의 왼쪽."""
    targets = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if (fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")) == "classify":
                targets += node.targets
    return targets


def test_callers_take_one_value_from_classify():
    """classify()는 섹션 dict 하나를 돌려준다. 둘로 풀어 받으면 운영 실행이 그 줄에서 죽는다."""
    for rel in ("src/main.py", "scripts/eval_models.py"):
        targets = _classify_call_targets(ROOT / rel)
        assert targets, f"{rel}: classify() 호출을 찾지 못했다"
        assert all(isinstance(t, ast.Name) for t in targets), f"{rel}: classify() 결과를 여러 값으로 풀어 받는다"
