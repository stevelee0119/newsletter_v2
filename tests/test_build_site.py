"""정적 웹 아카이브·RSS·사이트맵 빌더(scripts/build_site.py) 단위 시험."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET

from scripts import build_site as B

SAMPLE_OLD = """🗞️ ['26. 12. 24.(목) 국방·법무 주요 뉴스 브리핑] 🗞️

1️⃣ 특검 분야

• 첫째 기사 제목 & <특수문자>(연합)
https://example.com/a?x=1&y=2

//끝//
"""

SAMPLE_NEW = """🗞️ ['26. 12. 25.(금) 국방·법무 주요 뉴스 브리핑] 🗞️

1️⃣ 특검 분야

• LIG D&A 계약 체결(종합)(연합)
https://example.com/lig

2️⃣ 국방·군 법무 분야

[국제·국제법 등]
✔️ Law of War Analysis
https://lieber.westpoint.edu/post/1
✅ 판사회의 캘린더(법률신문)
https://graphics.lawtimes.co.kr/judges-calendar/

6️⃣ 🗓️ 오늘의 주요 일정 종합

• 법조 : 확인 못 함
• 정치·정부(뉴스1) : https://example.com/schedule

7️⃣ 📰 오늘의 조간 1면 톱

• 조선일보 | 1면 헤드라인
https://example.com/front

//끝//
"""


def test_parse_issue_escapes_html_and_extracts_links():
    issue = B.parse_issue("2026-12-25", SAMPLE_NEW)
    assert issue.date_str == "2026-12-25"
    assert issue.article_count == 4
    assert "LIG D&amp;A 계약 체결(종합)" in issue.body_html
    assert '<span class="media">(연합)</span>' in issue.body_html
    assert 'href="https://example.com/schedule"' in issue.body_html
    assert "법조 : 확인 못 함" in issue.body_html
    assert "//끝//" in issue.body_html


def test_parse_issue_prevents_xss_in_titles_and_non_http_schemes():
    malicious = """🗞️ ['26. 12. 25.(금) 브리핑] 🗞️

1️⃣ 특검 분야
• <script>alert(1)</script>(매체)
javascript:alert(1)
• 정상 기사(연합)
https://example.com/ok?a=1&b=2
"""
    issue = B.parse_issue("2026-12-25", malicious)
    assert "<script>" not in issue.body_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in issue.body_html
    assert 'href="javascript:' not in issue.body_html
    assert issue.article_count == 1


def test_build_site_generates_pages_search_rss_and_sitemap(tmp_path):
    archive = tmp_path / "newsletters"
    archive.mkdir(parents=True)
    (archive / "2026-12-24.md").write_text(SAMPLE_OLD, encoding="utf-8")
    (archive / "2026-12-25.md").write_text(SAMPLE_NEW, encoding="utf-8")
    (archive / "README.md").write_text("무시되어야 함", encoding="utf-8")

    out = tmp_path / "site"
    count = B.build_site(archive, out, site_url="https://example.github.io/nl/")
    assert count == 2
    assert (out / ".nojekyll").exists()
    assert (out / "robots.txt").exists()

    index_html = (out / "index.html").read_text(encoding="utf-8")
    assert "2026-12-25" in index_html
    assert "LIG D&amp;A" in index_html

    newest_html = (out / "issues" / "2026-12-25.html").read_text(encoding="utf-8")
    oldest_html = (out / "issues" / "2026-12-24.html").read_text(encoding="utf-8")
    assert 'href="2026-12-24.html"' in newest_html  # 이전 호 링크
    assert 'href="2026-12-25.html"' in oldest_html  # 다음 호 링크

    search_data = json.loads((out / "search-index.json").read_text(encoding="utf-8"))
    assert [row["date"] for row in search_data] == ["2026-12-25", "2026-12-24"]
    assert search_data[0]["count"] == 4

    rss_root = ET.fromstring((out / "feed.xml").read_text(encoding="utf-8"))
    items = rss_root.findall("./channel/item")
    assert len(items) == 2
    assert items[0].findtext("link") == "https://example.github.io/nl/issues/2026-12-25.html"

    sitemap_root = ET.fromstring((out / "sitemap.xml").read_text(encoding="utf-8"))
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in sitemap_root.findall("./sm:url/sm:loc", ns)]
    assert "https://example.github.io/nl/" in locs
    assert "https://example.github.io/nl/issues/2026-12-25.html" in locs


def test_build_site_handles_empty_archive(tmp_path):
    out = tmp_path / "site"
    count = B.build_site(tmp_path / "missing", out, site_url="https://example.github.io/nl")
    assert count == 0
    assert "아직 발행된 뉴스레터 아카이브가 없습니다" in (out / "index.html").read_text(encoding="utf-8")
    ET.fromstring((out / "feed.xml").read_text(encoding="utf-8"))
    ET.fromstring((out / "sitemap.xml").read_text(encoding="utf-8"))
