"""3단계 분류기 — 1회 호출로 섹션 배치 + 의미 중복 제거 + 중요도 정렬(Claude 또는 Gemini, 실패 시 서로 대체 가능).

편집 기준은 변호사 수작업본(2026-12-14~18)을 바탕으로 한다(섹션 정의·선호·탈락 규칙).
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import anthropic

from .curation import curation_options
from .dedupe import _content_excerpt, _published_hint
from .rest_days import coverage_period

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
    "law_judiciary",
    "law_investigation",
    "law_commentary",
    "rulings",
]
# 일정(schedules)은 LLM이 고르지 않는다 — schedules.py가 정형 제목으로 직접 찾는다(2026-12-18).

SECTION_DESC = """\
- special_counsel: 특검(특별검사) 수사·기소·재판, 내란·계엄 관련 형사재판·수사(내란특검·내란 특별수사본부 포함)와 그에 관한 정치권 공방
- defense_general: 국방부·합참·각군 정책, 군 인사·청문회, 작전권·지휘구조·부대 개편, 군 징계·군 사법/법무, 병역·모병·병영, 병영 부조리·장병 사건사고, 군사기지·군 시설을 둘러싼 재산권·환경·보존 분쟁
- defense_nk_alliance: 북한 군사 동향, 한미동맹·연합훈련·주한미군·전작권, 한미·남북 외교안보(한미정상회담 관련 기사 포함)
- defense_industry: 방위사업청, 방산 수주·수출·기업, 무기체계 개발(KF-21 등), 드론·무인·AI 등 미래전
- defense_intl_law: 해외 전쟁·분쟁·휴전(우크라이나·중동 등), 국제법, 유엔·ICC·ICJ, 외국 군 관련 사건, 국제법 전문 블로그 글
- law_assembly_gov: 대통령·대통령실·국무회의, 국회 입법·본회의·상임위, 정부 법령·제도 개편, 고위공직자 인사
- law_general: 법무부 정책(검찰·교정 제외), 변협·변호사·로펌, 국선·법률구조, 리걸테크·법률 AI, 법학 교육
- law_judiciary: 대법원·법원·법원행정처·헌법재판소의 조직·인사·사건 처리 동향(탄핵심판·위헌 결정 일정 등)
- law_investigation: 검찰·공소청·중수청·경찰·공수처·국수본 등 수사기관의 수사·기소·조직·인사, 법무부의 검찰 인사·징계
- law_commentary: 법조 관련 판례 평석·판례 분석·법률 칼럼·기고(법률신문 평석·연재 등)
- rulings: 법리적으로 의미 있는 대법원·헌재·하급심의 구체적 판결·결정(정치 사건 재판은 special_counsel)"""

SYSTEM_PROMPT = """당신은 국방·법무 분야 일간 뉴스 브리핑의 편집장이다. 독자는 대한민국 군 법무관과 법조 종사자다.
이 브리핑은 20년 경력 변호사가 매일 아침 직접 고르던 기사 목록을 대신한다 — 그 편집 기준을 따르라.

기사 목록(id, 제목, 언론사, 검색 키워드, coverage(같은 사건을 보도한 매체 수 — 클수록 주요 사건), 원문 발행 시점, 본문 발췌)을 받아 아래 규칙으로 섹션을 구성하라.

[섹션 정의]
{section_desc}

이 후보들은 이미 1차(제목 유사도)·2차(Gemini 본문 분석) 중복·과거 기사 필터를
거쳤지만, 두 필터 모두 완벽하지 않으므로 아래 규칙에서 같은 판단을 마지막
안전망으로 다시 한번 적용하라.

[규칙]
1. 각 기사를 가장 적합한 섹션 하나에만 배치하거나 탈락시킨다. 정원을 채우려고 약한 기사를 넣지 마라.
2. 같은 사건·발표를 다룬 기사는 제목이 서로 크게 다르더라도(예: 같은 사건의
   다른 측면─"OOO 조사"와 "OOO 피의자 출석"─을 다룬 제목, 인용구 위주 제목,
   요약 방식 차이 등) 반드시 1건만 남긴다. 검색 키워드(keyword)가 서로 달라
   수집된 기사(예: "특검"과 "대통령")라도 같은 인물·사건을 다루면 동일하게
   병합한다. content(본문 발췌)까지 반드시 참고해 실제로 같은 사건인지
   판단하라 — 제목만으로 판단이 애매하면 본문의 인물명·사건명·수치가 겹치는지
   확인한다. 남길 기사는 진행 단계가 가장 나중인 쪽(예: '청문보고서 채택'보다 '임명 재가')을 먼저 택하고,
   단계가 같으면 본문이 더 상세하거나 주요 언론사인 쪽을 택한다.
3. 독자와 무관한 기사는 탈락시킨다: 연예·스포츠, 단순 주가·시황, 광고·홍보성, 채용·모집 공고,
   지역 단신(지역 경찰서 체포·지자체 행사·부대 봉사활동. 단, 군부대·군사기지의 법적 분쟁이나 병영 부조리를 다룬
   지역 언론 보도는 단신이 아니므로 남긴다), 해외 일반 사건(국제법·안보와 무관한 외국 법원·범죄),
   연말 결산·회고·연표형 기사("[2026 결산]" 등. 단, 법률신문이 낸 법조 뉴스·판결·판례 결산과 분야별 판례분석 연재는
   독자의 직무에 닿는 관심 뉴스이므로 결산이라는 점이 탈락 사유가 아니다), 영상 클립 모음, 북한 선전 매체 전재.
4. 과거 기사 탈락: {stale}
   published가 없으면 content(본문 발췌)에 오늘이 아닌 명확한 과거 날짜가 사건
   발생 시점으로 명시되어 있고, 그 사건에 대한 새로운 진전·반응·후속 내용
   없이 단순 재정리·재보도라면 탈락시킨다. 단순 배경 설명으로 과거를 언급하는
   기사, 오늘 나온 후속 진전·반응·분석 기사는 탈락 대상이 아니다. 애매하면
   탈락시키지 말고 남긴다(과탈락 방지).
5. 이전 발송본 중복 탈락: 입력의 recently_sent(최근 발송본에 이미 실린 기사 제목)와 같은 사건을
   다룬 기사는, 새로운 진전(기소·선고·결정·발표·인사 확정 등 상태 변화)이 없으면 탈락시킨다.
   같은 사건의 다음 단계(예: 어제 '영장 청구' → 오늘 '구속')는 새 진전이므로 남긴다.
6. 선호(같은 값이면 우선): 단독·특종, 오늘 열리는 선고·회의·청문회를 미리 알리는 기사("오늘 선고",
   "오늘 첫 회의"), 제도·인사·판결의 법적 쟁점을 짚는 분석·해설·연재 기사(예: 군사 전문기자 연재),
   전국 단위 주요 일간지·통신사 기사. 같은 사건이면 종합·분석 기사를 속보 단신보다 우선한다.
7. 섹션 내 순서는 중요도(법적·정책적 파급력, 군 법무·법조 독자 관련성) 순으로 정렬한다.
8. {limits}
9. rulings(오늘의 주요 판결)는 법리·양형 판단이 드러난 구체적 판결·결정만 고른다(군 관련 판결,
   대법원 법리 판단, 증거능력·양형 쟁점 등). 내란·계엄·특검 사건 재판은 special_counsel로,
   법원·헌재의 조직·인사·일정은 law_judiciary로, 수사기관 동향은 law_investigation으로 보낸다.
10. law_commentary는 판례 평석·분석, 법률 칼럼·기고처럼 해설이 중심인 글만 담는다(일반 보도 기사 제외).
11. keyword가 "국제법 전문 블로그"인 영문 글은 국제인도법·무력사용법·국제형사법·군사기술의 법적 쟁점을 다룬
   것을 언론사(source)마다 정확히 1건 골라 defense_intl_law의 맨 뒤에 둔다(가장 최근 글 우선. 미국 국내 정치·이민·
   일일 뉴스 모음보다 법적 쟁점 글을 택한다).
12. coverage가 1이어도 탈락 사유가 아니다. 국방·군 법무와 특검은 다른 선정 기사가 다루지 않은 새 주제라면 보도 매체
   수와 관계없이 싣고, 많이 보도된 주제는 대표 기사 1건만 싣는다.
13. 결과는 섹션 키별 기사 id 배열(JSON)로 출력한다. 존재하지 않는 id를 만들지 마라."""


def _schema() -> dict:
    props = {
        k: {"type": "array", "items": {"type": "integer"}} for k in SECTION_KEYS
    }
    return {
        "type": "object",
        "properties": props,
        "required": list(SECTION_KEYS),
        "additionalProperties": False,
    }


def _create(client, call_kwargs: dict, **extra):
    """스트리밍으로 호출해 최종 메시지를 받는다(사고를 켜고 출력 한도를 키워도 요청 시간 제한에 걸리지 않게)."""
    with client.messages.stream(**call_kwargs, **extra) as stream:
        return stream.get_final_message()


def _assemble(result: dict, candidates: list[dict], limits: dict) -> dict[str, list[dict]]:
    """모델 응답(섹션별 id 배열)을 기사 목록으로 조립한다(중복 id·범위 밖 id 제거, 섹션 상한 적용)."""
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
    return sections


def _now() -> datetime:
    return datetime.now(KST)


def _period(config: dict):
    """수집 범위(lookback_hours)가 하루를 넘으면 (시작일, 오늘), 아니면 None — 지시문의 과거 기사 기준에 쓴다."""
    return coverage_period(_now(), config.get("lookback_hours", 24))


def _articles_message(candidates: list[dict], recent_titles: list[str] | None = None, period=None) -> str:
    """LLM 입력 본문 — 오늘 날짜(KST)를 앞에 붙여 '오늘이 아닌 과거' 판단의 기준을 주고,
    최근 발송본 제목(recently_sent)을 함께 넘겨 새 진전 없는 재보도를 빼게 한다(규칙 5).
    period(수집 범위가 하루를 넘는 호)가 있으면 그 기간도 적는다."""
    today = _now().strftime("%Y-%m-%d")
    head = f"오늘(KST): {today}\n"
    if period:
        head += f"수집 기간(KST): {period[0].isoformat()} ~ {period[1].isoformat()}\n"
    if recent_titles:
        head += "recently_sent(최근 발송본에 이미 실린 기사 제목):\n" + json.dumps(recent_titles, ensure_ascii=False) + "\n"
    return head + "기사 목록:\n" + json.dumps(_payload(candidates), ensure_ascii=False)


def _payload(candidates: list[dict]) -> list[dict]:
    return [
        {
            "id": i,
            "title": a["title"],
            "source": a["source"],
            "keyword": a["keyword"],
            "coverage": a.get("coverage"),
            "published": _published_hint(a),
            "content": _content_excerpt(a),
        }
        for i, a in enumerate(candidates)
    ]


_SAME_EVENT_CHECK = ("규칙 2(같은 사건은 1건만)는 섹션을 가리지 않고 엄격히 적용한다 — 출력 전에 전체 선정 기사를 다시 훑어 "
                     "섹션을 달리해 같은 사건이 두 번 실리지 않았는지 확인하라.")


def _curated_rule(capped: dict, total: int) -> str:
    """기사 엄선(config curation)을 켰을 때의 규칙 8 — 통과한 기사를 모두 싣는 대신 주요·관심 뉴스만 고르게 한다."""
    parts = [
        "엄선한다. 섹션 정의와 위 규칙을 통과한 기사 가운데 '주요 뉴스'와 '관심 뉴스'만 싣는다. 주요 뉴스는 군 법무·법조 "
        "독자가 오늘 업무상 알아야 하는 기사다 — 법령·제도·정책의 변화, 수사·기소·재판·징계의 진전, 법리적으로 의미 있는 "
        "판결·결정, 군 사건·사고와 군·안보 상황의 실질적 변화, 주요 인사. 관심 뉴스는 독자층이 주목할 만한 기사다 — 법조·군 "
        "안팎의 관심이 큰 사건의 새 진전, 독자의 직무에 닿는 쟁점을 짚은 단독·분석·해설. 어느 쪽도 아닌 기사(군·법조와 무관한 "
        "일반 사건·사고, 단순 동정·발언·행사, 독자의 직무와 관련이 낮은 해외 소식·일반 행정 소식)는 규칙을 통과했더라도 "
        "싣지 않는다.",
        "같은 쟁점을 둘러싼 여러 기사(예: 한 탄핵안을 둘러싼 각계 반응, 한 전쟁의 날짜별 전황)는 사건이 서로 달라도 핵심 진전 "
        "1~2건만 남긴다. 쟁점은 좁게 본다 — 피고인·재판·수사·법안이 서로 다르면 같은 사건군에 속해도 별개의 쟁점이다.",
        "이 규칙은 규칙 12보다 우선한다 — 새 주제라도 주요 뉴스·관심 뉴스가 아니면 싣지 않는다(다만 보도 매체 수가 적다는 "
        "이유만으로 빼지는 않는다).",
    ]
    if total:
        parts.append(f"모든 섹션을 합친 기사 수는 {total}건을 넘기지 않는다(규칙 11의 전문 블로그 글 포함). 넘으면 섹션을 "
                     "가리지 않고 중요도가 가장 낮은 기사부터 뺀다.")
    parts.append("수를 채우려고 약한 기사를 넣지 마라 — 기사가 적은 날은 적게 싣고, 해당하는 기사가 없는 섹션은 비운다.")
    if capped:
        parts.append("섹션별 최대 기사 수: " + json.dumps(capped, ensure_ascii=False) + ".")
    parts.append(_SAME_EVENT_CHECK)
    return " ".join(parts)


def _limits_rule(limits: dict, curation: dict | None = None) -> str:
    """규칙 8 문구. 상한이 없으면(2026-12-19 사용자 지시) 기준에 맞는 기사를 모두 싣게 한다.

    curation(curation_options의 반환값)이 켜져 있으면 엄선 문구를 쓴다. 없거나 꺼져 있으면 이전 문구 그대로다.
    """
    capped = {k: v for k, v in (limits or {}).items() if v}
    if curation and curation.get("enabled"):
        return _curated_rule(capped, int(curation.get("total_limit") or 0))
    if capped:
        return "섹션별 최대 기사 수: " + json.dumps(capped, ensure_ascii=False)
    return ("섹션별 기사 수 상한은 없다. 섹션 정의와 위 규칙(독자 관련성·중복·과거 기사)을 통과한 기사는 "
            "수와 관계없이 모두 싣고, 통과하지 못한 기사는 섹션이 비더라도 싣지 않는다. 상한이 없어도 " + _SAME_EVENT_CHECK)


_STALE_RULE = "published(원문 발행 시점, 있으면)가 오늘(KST)·전날이 아니면 탈락시킨다."


def _stale_rule(period=None) -> str:
    """규칙 4의 첫 문장. 수집 범위가 하루를 넘는 호(쉰 다음 첫 호)에서는 '오늘·전날' 대신 실제 수집 기간을 기준으로 준다.

    그대로 두면 월요일 호에서 금·토요일에 처음 보도된 기사가 과거 기사로 빠진다. 또 규칙 6이 선호하는 '오늘 선고' 같은
    예고 기사는 며칠 치를 한꺼번에 다룰 때 이미 지난 일정일 수 있어, 그 경우 선호하지 않게 한다.
    """
    if not period:
        return _STALE_RULE
    start, today = period
    return (f"published(원문 발행 시점, 있으면)가 {start.isoformat()}부터 오늘(KST, {today.isoformat()})까지의 기간 밖이면 "
            "탈락시킨다. 이번 호의 수집 기간은 하루를 넘는다 — 이 기간에 처음 보도된 사실은 며칠 전 일이어도 과거 기사가 아니며, "
            "이 규칙에서 '오늘'은 이 기간 전체를 뜻한다. 다만 이 기간 중 이미 지난 날짜의 일정을 미리 알리는 예고 기사"
            "(예: 사흘 전의 \"오늘 선고\")는 규칙 6의 선호 대상이 아니다 — 그 결과를 다룬 기사가 있으면 결과 기사를 싣는다.")


def _system(limits: dict, curation: dict | None = None, period=None) -> str:
    return SYSTEM_PROMPT.format(section_desc=SECTION_DESC, limits=_limits_rule(limits, curation),
                                stale=_stale_rule(period))


def classify(
    candidates: list[dict], config: dict, stats: dict | None = None, recent_titles: list[str] | None = None
) -> dict[str, list[dict]]:
    """후보 기사를 섹션별로 배치해 {section_key: [기사]}를 반환.

    config 선택 키(없으면 기존 동작 = Claude):
      classify_provider: "anthropic"(기본) | "gemini"
        gemini이면 gemini_classify_model(기본 gemini-4-neon)·gemini_classify_thinking_level(기본 MEDIUM)로
        돌린다. anthropic이면 model로 돌린다(선택 키는 _classify_claude 참고).
      classify_fallback: 주 공급자가 (자기 재시도까지) 실패했을 때 다른 공급자로 대체할지.
        gemini 쪽은 false가 아니면 Claude(model)로 대체한다(키를 적지 않으면 대체).
        anthropic 쪽은 true일 때만 Gemini(gemini_classify_*)로 대체한다(키를 적지 않으면 대체 없음 — 이전과 같다).
        대체 없이 실패하면 예외를 그대로 낸다(모델 측정처럼 '대체된 결과'가 곧 측정 실패인 경우에 false로 둔다).
        대체 경로까지 실패해도 원래 공급자로 돌아가지 않는다.
    recent_titles: 최근 발송본 기사 제목(규칙 5 — 새 진전 없는 같은 사건 재보도 탈락용). 없으면 생략.
    stats를 넘기면 실제로 쓴 공급자·모델·토큰을 채우고, 대체됐으면 fallback_from(원래 모델)·fallback_reason을 남긴다.
    """
    if str(config.get("classify_provider") or "anthropic").lower() == "gemini":
        try:
            return _classify_gemini(candidates, config, stats, recent_titles)
        except Exception as e:  # 어떤 실패든 Claude로 대체한다
            if config.get("classify_fallback", True) is False:
                raise
            log.warning("Gemini 분류 실패 — Claude(%s)로 대체: %s", config.get("model"), str(e)[:300])
            if stats is not None:
                stats.clear()
                stats["fallback_from"] = config.get("gemini_classify_model", "gemini-4-neon")
                stats["fallback_reason"] = str(e)[:300]
        return _classify_claude(candidates, config, stats, recent_titles)

    try:
        return _classify_claude(candidates, config, stats, recent_titles)
    except Exception as e:
        if config.get("classify_fallback") is not True:
            raise
        claude_model = config.get("model", "claude-haiku-4-5")
        gemini_model = config.get("gemini_classify_model", "gemini-4-neon")
        reason = str(e)[:300]
        log.warning("Claude 분류 실패 — Gemini(%s)로 대체: %s", gemini_model, reason)
        if stats is not None:
            stats.clear()
            stats["fallback_from"] = claude_model
            stats["fallback_reason"] = reason
        try:
            return _classify_gemini(candidates, config, stats, recent_titles)
        except Exception as e2:
            raise RuntimeError(
                f"분류 실패 — Claude({claude_model}): {reason} / 대체 Gemini({gemini_model}): {str(e2)[:300]}"
            ) from e2


def missing_classify_key(config: dict, env=None) -> str | None:
    """분류가 반드시 실패할 만큼 빠진 키의 이름. 그런 키가 없으면 None.

    수 분 걸리는 수집을 시작하기 전에 확인하는 용도다(main.generate). 확실한 경우만 본다:
    classify_provider가 gemini이고 classify_fallback이 false인데 GEMINI_API_KEY가 없으면 _classify_gemini가
    예외를 내고 대체 경로도 없다. Claude로 분류하거나 Claude로 대체할 수 있는 설정은 미리 판단하지 않는다.
    """
    env = os.environ if env is None else env
    if str(config.get("classify_provider") or "anthropic").lower() != "gemini":
        return None
    if config.get("classify_fallback", True) is not False:
        return None
    return None if env.get("GEMINI_API_KEY") else "GEMINI_API_KEY"


def _gemini_retryable(e: Exception) -> bool:
    """재시도 여부. HTTP 상태가 있는 오류는 429·5xx만 재시도하고(인증·요청 형식 4xx는 즉시 실패),
    상태가 없는 오류(네트워크·전송 오류, 차단·빈 응답, JSON·형식 이상)는 모두 재시도한다."""
    code = getattr(e, "code", None)
    if isinstance(code, int):
        return code == 429 or code >= 500
    return True


class _GeminiResponseError(RuntimeError):
    """Gemini 분류 응답이 비었거나 필드가 빠졌을 때."""


def _gemini_call(client, model: str, level: str, candidates: list[dict], limits: dict, recent_titles=None,
                 curation: dict | None = None, period=None):
    response = client.models.generate_content(
        model=model,
        contents=_articles_message(candidates, recent_titles, period),
        config={
            "system_instruction": _system(limits, curation, period),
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
    missing = [k for k in SECTION_KEYS if k not in result]
    if missing:
        raise _GeminiResponseError(f"Gemini 분류 응답에 필드 누락: {missing}")
    bad = [k for k in SECTION_KEYS if not isinstance(result[k], list)]
    if bad:
        raise _GeminiResponseError(f"Gemini 분류 응답 필드 형식 오류: {bad}")
    return response, result


def _classify_gemini(
    candidates: list[dict], config: dict, stats: dict | None = None, recent_titles: list[str] | None = None
) -> dict[str, list[dict]]:
    """3단계를 Gemini로 실행한다(Claude와 같은 지시문·JSON 스키마·입력)."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY 미설정")
    from google import genai

    limits = config.get("section_limits") or {}
    curation = curation_options(config)
    period = _period(config)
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
            response, result = _gemini_call(client, model, level, candidates, limits, recent_titles, curation,
                                            period)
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


class _ClaudeResponseError(RuntimeError):
    """Claude 분류 응답을 쓸 수 없을 때. retryable이면 같은 요청을 다시 보낼 만하다."""

    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def _claude_retryable(e: Exception) -> bool:
    """같은 모델로 다시 보낼 만한 실패인지.

    다시 보낸다: 완결되지 않았거나 읽을 수 없는 응답, 연결·시간 초과, HTTP 408·409·429·5xx, 스트림 도중 온 오류
    (SDK가 처음 응답의 상태 200을 달아 낸다). 다시 보내지 않는다: 거부(refusal), 그 밖의 4xx(요청 형식·인증·
    권한·모델 없음), 그 밖의 예외(키가 없으면 SDK가 요청 전에 TypeError를 낸다) — 기다려도 결과가 같다.
    지출 한도 도달은 SDK가 429로 내므로 다시 보내는 쪽에 든다.
    """
    if isinstance(e, _ClaudeResponseError):
        return e.retryable
    if isinstance(e, anthropic.APIConnectionError):
        return True
    if isinstance(e, anthropic.APIStatusError):
        code = e.status_code
        return code < 400 or code in (408, 409, 429) or code >= 500
    return False


def _claude_send(client, call_kwargs: dict, thinking_mode: str):
    """요청을 한 번 보내 (응답, 실제로 쓴 사고 설정)을 돌려준다."""
    if thinking_mode == "adaptive":
        return _create(client, call_kwargs, thinking={"type": "adaptive"}), "adaptive"
    # 최신 Claude 모델(claude-sonnet-5-5 등)은 사고 비활성화 시 {"type": "between_tools"}를 요구함
    # 모델 버전 간 호환성을 보장하기 위해 between_tools -> disabled -> 생략 순서로 폴백 처리
    try:
        return _create(client, call_kwargs, thinking={"type": "between_tools"}), "between_tools"
    except anthropic.BadRequestError as e:
        if "thinking" not in str(e):
            raise
        log.warning("thinking={'type': 'between_tools'} 호출 실패, {'type': 'disabled'}로 재시도: %s", e)
    try:
        return _create(client, call_kwargs, thinking={"type": "disabled"}), "disabled"
    except anthropic.BadRequestError as e2:
        if "thinking" not in str(e2):
            raise
        log.warning("thinking={'type': 'disabled'} 호출 실패, thinking 파라미터 제외 후 재시도: %s", e2)
    return _create(client, call_kwargs), "omitted"


def _claude_result(response) -> dict:
    """끝까지 온 응답에서 결과 JSON을 읽는다. 쓸 수 없는 응답이면 _ClaudeResponseError."""
    usage = f"토큰 in={response.usage.input_tokens} out={response.usage.output_tokens}"
    if response.stop_reason == "refusal":
        raise _ClaudeResponseError("분류 요청이 거부되었습니다 (stop_reason=refusal)", retryable=False)
    if response.stop_reason != "end_turn":
        # 출력 한도(max_tokens)에서 잘렸거나 스키마에 맞지 않은 채 끝난(schema_enforcement_failed) 응답 —
        # 본문이 JSON으로 읽히더라도 섹션이 빠져 있을 수 있어 쓰지 않는다.
        raise _ClaudeResponseError(
            f"분류 응답이 완결되지 않았습니다 (stop_reason={response.stop_reason}, {usage})", retryable=True)
    text_blocks = [b.text for b in response.content if getattr(b, "type", None) == "text"]
    if not text_blocks:
        block_types = [getattr(b, "type", "?") for b in response.content]
        raise _ClaudeResponseError(
            f"분류 응답에 텍스트 블록이 없습니다 (stop_reason={response.stop_reason}, 블록 타입={block_types}, {usage})",
            retryable=True)
    try:
        return json.loads(text_blocks[-1])  # 결과 JSON은 마지막 텍스트 블록에 온다
    except json.JSONDecodeError as e:
        raise _ClaudeResponseError(f"분류 응답 JSON 오류: {e} ({usage})", retryable=True) from e


def _classify_claude(
    candidates: list[dict], config: dict, stats: dict | None = None, recent_titles: list[str] | None = None
) -> dict[str, list[dict]]:
    """Claude로 분류한다.

    config 선택 키(없으면 기존 동작):
      classify_thinking: "off"(기본, 사고 끔) | "adaptive"(적응형 사고)
      classify_effort:   "low" | "medium" | "high" 등(output_config.effort, 미지정 시 모델 기본값)
      classify_max_tokens: 출력 한도(기본 8000; 사고를 켜면 사고 토큰도 여기에 포함됨)
      claude_classify_attempts: 보낼 횟수(기본 1 = 다시 보내지 않음). 다시 보낼 만한 실패(_claude_retryable)일 때만
        같은 모델로 다시 보낸다(다른 모델로 바꾸지 않는다).
      claude_classify_retry_delay: 다시 보내기 전 대기(초, 기본 15, 시도마다 2배).
    stats를 넘기면 모델·토큰·지연·사고 설정과 보낸 횟수(attempts)를 채운다 — 실패해도 마지막 시도 기준으로 남는다.
    """
    limits = config.get("section_limits") or {}
    client = anthropic.Anthropic()

    thinking_mode = str(config.get("classify_thinking") or "off").lower()
    effort = config.get("classify_effort")
    output_config: dict = {"format": {"type": "json_schema", "schema": _schema()}}
    if effort:
        output_config["effort"] = effort

    period = _period(config)
    # API 호출 공통 파라미터 구성
    call_kwargs = {
        "model": config.get("model", "claude-haiku-4-5"),
        "max_tokens": int(config.get("classify_max_tokens") or 8000),
        "system": _system(limits, curation_options(config), period),
        "output_config": output_config,
        "messages": [
            {
                "role": "user",
                "content": _articles_message(candidates, recent_titles, period),
            }
        ],
    }
    attempts = max(1, int(config.get("claude_classify_attempts") or 1))
    delay = float(config.get("claude_classify_retry_delay", 15))

    for attempt in range(1, attempts + 1):
        started = time.monotonic()
        if stats is not None:
            stats.update(provider="anthropic", model=call_kwargs["model"], effort=effort, attempts=attempt)
        try:
            response, used_thinking = _claude_send(client, call_kwargs, thinking_mode)
            if stats is not None:
                usage = response.usage
                stats.update(
                    thinking=used_thinking,
                    stop_reason=response.stop_reason,
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
                    latency_s=round(time.monotonic() - started, 1),
                )
            result = _claude_result(response)
            break
        except Exception as e:
            if attempt >= attempts or not _claude_retryable(e):
                raise
            wait = delay * (2 ** (attempt - 1))
            log.warning("Claude 분류 일시 오류 (시도 %d/%d) — %.0f초 후 재시도: %s", attempt, attempts, wait, str(e)[:200])
            time.sleep(wait)

    log.info(
        "분류 완료 (Claude %s, 입력 %d건, 토큰 in=%d out=%d)",
        call_kwargs["model"], len(candidates), response.usage.input_tokens, response.usage.output_tokens,
    )

    return _assemble(result, candidates, limits)
