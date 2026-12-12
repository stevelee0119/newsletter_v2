"""Claude API 분류기 — 1회 호출로 섹션 배치 + 의미 중복 제거 + 중요도 정렬."""

from __future__ import annotations

import json
import logging
import time

import anthropic

from .dedupe import _content_excerpt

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
4. 과거 기사 탈락: content(본문 발췌)에 오늘이 아닌 명확한 과거 날짜가 사건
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
   상투적 문구는 쓰지 마라. 카카오톡 푸시 알림에 그대로 노출되는 문장이다."""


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


def classify(
    candidates: list[dict], config: dict, stats: dict | None = None
) -> tuple[dict[str, list[dict]], str]:
    """후보 기사를 섹션별로 배치해 ({section_key: [기사]}, daily_summary)를 반환.

    config 선택 키(없으면 기존 동작):
      classify_thinking: "off"(기본, 사고 끔) | "adaptive"(적응형 사고)
      classify_effort:   "low" | "medium" | "high" 등(output_config.effort, 미지정 시 모델 기본값)
      classify_max_tokens: 출력 한도(기본 8000; 사고를 켜면 사고 토큰도 여기에 포함됨)
    stats를 넘기면 모델·토큰·지연·사고 설정을 채운다(모델 비교 측정용).
    """
    limits = config.get("section_limits") or {}
    client = anthropic.Anthropic()

    articles_payload = [
        {
            "id": i,
            "title": a["title"],
            "source": a["source"],
            "keyword": a["keyword"],
            "content": _content_excerpt(a),
        }
        for i, a in enumerate(candidates)
    ]

    system = SYSTEM_PROMPT.format(
        section_desc=SECTION_DESC,
        limits=json.dumps(limits, ensure_ascii=False),
    )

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
                "content": "기사 목록:\n" + json.dumps(articles_payload, ensure_ascii=False),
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
