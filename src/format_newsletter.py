"""뉴스레터 조판 — 과거 작성 사례 포맷 재현."""

from __future__ import annotations

from datetime import datetime

WEEKDAYS_KO = ["월", "화", "수", "목", "금", "토", "일"]


def _header_date(now: datetime) -> str:
    # 예: '26. 7. 31.(금)
    return f"'{now.year % 100}. {now.month}. {now.day}.({WEEKDAYS_KO[now.weekday()]})"


def _bullets(articles: list[dict]) -> list[str]:
    lines = []
    for a in articles:
        source = f"({a['source']})" if a.get("source") else ""
        lines.append(f"• {a['title']}{source}")
        lines.append(a["link"])
    return lines


def _subsection(label: str, articles: list[dict]) -> list[str]:
    if not articles:
        return []
    return [f"[{label}]", *_bullets(articles), ""]


def frontpage_lines(frontpages: dict | None) -> list[str]:
    """6️⃣ 조간 1면 톱 섹션. 수집하지 못한 신문은 추측 없이 '확인 못 함'."""
    if frontpages is None:
        return []
    out = ["6️⃣ 📰 오늘의 조간 1면 톱", ""]
    items = frontpages.get("items") or []
    if frontpages.get("sunday"):
        out.append("• (일요일 — 조간 미발행)")
    elif items and not any(i.get("title") for i in items):
        out.append("• (오늘자 지면 목록을 확인하지 못함 — 휴간일이거나 출처 접속 실패)")
    else:
        for i in items:
            if i.get("title"):
                out.append(f"• {i['name']} | {i['title']}")
                if i.get("link"):
                    out.append(i["link"])
            else:
                out.append(f"• {i['name']} | 확인 못 함")
    out.append("")
    return out


def format_newsletter(
    sections: dict[str, list[dict]], config: dict, now: datetime, frontpages: dict | None = None
) -> str:
    """발송용 플레인 텍스트 뉴스레터 생성. frontpages가 있으면 말미에 6️⃣ 조간 1면 톱을 붙인다."""
    out: list[str] = []
    out.append(f"🗞️ [{_header_date(now)} 국방·법무 주요 뉴스 브리핑] 🗞️")
    out.append("")

    # 1️⃣ 특검
    out.append("1️⃣ 5대 특검 분야")
    out.append("")
    if sections.get("special_counsel"):
        out.extend(_bullets(sections["special_counsel"]))
    else:
        out.append("• (해당 기사 없음)")
    out.append("")
    out.append("")

    # 2️⃣ 국방·군 법무 동향
    out.append("2️⃣ 국방·군 법무 동향")
    out.append("")
    out.extend(_subsection("국방 일반", sections.get("defense_general", [])))
    out.extend(_subsection("북한·한미동맹", sections.get("defense_nk_alliance", [])))
    out.extend(_subsection("방산·미래전 등", sections.get("defense_industry", [])))
    out.extend(_subsection("국제·국제법 등", sections.get("defense_intl_law", [])))
    out.append("")

    # 3️⃣ 법조·공직·수사기관 동향
    out.append("3️⃣ 법조·공직·수사기관 동향")
    out.append("")
    out.extend(_subsection("국회·정부", sections.get("law_assembly_gov", [])))
    out.extend(_subsection("법조일반", sections.get("law_general", [])))
    out.extend(_subsection("사법·수사기관", sections.get("law_judiciary_agencies", [])))
    out.append("")

    # 4️⃣ 판결
    out.append("4️⃣ 🧑‍⚖️ 오늘의 주요 판결")
    out.append("")
    if sections.get("rulings"):
        out.extend(_bullets(sections["rulings"]))
    else:
        out.append("• (해당 기사 없음)")
    out.append("")
    out.append("")

    # 5️⃣ 일정
    out.append("5️⃣ 🗓️ 오늘의 주요 일정 종합")
    out.append("")
    for a in sections.get("schedules", []):
        source = f"({a['source']})" if a.get("source") else ""
        out.append(f"• {a['title']}{source} : {a['link']}")
    for fixed in config.get("fixed_links") or []:
        out.append(f"• {fixed['label']} : {fixed['url']}")
    fp = frontpage_lines(frontpages)
    if fp:
        out.append("")
        out.append("")
        out.extend(fp)
    out.append("//끝//")

    # 연속 빈 줄 정리 (최대 2줄)
    text_lines: list[str] = []
    blank = 0
    for line in out:
        blank = blank + 1 if line == "" else 0
        if blank <= 2:
            text_lines.append(line)
    return "\n".join(text_lines).strip() + "\n"
