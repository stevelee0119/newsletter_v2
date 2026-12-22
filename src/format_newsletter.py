"""뉴스레터 조판 — 과거 작성 사례 포맷 재현."""

from __future__ import annotations

from datetime import datetime

WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]


def _header_date(now: datetime) -> str:
    # 예: '26. 7. 31.(금)
    return f"'{now.year % 100}. {now.month}. {now.day}.({WEEKDAYS_KO[now.weekday()]})"


def _one_line(text) -> str:
    """외부 제목을 한 줄로 — 제목 속 줄바꿈·제어 공백이 가짜 항목 줄이나 링크 줄을 만들지 않게(Sourcery PR #10 지적)."""
    return " ".join(str(text or "").split())


def _source_label(a: dict, config: dict | None) -> str:
    src = a.get("source") or ""
    short = ((config or {}).get("media_short") or {}).get(src, src)
    return f"({short})" if short else ""


def _bullets(articles: list[dict], config: dict | None = None) -> list[str]:
    lines = []
    for a in articles:
        if a.get("marker"):  # 해외 전문 블로그 글 — 수작업본처럼 '✔️ 제목'으로 싣고 매체 표기는 생략
            lines.append(f"{a['marker']} {_one_line(a['title'])}")
        else:
            lines.append(f"• {_one_line(a['title'])}{_source_label(a, config)}")
        lines.append(a["link"])
    return lines


def _with_pinned(key: str, articles: list[dict], config: dict, now: datetime) -> list[dict]:
    """config pinned_links 중 이 섹션 항목을 지정 순번(position, 1부터)에 끼운다. until(YYYY-MM-DD)이 지나면 싣지 않는다."""
    out = list(articles)
    for p in config.get("pinned_links") or []:
        if p["section"] != key or (p.get("until") and now.strftime("%Y-%m-%d") > str(p["until"])):
            continue
        item = {"title": p["title"], "link": p["url"], "marker": p.get("marker", "✅")}
        out.insert(max(0, int(p.get("position", len(out) + 1)) - 1), item)
    return out


def _subsection(label: str, articles: list[dict], config: dict | None = None) -> list[str]:
    if not articles:
        return []
    return [f"[{label}]", *_bullets(articles, config)]


def _join_subsections(parts: list[list[str]]) -> list[str]:
    """소제목 묶음 사이에 빈 줄 1개 — 수작업본처럼 소제목 기사가 끝나면 한 칸 띄운다."""
    out: list[str] = []
    for part in (p for p in parts if p):
        if out:
            out.append("")
        out.extend(part)
    return out


def frontpage_lines(frontpages: dict | None, number: str = "7️⃣") -> list[str]:
    """조간 1면 톱 섹션(기본 7️⃣). 수집하지 못한 신문은 추측 없이 '확인 못 함'."""
    if frontpages is None:
        return []
    out = [f"{number} 📰 오늘의 조간 1면 톱"]
    items = frontpages.get("items") or []
    if frontpages.get("sunday"):
        out.append("• (일요일 — 조간 미발행)")
    elif items and not any(i.get("title") for i in items):
        out.append("• (오늘자 지면 목록을 확인하지 못함 — 휴간일이거나 출처 접속 실패)")
    else:
        for i in items:
            if i.get("title"):
                out.append(f"• {i['name']} | {_one_line(i['title'])}")
                if i.get("link"):
                    out.append(i["link"])
            else:
                out.append(f"• {i['name']} | 확인 못 함")
    return out


_NUMBERS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]


def schedule_lines(schedules: list[dict] | None, config: dict) -> list[str]:
    """오늘의 주요 일정 — '• 라벨(매체) : 링크', show_title이면 '• 기사 제목 : 링크'. 못 찾으면 '확인 못 함'."""
    out = []
    for s in schedules or []:
        if s.get("link"):
            if s.get("show_title") and s.get("title"):
                out.append(f"• {_one_line(s['title'])} : {s['link']}")
            else:
                out.append(f"• {s['label']}{_source_label(s, config)} : {s['link']}")
        else:
            out.append(f"• {s['label']} : 확인 못 함")
    for fixed in config.get("fixed_links") or []:
        out.append(f"• {fixed['label']} : {fixed['url']}")
    return out


def format_newsletter(
    sections: dict[str, list[dict]],
    config: dict,
    now: datetime,
    frontpages: dict | None = None,
    schedules: list[dict] | None = None,
) -> str:
    """발송용 플레인 텍스트 뉴스레터 생성 — 변호사 수작업본(2026-12-14~18)의 섹션 구성·표기를 따른다.

    번호는 실제로 실린 섹션 순서대로 매긴다(평석·칼럼 섹션이 비면 생략하고 뒤 번호를 당김).
    schedules: schedules.fetch_schedules 결과(오늘의 주요 일정), frontpages: 조간 1면 톱.
    """
    # (제목, 본문, 제목 다음 빈 줄 여부) — 수작업본은 특검·국방·법조·일정 섹션 제목 뒤에만 한 칸 띄운다.
    blocks: list[tuple[str, list[str], bool]] = []
    sections = {
        key: _with_pinned(key, sections.get(key) or [], config, now)
        for key in {*sections, *(p["section"] for p in config.get("pinned_links") or [])}
    }

    def bullets_or_none(key: str) -> list[str]:
        return _bullets(sections.get(key) or [], config) or ["• (해당 기사 없음)"]

    blocks.append(("특검 분야", bullets_or_none("special_counsel"), True))
    defense = _join_subsections([
        _subsection("국방 일반", sections.get("defense_general", []), config),
        _subsection("북한·한미동맹", sections.get("defense_nk_alliance", []), config),
        _subsection("방산·미래전 등", sections.get("defense_industry", []), config),
        _subsection("국제·국제법 등", sections.get("defense_intl_law", []), config),
    ])
    blocks.append(("국방·군 법무 분야", defense or ["• (해당 기사 없음)"], True))
    law = _join_subsections([
        _subsection("국회·정부", sections.get("law_assembly_gov", []), config),
        _subsection("법조 일반", sections.get("law_general", []), config),
        _subsection("사법기관", sections.get("law_judiciary", []), config),
        _subsection("수사기관", sections.get("law_investigation", []), config),
    ])
    blocks.append(("법조·공직·사법·수사기관", law or ["• (해당 기사 없음)"], True))
    if sections.get("law_commentary"):
        blocks.append(("🖋️ 법조 관련 평석, 칼럼 등", _bullets(sections["law_commentary"], config), False))
    blocks.append(("⚖️ 오늘의 주요 판결", bullets_or_none("rulings"), False))
    blocks.append(("🗓️ 오늘의 주요 일정 종합", schedule_lines(schedules, config), True))
    fp = frontpage_lines(frontpages, _NUMBERS[len(blocks)])
    if fp:
        blocks.append((fp[0].split(" ", 1)[1], fp[1:], True))

    # 대제목(1️⃣…) 섹션이 끝나면 빈 줄 2개, 소제목([국방 일반] 등)이 끝나면 1개 — 수작업본 간격.
    out: list[str] = [f"🗞️ [{_header_date(now)} 국방·법무 주요 뉴스 브리핑] 🗞️", ""]
    for n, (title, lines, gap_after_title) in enumerate(blocks):
        if n:
            out.extend(["", ""])
        out.append(f"{_NUMBERS[n]} {title}")
        if gap_after_title:
            out.append("")
        out.extend(lines)
    out.append("")
    out.append("//끝//")
    return "\n".join(out).strip() + "\n"
