"""AI 모델 비교 실측(발송 없음).

같은 날 수집한 후보 목록 하나로 2단계(Gemini 중복·과거 기사 필터)와 3단계(Claude 분류·요약)를
조건별로 실행하고, 상위 모델(심사 모델)이 결과를 모델명 없이 채점한다. 발송·커밋을 하지 않으며
산출물은 out/eval/ 에만 쓴다.

    python -m scripts.eval_models            # 전체 실행
    EVAL_REPEATS=1 python -m scripts.eval_models

필요 환경변수: ANTHROPIC_API_KEY, GEMINI_API_KEY
"""

from __future__ import annotations

import copy
import json
import logging
import os
import statistics
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import anthropic
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.classify import SECTION_DESC, SECTION_KEYS, _limits_rule, classify  # noqa: E402
from src.collect import collect_all, resolve_links  # noqa: E402
from src.dedupe import _content_excerpt, dedupe, gemini_content_dedupe  # noqa: E402
from src.format_newsletter import format_newsletter  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("eval")

KST = timezone(timedelta(hours=9))
OUT = ROOT / "out" / "eval"
REPEATS = int(os.environ.get("EVAL_REPEATS", "3"))
if not 1 <= REPEATS <= 5:  # 유료 호출 전에 반복 횟수를 제한한다(1회 실행 심사비만 수 달러)
    raise SystemExit(f"EVAL_REPEATS={REPEATS} — 1~5만 허용")
JUDGE_MODEL = os.environ.get("EVAL_JUDGE_MODEL", "claude-fable-5-2")
JUDGE_EFFORT = os.environ.get("EVAL_JUDGE_EFFORT", "high")

# 단가(USD / 100만 토큰, 입력·출력). Gemini 사고 토큰은 출력 단가로 과금된다.
PRICES = {
    "claude-sonnet-5-6": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.1, 0.5),
    "claude-opus-5-6": (4.0, 20.0),
    "claude-opus-5-5": (4.0, 20.0),
    "claude-fable-5-2": (8.0, 40.0),
    "claude-fable-5": (10.0, 50.0),
    "claude-opus-5": (5.0, 25.0),
    "gemini-4-neon": (3.0, 15.0),
    "gemini-3.8-flash": (0.75, 3.75),  # 2026-12-31까지. 이후 1.5/7.5
    "gemini-4-hydrogen": (1.5, 7.5),
}
# 캐시 읽기 단가의 입력 단가 대비 배율(표에 없는 모델은 0.1). 캐시 쓰기는 모든 모델 1.25배(5분 캐시).
CACHE_READ = {
    "claude-fable-5-2": 0.025, "claude-fable-5-1": 0.025,
    "claude-opus-5-6": 0.05, "claude-opus-5-5": 0.05, "claude-sonnet-5-6": 0.05, "claude-sonnet-5-5": 0.05,
}

ALL_STAGE2 = {
    "G-flash": {"gemini_model": "gemini-3.8-flash"},
    "G-hydrogen": {"gemini_model": "gemini-4-hydrogen"},
}
# 3단계 입력 종류("G"·"H")를 만드는 2단계 조건(1회차 결과를 쓴다)
S2_FOR_INPUT = {"G": "G-flash", "H": "G-hydrogen"}
_CLAUDE_56 = {"classify_provider": "anthropic", "classify_thinking": "adaptive", "classify_effort": "high", "classify_max_tokens": 64000}
ALL_STAGE3 = {
    # input: "G" = 2단계(G-flash #1) 통과 후보, "H" = 2단계(G-hydrogen #1) 통과 후보,
    #        "raw" = 2단계 생략(1단계 결과를 바로 3단계에)
    "S-off": {"input": "G", "classify_provider": "anthropic", "model": "claude-sonnet-5-5"},  # 현행
    "S-low": {"input": "G", "classify_provider": "anthropic", "model": "claude-sonnet-5-5", "classify_thinking": "adaptive", "classify_effort": "low", "classify_max_tokens": 32000},
    "S-medium": {"input": "G", "classify_provider": "anthropic", "model": "claude-sonnet-5-5", "classify_thinking": "adaptive", "classify_effort": "medium", "classify_max_tokens": 32000},
    "H-off": {"input": "G", "classify_provider": "anthropic", "model": "claude-haiku-5-5"},
    "O-medium": {"input": "G", "classify_provider": "anthropic", "model": "claude-opus-5-5", "classify_thinking": "adaptive", "classify_effort": "medium", "classify_max_tokens": 32000},
    # 상위 모델 후보(사용자 지시 2026-12-12: 모두 effort/사고 수준 중간)
    "F5-medium": {"input": "G", "classify_provider": "anthropic", "model": "claude-fable-5", "classify_thinking": "adaptive", "classify_effort": "medium", "classify_max_tokens": 32000},
    "O5-medium": {"input": "G", "classify_provider": "anthropic", "model": "claude-opus-5", "classify_thinking": "adaptive", "classify_effort": "medium", "classify_max_tokens": 32000},
    "GH-medium": {"input": "G", "classify_provider": "gemini", "gemini_classify_model": "gemini-4-hydrogen", "gemini_classify_thinking_level": "MEDIUM"},
    "GN-medium": {"input": "G", "classify_provider": "gemini", "gemini_classify_model": "gemini-4-neon", "gemini_classify_thinking_level": "MEDIUM"},
    # 2단계 생략 + 3단계 집중(사용자 지시 2026-12-12)
    "raw-S-off": {"input": "raw", "classify_provider": "anthropic", "model": "claude-sonnet-5-5"},
    "raw-S-medium": {"input": "raw", "classify_provider": "anthropic", "model": "claude-sonnet-5-5", "classify_thinking": "adaptive", "classify_effort": "medium", "classify_max_tokens": 32000},
    "raw-O-medium": {"input": "raw", "classify_provider": "anthropic", "model": "claude-opus-5-5", "classify_thinking": "adaptive", "classify_effort": "medium", "classify_max_tokens": 32000},
    "raw-GN-medium": {"input": "raw", "classify_provider": "gemini", "gemini_classify_model": "gemini-4-neon", "gemini_classify_thinking_level": "MEDIUM"},
    # Claude 5.6 후보(2026-12-25 사용자 지시): 사고를 끌 수 없고 effort 기본값이 medium이라 둘 다 명시한다
    "O56-high": {"input": "G", "model": "claude-opus-5-6", **_CLAUDE_56},
    "S56-high": {"input": "G", "model": "claude-sonnet-5-6", **_CLAUDE_56},
}


@dataclass(frozen=True)
class EvalSet:
    """측정 묶음 하나: 돌릴 조건과 흐름."""
    stage2: dict
    stage3: dict
    e2e: bool = False           # 3단계 심사를 2단계 이전 전체 후보 기준으로 한다
    judge_stage2: bool = True   # 2단계 판정(그룹·과거 기사)을 따로 채점한다
    stage2_once: bool = False   # 2단계를 반복하지 않고 1회만 돌린다
    prod_input: bool = False    # 2단계 입력을 운영(src/main.py generate)과 같은 순서로 만든다


def select_set(name: str | None) -> EvalSet:
    """EVAL_SET 값 → 측정 묶음. 모르는 값·빈 값은 전체 조건(full)."""
    if name == "confirm":  # Neon 확정 전 확인 측정(2026-12-12 사용자 결정 "Neon으로 가자")
        return EvalSet({"G-flash": ALL_STAGE2["G-flash"]},
                       {k: ALL_STAGE3[k] for k in ("GN-medium", "raw-GN-medium", "raw-O-medium")})
    if name == "stage2":
        # 2단계 flash 대 hydrogen 비교(2026-12-12 사용자 지시 "둘다진행").
        # 각 2단계 1회차 결과를 운영 3단계(Neon)에 넣고, 3단계 심사는 2단계 이전 전체 후보(raw) 기준으로 해
        # 2단계가 잘못 뺀 중요 기사(중요 누락)와 놓친 과거 기사(과거 잔존)가 점수에 들어가게 한다.
        neon = {k: v for k, v in ALL_STAGE3["GN-medium"].items() if k != "input"}
        return EvalSet(dict(ALL_STAGE2),
                       {"GN-after-flash": {"input": "G", **neon}, "GN-after-hydrogen": {"input": "H", **neon}}, e2e=True)
    if name == "claude":
        # 현행 Neon 대 Claude Opus 5.6·Sonnet 5.6(2026-12-25 사용자 지시). 질문이 3단계 모델이므로 2단계는
        # 운영 모델(hydrogen)로 1회만 돌려 세 조건이 같은 후보를 쓰고, 2단계 판정은 채점하지 않는다.
        return EvalSet({"G-hydrogen": ALL_STAGE2["G-hydrogen"]},
                       {k: {**ALL_STAGE3[k], "input": "H"} for k in ("GN-medium", "O56-high", "S56-high")},
                       judge_stage2=False, stage2_once=True, prod_input=True)
    return EvalSet(dict(ALL_STAGE2), dict(ALL_STAGE3))


SET = select_set(os.environ.get("EVAL_SET"))
STAGE2, STAGE3, E2E = SET.stage2, SET.stage3, SET.e2e


def cost(model: str, inp: int, out: int, cache_write: int = 0, cache_read: int = 0) -> float:
    """호출 비용(USD). inp는 캐시에 걸리지 않은 입력, cache_write·cache_read는 캐시에 쓰고 읽은 입력 토큰."""
    pin, pout = PRICES.get(model, (0.0, 0.0))
    billed_in = inp + cache_write * 1.25 + cache_read * CACHE_READ.get(model, 0.1)
    return round(billed_in * pin / 1e6 + out * pout / 1e6, 5)


def payload(cands: list[dict]) -> list[dict]:
    return [{"id": i, "title": a["title"], "source": a["source"], "keyword": a["keyword"],
             "content": _content_excerpt(a)} for i, a in enumerate(cands)]


# ---------------- 심사 ----------------

def judge_request(system: str, shared: str, tail: str, schema: dict) -> dict:
    """심사 요청 본문. shared(후보 목록)까지가 캐시되는 앞부분이고, tail(조건별 편집 결과)만 호출마다 다르다.

    한 번의 측정에서 심사 호출들은 수십만 토큰짜리 후보 목록이 같다. 앞부분이 글자 하나까지 같아야 캐시가
    읽히므로 호출마다 달라지는 내용은 tail에만 둔다.
    """
    return {
        "model": JUDGE_MODEL,
        "max_tokens": 64000,
        "system": system,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": JUDGE_EFFORT, "format": {"type": "json_schema", "schema": schema}},
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": shared, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": tail},
        ]}],
    }


def judge_verdict(msg) -> dict:
    """심사 응답의 채점 결과. 끝까지 오지 않았거나(거부·출력 한도·스키마 불일치) 읽을 수 없으면 빈 dict."""
    if msg.stop_reason != "end_turn":
        return {}
    texts = [b.text for b in msg.content if getattr(b, "type", None) == "text"]
    try:
        return json.loads(texts[-1]) if texts else {}
    except ValueError:
        return {}


def _judge_call(system: str, shared: str, tail: str, schema: dict,
                started: threading.Event | None = None) -> tuple[dict, dict]:
    """심사 모델을 한 번 부른다. started를 넘기면 응답 내용이 흘러나오기 시작할 때 알린다(캐시가 읽히는 시점)."""
    client = anthropic.Anthropic()
    with client.messages.stream(**judge_request(system, shared, tail, schema)) as stream:
        for event in stream:
            if started is not None and event.type == "content_block_start":
                started.set()
        msg = stream.get_final_message()
    u = msg.usage
    written = getattr(u, "cache_creation_input_tokens", 0) or 0
    read = getattr(u, "cache_read_input_tokens", 0) or 0
    meta = {"stop_reason": msg.stop_reason, "input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
            "cache_write_tokens": written, "cache_read_tokens": read,
            "cost_usd": cost(JUDGE_MODEL, u.input_tokens, u.output_tokens, written, read)}
    return judge_verdict(msg), meta


def run_judges(jobs: list, workers: int = 10) -> list:
    """심사 작업 (캐시 키, 함수(started)) 목록을 실행한다. 결과는 jobs 순서.

    동시에 보낸 요청은 서로가 쓰는 캐시를 읽지 못한다. 그래서 캐시 키(= 요청 앞부분)가 같은 묶음마다 하나를
    먼저 보내고, 그 응답이 흘러나오기 시작한 뒤(또는 그 작업이 끝난 뒤) 나머지를 보낸다.
    """
    results: list = [None] * len(jobs)
    groups: dict[str, list[int]] = {}
    for i, (key, _) in enumerate(jobs):
        groups.setdefault(key, []).append(i)

    def run_group(idxs: list[int]) -> None:
        started = threading.Event()

        def first():
            try:
                return jobs[idxs[0]][1](started)
            finally:
                started.set()  # 먼저 보낸 호출이 알리지 못하고 끝나도 나머지를 막지 않는다

        with ThreadPoolExecutor(max_workers=min(len(idxs), workers)) as ex:
            head = ex.submit(first)
            started.wait()
            rest = [ex.submit(jobs[i][1], None) for i in idxs[1:]]
            for i, f in zip(idxs, [head, *rest]):
                results[i] = f.result()

    if groups:
        with ThreadPoolExecutor(max_workers=len(groups)) as ex:
            list(ex.map(run_group, groups.values()))
    return results


def judged(r: dict, call) -> dict:
    """심사 결과를 실행 기록에 붙인다. 심사 호출이 실패하면 그 실행만 채점 없음으로 남긴다(보고서는 계속 만든다)."""
    try:
        r["judge"], r["judge_meta"] = call()
    except Exception as e:
        log.warning("심사 실패 %s #%s: %s", r.get("cond"), r.get("rep"), e)
        r["judge"], r["judge_meta"] = {}, {"error": str(e)[:500]}
    return r


J3_SCHEMA = {
    "type": "object",
    "properties": {
        "residual_duplicate_pairs": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
        "stale_selected_ids": {"type": "array", "items": {"type": "integer"}},
        "irrelevant_selected_ids": {"type": "array", "items": {"type": "integer"}},
        "misplaced": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "integer"}, "better_section": {"type": "string"}},
            "required": ["id", "better_section"], "additionalProperties": False}},
        "important_omitted_ids": {"type": "array", "items": {"type": "integer"}},
        "summary_factual": {"type": "boolean"},
        "summary_score": {"type": "integer"},
        "overall_score": {"type": "integer"},
        "notes": {"type": "string"},
    },
    "required": ["residual_duplicate_pairs", "stale_selected_ids", "irrelevant_selected_ids", "misplaced",
                 "important_omitted_ids", "summary_factual", "summary_score", "overall_score", "notes"],
    "additionalProperties": False,
}

J3_SYSTEM = """당신은 국방·법무 일간 뉴스 브리핑의 편집 품질 심사관이다. 독자는 대한민국 군 법무 및 법조 종사자다.
후보 기사 목록과, 어떤 편집자가 그중에서 골라 섹션에 배치한 결과를 받는다. 편집자가 누구인지는 알 수 없다.
편집 규칙(섹션 정의·규칙)에 비추어 오류만 엄격하게 세어라. 근거가 확실한 오류만 적고, 애매하면 적지 않는다.

[섹션 정의]
{section_desc}

[편집 규칙 요약]
- 각 기사는 가장 적합한 섹션 하나에만 둔다. 같은 사건·발표를 다룬 기사는 1건만 남긴다.
- 독자와 무관한 기사(연예, 스포츠, 단순 시황, 광고성, 지역 단신 등)는 뺀다.
- 본문상 과거 사건을 새 진전 없이 재보도한 기사는 뺀다(배경 설명·후속 진전은 과거 기사 아님).
- {limits} 섹션 안은 중요도 순.
- daily_summary는 가장 중요한 흐름을 130자 이내 한 문장으로, 사실에 맞게.

[채점 항목]
- residual_duplicate_pairs: 선정된 기사 중 같은 사건을 다룬 id 쌍
- stale_selected_ids: 선정된 기사 중 과거 기사 재보도
- irrelevant_selected_ids: 선정된 기사 중 독자와 무관한 기사
- misplaced: 선정된 기사 중 섹션이 명백히 틀린 것과 맞는 섹션 키
- important_omitted_ids: 선정되지 않았지만 독자에게 분명히 중요해 섹션 상한 안에서 빠지면 안 되는 기사(같은 사건의 다른 기사가 이미 선정됐으면 제외)
- summary_factual: 요약이 선정 기사 내용과 사실관계가 맞는가
- summary_score: 요약 품질 1~5
- overall_score: 편집 결과 전체 품질 1~10
- notes: 판단 근거 요약(3문장 이내)"""

J2_SCHEMA = {
    "type": "object",
    "properties": {
        "group_verdicts": {"type": "array", "items": {"type": "object", "properties": {
            "group_index": {"type": "integer"}, "same_event": {"type": "boolean"}},
            "required": ["group_index", "same_event"], "additionalProperties": False}},
        "stale_verdicts": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "integer"}, "truly_stale": {"type": "boolean"}},
            "required": ["id", "truly_stale"], "additionalProperties": False}},
        "missed_duplicate_groups": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}},
        "notes": {"type": "string"},
    },
    "required": ["group_verdicts", "stale_verdicts", "missed_duplicate_groups", "notes"],
    "additionalProperties": False,
}

J2_SYSTEM = """당신은 뉴스 중복·과거 기사 판정의 심사관이다. 후보 기사 목록과, 어떤 판정자가 내린
(1) 같은 사건으로 묶은 그룹과 (2) 과거 기사 재보도로 판정한 id를 받는다. 판정자는 알 수 없다.
- group_verdicts: 각 그룹(group_index는 0부터)이 실제로 같은 특정 사건·발표·판결을 다루는지
- stale_verdicts: 각 과거 기사 판정 id가 실제로 새 진전 없는 과거 사건 재보도인지(배경 설명·후속 진전이면 false)
- missed_duplicate_groups: 판정자가 묶지 않았지만 분명히 같은 사건을 다루는 id 그룹(확실한 것만)
- notes: 판단 근거 요약(3문장 이내)"""


def _shared(cands: list[dict], today: str) -> str:
    """심사 호출들이 함께 쓰는 앞부분(오늘 날짜·후보 목록)."""
    return f"오늘 날짜(KST): {today}\n\n후보 기사 목록:\n{json.dumps(payload(cands), ensure_ascii=False)}"


def judge_stage3(cands: list[dict], sections_ids: dict, summary: str, limits: dict, today: str,
                 started: threading.Event | None = None) -> tuple[dict, dict]:
    system = J3_SYSTEM.format(section_desc=SECTION_DESC, limits=_limits_rule(limits))
    tail = (f"\n\n편집 결과(섹션별 id, 중요도 순):\n{json.dumps(sections_ids, ensure_ascii=False)}\n\n"
            f"daily_summary: {summary}")
    return _judge_call(system, _shared(cands, today), tail, J3_SCHEMA, started)


def judge_stage2(cands: list[dict], groups: list, stale: list, today: str,
                 started: threading.Event | None = None) -> tuple[dict, dict]:
    tail = f"\n\n같은 사건 그룹: {json.dumps(groups)}\n과거 기사 판정 id: {json.dumps(stale)}"
    return _judge_call(J2_SYSTEM, _shared(cands, today), tail, J2_SCHEMA, started)


# ---------------- 실행 ----------------

def run_stage2(name: str, cands: list[dict], config: dict, rep: int) -> dict:
    cfg = {**config, **STAGE2[name], "gemini_content_filter": True}  # 측정에서는 필터를 반드시 실행
    stats: dict = {}
    kept = gemini_content_dedupe(copy.deepcopy(cands), cfg, stats)
    if "error" not in stats and not stats.get("input_tokens"):
        # 필터가 건너뛰어지면(SDK·설정 문제) 원본 후보가 그대로 돌아오므로 실패로 기록한다
        stats["error"] = "2단계 필터가 실행되지 않음(토큰 사용 0)"
    out = stats.get("output_tokens", 0) + stats.get("thinking_tokens", 0)
    stats["cost_usd"] = cost(stats.get("model", ""), stats.get("input_tokens", 0), out)
    return {"cond": name, "rep": rep, "kept": len(kept), "stats": stats, "kept_articles": kept}


def run_stage3(name: str, cands: list[dict], config: dict, rep: int) -> dict:
    spec = STAGE3[name]
    cfg = {**config, **{k: v for k, v in spec.items() if k != "input"}}
    stats: dict = {}
    idx = {id(a): i for i, a in enumerate(cands)}
    try:
        sections, summary = classify(cands, cfg, stats)
    except Exception as e:  # 한 조건 실패가 전체 측정을 멈추지 않게 기록만 한다
        log.warning("3단계 %s #%d 실패: %s", name, rep, e)
        return {"cond": name, "rep": rep, "error": str(e)[:500], "stats": stats}
    stats["cost_usd"] = cost(stats.get("model", ""), stats.get("input_tokens", 0), stats.get("output_tokens", 0))
    ids = {k: [idx[id(a)] for a in v] for k, v in sections.items()}
    return {"cond": name, "rep": rep, "sections_ids": ids, "summary": summary, "stats": stats,
            "selected": sorted({a["link"] for v in sections.values() for a in v}), "_sections": sections}


def preflight_gemini(config: dict) -> None:
    """수집·심사 비용을 쓰기 전에 Gemini 3단계 경로를 작은 입력으로 한 번 실제 호출해 본다."""
    gem = [n for n, sp in STAGE3.items() if str(sp.get("classify_provider", "")).lower() == "gemini"]
    if not gem:
        return
    spec = STAGE3[gem[0]]
    cfg = {**config, **{k: v for k, v in spec.items() if k != "input"}, "classify_fallback": False}
    dummy = [{"title": f"사전 점검 기사 {i}", "link": f"https://example.invalid/{i}", "source": "점검", "keyword": "점검",
              "summary": "모델 호출 사전 점검용 문장.", "content": "모델 호출 사전 점검용 문장.", "published": ""} for i in range(3)]
    stats: dict = {}
    try:
        classify(dummy, cfg, stats)
    except Exception as e:
        raise SystemExit(f"Gemini 사전 점검 실패({spec.get('gemini_classify_model')}) — 측정 중단: {e}")
    log.info("Gemini 사전 점검 통과: %s, 입력 %s/출력 %s 토큰",
             stats.get("model"), stats.get("input_tokens"), stats.get("output_tokens"))


def jaccard(a: list, b: list) -> float:
    sa, sb = set(a), set(b)
    return round(len(sa & sb) / len(sa | sb), 3) if sa | sb else 1.0


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 3) if xs else None


def main() -> None:
    for key in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        if not os.environ.get(key):
            raise SystemExit(f"{key} 미설정 — 측정 불가")
    OUT.mkdir(parents=True, exist_ok=True)
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    # 측정에서는 대체 경로를 끈다: Gemini 조건이 Claude로 대체되면 그 조건은 측정되지 않은 것이다.
    config["classify_fallback"] = False
    preflight_gemini(config)
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    limits = config.get("section_limits") or {}

    # 수집 → 1단계(제목 유사도) → 본문 수집: 모든 조건이 같은 입력을 쓴다.
    articles = collect_all(config)
    pre2 = dedupe(articles, config)
    resolve_links(pre2)
    (OUT / "candidates_stage2_input.json").write_text(
        json.dumps(payload(pre2), ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("2단계 입력 후보 %d건", len(pre2))

    # 2단계: 조건 × 반복
    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, a in enumerate(pre2):  # 2단계 이전 위치를 기사에 새겨 둔다(링크가 겹쳐도 원래 후보로 되돌리기 위함)
            a["_eval_idx"] = i
        s2 = list(ex.map(lambda t: run_stage2(t[0], pre2, config, t[1]),
                         [(n, r) for n in STAGE2 for r in range(1, REPEATS + 1)]))
    # 3단계 공통 입력: 현행 경로(flash 1회차) 결과
    base = next(r for r in s2 if r["cond"] == "G-flash" and r["rep"] == 1)
    hbase = next((r for r in s2 if r["cond"] == "G-hydrogen" and r["rep"] == 1), None)
    for b in (base, hbase if E2E else None):
        if b and "error" in b["stats"]:  # 2단계가 실패하면 원본 후보가 그대로 돌아와 3단계 입력이 오염된다
            (OUT / "aborted.txt").write_text(f"{b['cond']} #1: {b['stats']['error']}", encoding="utf-8")
            raise SystemExit(f"2단계 {b['cond']} #1 실패 — 측정 중단: {b['stats']['error']}")
    cands = base["kept_articles"]
    (OUT / "candidates_stage3_input.json").write_text(
        json.dumps(payload(cands), ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("3단계 입력 후보 %d건 (G-flash #1 결과)", len(cands))
    if E2E:
        (OUT / "candidates_stage3_input_hydrogen.json").write_text(
            json.dumps(payload(hbase["kept_articles"]), ensure_ascii=False, indent=1), encoding="utf-8")
        log.info("3단계 입력 후보 %d건 (G-hydrogen #1 결과)", len(hbase["kept_articles"]))

    with ThreadPoolExecutor(max_workers=8) as ex:
        inputs = {"G": cands, "raw": pre2, "H": hbase["kept_articles"] if hbase else []}
        s3 = list(ex.map(lambda t: run_stage3(t[0], inputs[STAGE3[t[0]]["input"]], config, t[1]),
                         [(n, r) for n in STAGE3 for r in range(1, REPEATS + 1)]))

    # 심사 전 차단: 오류·대체가 난 조건이 있으면 심사 비용을 쓰지 않고 멈춘다.
    bad = [f"{r['cond']}#{r['rep']}: {r.get('error') or r['stats'].get('fallback_reason')}"
           for r in s3 if "error" in r or r["stats"].get("fallback_from")]
    if bad:
        (OUT / "aborted.txt").write_text("\n".join(bad), encoding="utf-8")
        raise SystemExit("3단계 조건 실패 — 심사 생략하고 중단:\n" + "\n".join(bad))

    # 심사(모델명 비공개)
    def j3(r):
        if "error" in r:
            return r
        kind = STAGE3[r["cond"]]["input"]
        if E2E:  # 2단계 이전 전체 후보 기준으로 채점(2단계가 뺀 기사도 심사가 본다)
            used = inputs[kind]
            ids = {k: [used[i]["_eval_idx"] for i in v] for k, v in r["sections_ids"].items()}
            v, meta = judge_stage3(pre2, ids, r["summary"], limits, today)
        else:
            src = pre2 if kind == "raw" else cands
            v, meta = judge_stage3(src, r["sections_ids"], r["summary"], limits, today)
        r["judge"], r["judge_meta"] = v, meta
        return r

    def j2(r):
        st = r["stats"]
        if "error" in st:
            return r
        v, meta = judge_stage2(pre2, st.get("duplicate_groups", []), st.get("stale_ids", []), today)
        r["judge"], r["judge_meta"] = v, meta
        return r

    with ThreadPoolExecutor(max_workers=6) as ex:
        s3 = list(ex.map(j3, s3))
        s2 = list(ex.map(j2, s2))

    # 조판본 저장(사람 검토용)
    for r in s3:
        if "_sections" in r:
            (OUT / f"newsletter_{r['cond']}_{r['rep']}.txt").write_text(
                format_newsletter(r.pop("_sections"), config, now), encoding="utf-8")
    for r in s2:
        r.pop("kept_articles", None)

    ref = next((r for r in s3 if r["cond"] == "S-off" and r["rep"] == 1 and "selected" in r), None)
    g_flash_cost = mean([r["stats"].get("cost_usd") for r in s2 if r["cond"] == "G-flash"]) or 0
    s2_cost = {"G": g_flash_cost, "raw": 0,
               "H": mean([r["stats"].get("cost_usd") for r in s2 if r["cond"] == "G-hydrogen"]) or 0}
    rows3 = []
    for name in STAGE3:
        rs = [r for r in s3 if r["cond"] == name]
        ok = [r for r in rs if "selected" in r and r.get("judge")]
        j = [r["judge"] for r in ok]
        stab = jaccard(rs[0]["selected"], rs[1]["selected"]) if len(rs) >= 2 and all("selected" in r for r in rs[:2]) else None
        rows3.append({
            "cond": name, "runs": len(rs), "ok": len(ok), "errors": [r.get("error") for r in rs if "error" in r],
            "thinking": [r["stats"].get("thinking") for r in rs],
            "fallbacks": sum(1 for r in rs if r["stats"].get("fallback_from")),
            "input": STAGE3[name]["input"],
            "cost_usd": mean([r["stats"].get("cost_usd") for r in rs]),
            "pipeline_cost_usd": round((mean([r["stats"].get("cost_usd") for r in rs]) or 0)
                                       + s2_cost[STAGE3[name]["input"]], 5),
            "latency_s": mean([r["stats"].get("latency_s") for r in rs]),
            "input_tokens": mean([r["stats"].get("input_tokens") for r in rs]),
            "output_tokens": mean([r["stats"].get("output_tokens") for r in rs]),
            "selected": mean([len(r["selected"]) for r in ok]),
            "dup": mean([len(x["residual_duplicate_pairs"]) for x in j]),
            "stale": mean([len(x["stale_selected_ids"]) for x in j]),
            "irrelevant": mean([len(x["irrelevant_selected_ids"]) for x in j]),
            "misplaced": mean([len(x["misplaced"]) for x in j]),
            "omitted": mean([len(x["important_omitted_ids"]) for x in j]),
            "summary_factual": [x["summary_factual"] for x in j],
            "summary_score": mean([x["summary_score"] for x in j]),
            "overall_score": mean([x["overall_score"] for x in j]),
            "stability_jaccard": stab,
            "overlap_vs_S-off#1": mean([jaccard(r["selected"], ref["selected"]) for r in ok]) if ref else None,
        })
    rows2 = []
    for name in STAGE2:
        rs = [r for r in s2 if r["cond"] == name and r.get("judge")]
        gv = [g for r in rs for g in r["judge"]["group_verdicts"]]
        sv = [s for r in rs for s in r["judge"]["stale_verdicts"]]
        rows2.append({
            "cond": name, "runs": len([r for r in s2 if r["cond"] == name]),
            "cost_usd": mean([r["stats"].get("cost_usd") for r in rs]),
            "latency_s": mean([r["stats"].get("latency_s") for r in rs]),
            "input_tokens": mean([r["stats"].get("input_tokens") for r in rs]),
            "output_tokens": mean([r["stats"].get("output_tokens") for r in rs]),
            "thinking_tokens": mean([r["stats"].get("thinking_tokens") for r in rs]),
            "kept": mean([r["kept"] for r in rs]),
            "groups": mean([len(r["stats"].get("duplicate_groups", [])) for r in rs]),
            "groups_correct": f"{sum(g['same_event'] for g in gv)}/{len(gv)}",
            "stale": mean([len(r["stats"].get("stale_ids", [])) for r in rs]),
            "stale_correct": f"{sum(s['truly_stale'] for s in sv)}/{len(sv)}",
            "missed_groups": mean([len(r["judge"]["missed_duplicate_groups"]) for r in rs]),
            "errors": [r["stats"].get("error") for r in s2 if r["cond"] == name and r["stats"].get("error")],
        })
    judge_cost = round(sum((r.get("judge_meta") or {}).get("cost_usd", 0) for r in s3 + s2), 4)
    report = {"date": today, "repeats": REPEATS, "judge_model": JUDGE_MODEL, "judge_effort": JUDGE_EFFORT,
              "stage2_input": len(pre2), "stage3_input": len(cands), "judge_cost_usd": judge_cost,
              "stage2": rows2, "stage3": rows3, "raw_stage2": s2, "raw_stage3": s3}
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"# 모델 비교 실측 {today} (반복 {REPEATS}회, 심사 {JUDGE_MODEL}/{JUDGE_EFFORT})", "",
             f"2단계 입력 {len(pre2)}건, 3단계 입력 G={len(cands)}건(G-flash #1 결과)"
             + (f" / raw={len(pre2)}건(2단계 생략)" if any(v["input"] == "raw" for v in STAGE3.values()) else "")
             + (f" / H={len(inputs['H'])}건(G-hydrogen #1 결과, 3단계 심사는 2단계 이전 전체 후보 기준)" if E2E else "") + ". "
             + f"심사 비용 ${judge_cost}. 무관·중복·과거·섹션오류·중요누락은 심사 모델이 센 평균 건수(낮을수록 좋음).", "",
             "## 3단계 분류·요약", "",
             "| 조건 | 입력 | 3단계$ | 2+3단계$ | 지연s | 출력tok | 선정 | 중복 | 과거 | 무관 | 섹션오류 | 중요누락 | 요약(5) | 종합(10) | 반복일치 | 현행일치 | 오류 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows3:
        lines.append(f"| {r['cond']} | {r['input']} | {r['cost_usd']} | {r['pipeline_cost_usd']} | {r['latency_s']} | {r['output_tokens']} | {r['selected']} | {r['dup']} | "
                     f"{r['stale']} | {r['irrelevant']} | {r['misplaced']} | {r['omitted']} | {r['summary_score']} | "
                     f"{r['overall_score']} | {r['stability_jaccard']} | {r['overlap_vs_S-off#1']} | {len(r['errors'])} |")
    lines += ["", "## 2단계 중복·과거 기사 필터", "",
              "| 조건 | 비용$ | 지연s | 입력tok | 출력tok | 사고tok | 남김 | 그룹 | 그룹정답 | 과거 | 과거정답 | 놓친그룹 | 오류 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows2:
        lines.append(f"| {r['cond']} | {r['cost_usd']} | {r['latency_s']} | {r['input_tokens']} | {r['output_tokens']} | "
                     f"{r['thinking_tokens']} | {r['kept']} | {r['groups']} | {r['groups_correct']} | {r['stale']} | "
                     f"{r['stale_correct']} | {r['missed_groups']} | {len(r['errors'])} |")
    (OUT / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
