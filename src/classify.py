"""3단계 분류기 — 1회 호출로 섹션 배치 + 의미 중복 제거 + 중요도 정렬 + 요약(Claude 기본, Gemini 선택·Claude 대체)."""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import anthropic

from .dedupe import _content_excerpt, _published_hint

KST = timezone(timedelta(hours=9))

log = logging.getLogger(__name__)

SECTION_KEYS = [
    "special_counsel",
    "defense_general",
    "defense_nk_alliance",
    "defense_industry",
    "defense_intl_law",
    "law_assembly_gov",
    "law_general",
    "law_judiciary_agencies",
    "rulings",
    "schedules",
]

SECTION_DESC = """\
- special_counsel: 특검(특별검사) 수사·재판·관련 정치권 동향
- defense_general: 국방부·합참·각군·군 인사·군 사법/법무·병영 등 국방 일반
- defense_nk_alliance: 북한 동향, 한미동맹, 연합훈련, 주한미군, 주변국 군사 외교
- defense_industry: 방위사업청, 방산, 무기체계, 미래전·현대전 기술
- defense_intl_law: 해외 전쟁·분쟁, 국제법, ICC·ICJ 등 국제재판소
- law_assembly_gov: 국회(본회의·법사위·국방위·운영위 등), 대통령실, 정부 입법·정책
- law_general: 법무부·법제처·변협·로펌·리걸테크 등 법조계 일반
- law_judiciary_agencies: 법원·헌재·대검·검찰·경찰청·공수처·공소청·중수청 등 사법·수사기관 조직 동향
- rulings: 오늘의 주요 판결·결정 (대법원/헌재/하급심의 구체적 판결 내용)
- schedules: 오늘의 주요 일정 기사 (법조/국회/정치·정부/사회/인사 일정 정리 기사)"""

SYSTEM_PROMPT = """당신은 국방·법무 분야 일간 뉴스 브리핑의 편집장이다. 대한민국 군 법무 및 법조 종사자가 독자다.

기사 목록(id, 제목, 언론사, 검색 키워드)을 받아 아래 규칙으로 뉴스레터 섹션을 구성하라.

[섹션 정의]
{section_desc}

이 후보들은 이미 1차(제목 유사도)·2차(Gemini 본문 분석) 중복·과거 기사 필터를
거쳤지만, 두 필터 모두 완벽하지 않으므로 아래 규칙에서 같은 판단을 마지막
안전망으로 다시 한번 적용하라.

[규칙]
1. 각 기사를 가장 적합한 섹션 하나에만 배치하거나 탈락시킨다.
2. 같은 사건·발표를 다룬 기사는 제목이 서로 크게 다르더라도(예: 같은 사건의
   다른 측면─"OOO 조사"와 "OOO 피의자 출석"─을 다룬 제목, 인용구 위주 제목,
   요약 방식 차이 등) 반드시 1건만 남긴다. 검색 키워드(keyword)가 서로 달라
   수집된 기사(예: "특검"과 "대통령")라도 같은 인물·사건을 다루면 동일하게
   병합한다. content(본문 발췌)까지 반드시 참고해 실제로 같은 사건인지
   판단하라 — 제목만으로 판단이 애매하면 본문의 인물명·사건명·수치가 겹치는지
   확인한다. 남길 기사는 본문이 더 상세하거나 주요 언론사인 쪽을 택한다.
3. 독자와 무관한 기사(연예, 스포츠, 단순 주가·시황, 광고성, 지역 단신 등)는 탈락시킨다.
4. 과거 기사 탈락: published(원문 발행 시점, 있으면)가 오늘(KST)·전날이 아니면 탈락시킨다.
   published가 없으면 content(본문 발췌)에 오늘이 아닌 명확한 과거 날짜가 사건
   발생 시점으로 명시되어 있고, 그 사건에 대한 새로운 진전·반응·후속 내용
   없이 단순 재정리·재보도라면 탈락시킨다. 단순 배경 설명으로 과거를 언급하는
   기사, 오늘 나온 후속 진전·반응·분석 기사는 탈락 대상이 아니다. 애매하면
   탈락시키지 말고 남긴다(과탈락 방지).
5. 섹션 내 순서는 중요도(정책적 파급력, 독자 관련성) 순으로 정렬한다.
6. 섹션별 최대 기사 수: {limits}
7. 판결 기사(rulings)는 구체적 판결·결정 내용이 있는 기사만. 기관 동향은 law_judiciary_agencies로.
8. 결과는 섹션 키별 기사 id 배열(JSON)과 daily_summary 필드로 출력한다. 존재하지 않는 id를 만들지 마라.
9. daily_summary: 오늘 전체 기사 중 가장 중요한 흐름을 하나의 자연스러운 한국어 문장으로
   요약하라. 130자 이내, 구체적 사건·인물 중심으로 쓰고 "다양한 소식이 있었다" 같은
   상투적 문구는 쓰지 마라."""


def _schema() -> dict:
    props = {
        k: {"type": "array", "items": {"type": "integer"}} for k in SECTION_KEYS
    }
    props["daily_summary"] = {"type": "string"}
    return {
        "type": "object",
        "properties": props,
        "required": [*SECTION_KEYS, "daily_summary"],
        "additionalProperties": False,
    }


def _create(client, call_kwargs: dict, **extra):
    """스트리밍으로 호출해 최종 메시지를 받는다(사고를 켜고 출력 한도를 키워도 요청 시간 제한에 걸리지 않게)."""
    with client.messages.stream(**call_kwargs, **extra) as stream:
        return stream.get_final_message()


def _assemble(result: dict, candidates: list[dict], limits: dict) -> tuple[dict[str, list[dict]], str]:
    """모델 응답(섹션별 id 배열·daily_summary)을 기사 목록으로 조립한다(중복 id·범위 밖 id 제거, 섹션 상한 적용)."""
    sections: dict[str, list[dict]] = {}
    used: set[int] = set()
    for key in SECTION_KEYS:
        picked = []
        for i in result.get(key, []):
            if isinstance(i, int) and 0 <= i < len(candidates) and i not in used:
                picked.append(candidates[i])
                used.add(i)
        limit = limits.get(key)
        sections[key] = picked[:limit] if limit else picked
    daily_summary = str(result.get("daily_summary") or "").strip()
    return sections, daily_summary


def _articles_message(candidates: list[dict]) -> str:
    """LLM 입력 본문 — 오늘 날짜(KST)를 앞에 붙여 '오늘이 아닌 과거' 판단의 기준을 준다."""
    today = datetime.now(KST).strftime("%Y-%m-%d")
    return f"오늘(KST): {today}\n기사 목록:\n" + json.dumps(_payload(candidates), ensure_ascii=False)


def _payload(candidates: list[dict]) -> list[dict]:
    return [
        {
            "id": i,
            "title": a["title"],
            "source": a["source"],
            "keyword": a["keyword"],
            "published": _published_hint(a),
            "content": _content_excerpt(a),
        }
        for i, a in enumerate(candidates)
    ]


def _system(limits: dict) -> str:
    return SYSTEM_PROMPT.format(section_desc=SECTION_DESC, limits=json.dumps(limits, ensure_ascii=False))


def classify(
    candidates: list[dict], config: dict, stats: dict | None = None
) -> tuple[dict[str, list[dict]], str]:
    """후보 기사를 섹션별로 배치해 ({section_key: [기사]}, daily_summary)를 반환.

    config 선택 키(없으면 기존 동작 = Claude):
      classify_provider: "anthropic"(기본) | "gemini"
        gemini이면 gemini_classify_model(기본 gemini-4-neon)·gemini_classify_thinking_level(기본 MEDIUM)로
        먼저 시도하고, 키 없음·SDK 없음·API 오류·응답 이상이면 경고를 남기고 Claude 경로(model)로 대체한다
        (발송이 Gemini 장애에 막히지 않게).
      classify_fallback: true(기본) | false — false면 Gemini 실패 시 대체하지 않고 예외를 그대로 낸다
        (모델 측정처럼 '대체된 결과'가 곧 측정 실패인 경우용).
    Claude 경로 선택 키는 _classify_claude 참고.
    """
    if str(config.get("classify_provider") or "anthropic").lower() == "gemini":
        try:
            return _classify_gemini(candidates, config, stats)
        except Exception as e:  # 어떤 실패든 Claude로 대체한다
            if config.get("classify_fallback", True) is False:
                raise
            log.warning("Gemini 분류 실패 — Claude(%s)로 대체: %s", config.get("model"), str(e)[:300])
            if stats is not None:
                stats.clear()
                stats["fallback_from"] = config.get("gemini_classify_model", "gemini-4-neon")
                stats["fallback_reason"] = str(e)[:300]
    return _classify_claude(candidates, config, stats)


def _gemini_retryable(e: Exception) -> bool:
    """재시도 여부. HTTP 상태가 있는 오류는 429·5xx만 재시도하고(인증·요청 형식 4xx는 즉시 실패),
    상태가 없는 오류(네트워크·전송 오류, 차단·빈 응답, JSON·형식 이상)는 모두 재시도한다."""
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code == 429 or code >= 500
    return True


class _GeminiResponseError(RuntimeError):
    """Gemini 분류 응답이 비었거나 필드가 빠졌을 때."""


def _gemini_call(client, model: str, level: str, candidates: list[dict], limits: dict):
    response = client.models.generate_content(
        model=model,
        contents=_articles_message(candidates),
        config={
            "system_instruction": _system(limits),
            "response_mime_type": "application/json",
            "response_json_schema": _schema(),
            "thinking_config": {"thinking_level": level},
        },
    )
    try:
        text = response.text  # 안전성 차단 등으로 읽을 텍스트가 없으면 SDK가 예외를 낼 수 있다
    except Exception as e:
        raise _GeminiResponseError(f"Gemini 분류 응답 텍스트를 읽을 수 없음: {e}") from e
    if not text:
        raise _GeminiResponseError("Gemini 분류 응답이 비어 있습니다")
    try:
        result = json.loads(text)
    except json.JSONDecodeError as e:
        raise _GeminiResponseError(f"Gemini 분류 응답 JSON 오류: {e}") from e
    if not isinstance(result, dict):
        raise _GeminiResponseError(f"Gemini 분류 응답 루트가 객체가 아님: {type(result).__name__}")
    missing = [k for k in (*SECTION_KEYS, "daily_summary") if k not in result]
    if missing:
        raise _GeminiResponseError(f"Gemini 분류 응답에 필드 누락: {missing}")
    bad = [k for k in SECTION_KEYS if not isinstance(result[k], list)]
    if bad or not isinstance(result["daily_summary"], str):
        raise _GeminiResponseError(f"Gemini 분류 응답 필드 형식 오류: {bad or ['daily_summary']}")
    return response, result


def _classify_gemini(
    candidates: list[dict], config: dict, stats: dict | None = None
) -> tuple[dict[str, list[dict]], str]:
    """3단계를 Gemini로 실행한다(Claude와 같은 지시문·JSON 스키마·입력)."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 미설정")
    from google import genai

    limits = config.get("section_limits") or {}
    model = config.get("gemini_classify_model", "gemini-4-neon")
    level = str(config.get("gemini_classify_thinking_level") or "MEDIUM").upper()
    started = time.monotonic()
    # Client를 변수로 잡아 둔다: 체인 호출하면 Client가 먼저 회수되며 내부 HTTP 클라이언트가 닫혀
    # "Cannot send a request, as the client has been closed"로 실패한다(2026-12-12 확인 측정에서 발견).
    client = genai.Client(api_key=api_key)
    attempts = max(1, int(config.get("gemini_classify_attempts", 3)))
    delay = float(config.get("gemini_classify_retry_delay", 15))
    for attempt in range(1, attempts + 1):
        try:
            response, result = _gemini_call(client, model, level, candidates, limits)
            break
        except Exception as e:
            # 같은 모델로만 다시 시도한다(다른 모델로 대체하지 않음). 영구 오류(인증·요청 형식)는 바로 낸다.
            if attempt >= attempts or not _gemini_retryable(e):
                raise
            wait = delay * (2 ** (attempt - 1))
            log.warning("Gemini 분류 일시 오류 (시도 %d/%d) — %.0f초 후 재시도: %s", attempt, attempts, wait, str(e)[:200])
            time.sleep(wait)
    u = getattr(response, "usage_metadata", None)
    tokens = {
        "input_tokens": getattr(u, "prompt_token_count", 0) or 0,
        "output_tokens": (getattr(u, "candidates_token_count", 0) or 0) + (getattr(u, "thoughts_token_count", 0) or 0),
        "thinking_tokens": getattr(u, "thoughts_token_count", 0) or 0,
    }
    log.info(
        "분류 완료 (Gemini %s, 입력 %d건, 토큰 in=%d out=%d thinking=%d)",
        model, len(candidates), tokens["input_tokens"], tokens["output_tokens"], tokens["thinking_tokens"],
    )
    if stats is not None:
        stats.update(provider="gemini", model=model, thinking=f"level={level}", effort=level.lower(),
                     latency_s=round(time.monotonic() - started, 1), **tokens)
    return _assemble(result, candidates, limits)


def _classify_claude(
    candidates: list[dict], config: dict, stats: dict | None = None
) -> tuple[dict[str, list[dict]], str]:
    """Claude로 분류한다.

    config 선택 키(없으면 기존 동작):
      classify_thinking: "off"(기본, 사고 끔) | "adaptive"(적응형 사고)
      classify_effort:   "low" | "medium" | "high" 등(output_config.effort, 미지정 시 모델 기본값)
      classify_max_tokens: 출력 한도(기본 8000; 사고를 켜면 사고 토큰도 여기에 포함됨)
    stats를 넘기면 모델·토큰·지연·사고 설정을 채운다(모델 비교 측정용).
    """
    limits = config.get("section_limits") or {}
    client = anthropic.Anthropic()

    system = _system(limits)

    thinking_mode = str(config.get("classify_thinking") or "off").lower()
    effort = config.get("classify_effort")
    output_config: dict = {"format": {"type": "json_schema", "schema": _schema()}}
    if effort:
        output_config["effort"] = effort

    # API 호출 공통 파라미터 구성
    call_kwargs = {
        "model": config.get("model", "claude-haiku-4-5"),
        "max_tokens": int(config.get("classify_max_tokens") or 8000),
        "system": system,
        "output_config": output_config,
        "messages": [
            {
                "role": "user",
                "content": _articles_message(candidates),
            }
        ],
    }

    started = time.monotonic()
    if thinking_mode == "adaptive":
        used_thinking = "adaptive"
        response = _create(client, call_kwargs, thinking={"type": "adaptive"})
    else:
        # 최신 Claude 모델(claude-sonnet-5-5 등)은 사고 비활성화 시 {"type": "between_tools"}를 요구함
        # 모델 버전 간 호환성을 보장하기 위해 between_tools -> disabled -> 생략 순서로 폴백 처리
        try:
            used_thinking = "between_tools"
            response = _create(client, call_kwargs, thinking={"type": "between_tools"})
        except anthropic.BadRequestError as e:
            if "thinking" in str(e):
                log.warning("thinking={'type': 'between_tools'} 호출 실패, {'type': 'disabled'}로 재시도: %s", e)
                try:
                    used_thinking = "disabled"
                    response = _create(client, call_kwargs, thinking={"type": "disabled"})
                except anthropic.BadRequestError as e2:
                    if "thinking" in str(e2):
                        log.warning("thinking={'type': 'disabled'} 호출 실패, thinking 파라미터 제외 후 재시도: %s", e2)
                        used_thinking = "omitted"
                        response = _create(client, call_kwargs)
                    else:
                        raise
            else:
                raise
    if stats is not None:
        usage = response.usage
        stats.update(
            provider="anthropic",
            model=call_kwargs["model"],
            thinking=used_thinking,
            effort=effort,
            stop_reason=response.stop_reason,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            latency_s=round(time.monotonic() - started, 1),
        )

    if response.stop_reason == "refusal":
        raise RuntimeError("분류 요청이 거부되었습니다 (stop_reason=refusal)")

    text_blocks = [b.text for b in response.content if getattr(b, "type", None) == "text"]
    if not text_blocks:
        block_types = [getattr(b, "type", "?") for b in response.content]
        raise RuntimeError(
            "분류 응답에 텍스트 블록이 없습니다 "
            f"(stop_reason={response.stop_reason}, 블록 타입={block_types}, "
            f"토큰 in={response.usage.input_tokens} out={response.usage.output_tokens})"
        )
    text = text_blocks[0]
    result = json.loads(text)

    log.info(
        "분류 완료 (입력 %d건, 토큰 in=%d out=%d)",
        len(candidates), response.usage.input_tokens, response.usage.output_tokens,
    )

    return _assemble(result, candidates, limits)
