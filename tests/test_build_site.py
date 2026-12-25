"""정적 웹 아카이브·RSS·사이트맵 빌더(scripts/build_site.py) 단위 시험."""

from __future__ import annotations

import json
import struct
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
    assert "btn-sec-copy" in issue.body_html
    assert "btn-sec-copy" not in issue.rss_html
    assert "https://example.com/lig" in issue.plain_text
    assert issue.plain_text.endswith("//끝//")


def test_build_sns_summary_includes_top_titles_remaining_count_and_url():
    many_lines = ["🗞️ ['26. 12. 25.(금) 브리핑] 🗞️", "", "1️⃣ 특검 분야"]
    for i in range(1, 8):
        many_lines.append(f"• 기사 제목 {i}(연합)")
        many_lines.append(f"https://example.com/{i}")
    many_lines.append("//끝//")
    issue = B.parse_issue("2026-12-25", "\n".join(many_lines))
    summary = B.build_sns_summary(issue, "https://example.github.io/nl/issues/2026-12-25.html")
    assert "• 기사 제목 1(연합)" in summary
    assert "• 기사 제목 5(연합)" in summary
    assert "기사 제목 6" not in summary
    assert "…외 2건 (총 7건)" in summary
    assert "https://example.github.io/nl/issues/2026-12-25.html" in summary


def test_parse_issue_prevents_xss_in_titles_and_non_http_schemes():
    malicious = """🗞️ ['26. 12. 25.(금) 브리핑] 🗞️

1️⃣ 특검 분야
• <script>alert(1)</script>" onclick="alert(2)(매체)
javascript:alert(1)
• 정상 기사(연합)
https://example.com/ok?a=1&b=2
"""
    issue = B.parse_issue("2026-12-25", malicious)
    assert "<script>" not in issue.body_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in issue.body_html
    assert ' onclick="alert(2)' not in issue.body_html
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
    assert (out / "rss.html").exists()

    index_html = (out / "index.html").read_text(encoding="utf-8")
    assert "2026-12-25" in index_html
    assert "LIG D&amp;A" in index_html
    assert "매일 아침 171개 키워드로 자동 수집" not in index_html
    assert index_html.index('<article class="card">') < index_html.index('id="archive"')
    assert 'data-copy-kind="full"' in index_html
    assert 'data-copy-kind="summary"' in index_html
    assert 'id="rss-modal"' in index_html
    assert "feedly.com/i/subscription/" in index_html
    assert "/feed subscribe https://example.github.io/nl/feed.xml" in index_html

    rss_html = (out / "rss.html").read_text(encoding="utf-8")
    assert "RSS로 매일 아침 새 브리핑 자동 받아보기" in rss_html
    assert "feedly.com/i/subscription/" in rss_html

    newest_html = (out / "issues" / "2026-12-25.html").read_text(encoding="utf-8")
    oldest_html = (out / "issues" / "2026-12-24.html").read_text(encoding="utf-8")
    assert 'href="2026-12-24.html"' in newest_html  # 이전 호 링크
    assert 'href="2026-12-25.html"' in oldest_html  # 다음 호 링크
    assert 'data-copy-kind="full"' in newest_html
    assert 'data-copy-kind="summary"' in newest_html

    search_data = json.loads((out / "search-index.json").read_text(encoding="utf-8"))
    assert [row["date"] for row in search_data] == ["2026-12-25", "2026-12-24"]
    assert search_data[0]["count"] == 4

    feed_xml_text = (out / "feed.xml").read_text(encoding="utf-8")
    rss_root = ET.fromstring(feed_xml_text)
    items = rss_root.findall("./channel/item")
    assert len(items) == 2
    assert items[0].findtext("link") == "https://example.github.io/nl/issues/2026-12-25.html"
    assert "섹션 복사" not in (items[0].findtext("description") or "")

    sitemap_root = ET.fromstring((out / "sitemap.xml").read_text(encoding="utf-8"))
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in sitemap_root.findall("./sm:url/sm:loc", ns)]
    assert "https://example.github.io/nl/" in locs
    assert "https://example.github.io/nl/rss.html" in locs
    assert "https://example.github.io/nl/issues/2026-12-25.html" in locs


def test_every_page_has_share_cover(tmp_path):
    archive = tmp_path / "newsletters"
    archive.mkdir(parents=True)
    (archive / "2026-12-24.md").write_text(SAMPLE_OLD, encoding="utf-8")
    (archive / "2026-12-25.md").write_text(SAMPLE_NEW, encoding="utf-8")
    out = tmp_path / "site"
    B.build_site(archive, out, site_url="https://example.github.io/nl/")

    pages = [out / "index.html", out / "rss.html", *sorted((out / "issues").glob("*.html"))]
    assert len(pages) == 4
    for page in pages:
        text = page.read_text(encoding="utf-8")
        assert '<meta property="og:image" content="https://example.github.io/nl/og-cover.png">' in text
        assert '<meta name="twitter:image" content="https://example.github.io/nl/og-cover.png">' in text
        assert '<meta name="twitter:card" content="summary_large_image">' in text
        assert f'<meta property="og:image:alt" content="{B.COVER_ALT}">' in text
        assert '<meta property="og:image:width" content="1200">' in text
        assert '<meta property="og:image:height" content="630">' in text

    # 배포 결과물에 그림이 들어 있고, 실제 크기가 메타 태그와 같다
    data = (out / "og-cover.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (B.COVER_WIDTH, B.COVER_HEIGHT)


def test_build_site_handles_empty_archive(tmp_path):
    out = tmp_path / "site"
    count = B.build_site(tmp_path / "missing", out, site_url="https://example.github.io/nl")
    assert count == 0
    assert "아직 발행된 뉴스레터 아카이브가 없습니다" in (out / "index.html").read_text(encoding="utf-8")
    assert (out / "rss.html").exists()
    ET.fromstring((out / "feed.xml").read_text(encoding="utf-8"))
    ET.fromstring((out / "sitemap.xml").read_text(encoding="utf-8"))
