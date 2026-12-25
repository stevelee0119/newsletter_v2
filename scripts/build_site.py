"""발송된 뉴스레터 아카이브(newsletters/*.md)를 정적 웹페이지·검색 색인·RSS 피드로 빌드한다.

외부 패키지 없이 표준 라이브러리만 사용하며, 운영 파이프라인(src/main.py)이나
텔레그램 발송 본문에는 영향을 주지 않는다.
"""

from __future__ import annotations

import argparse
import email.utils
import html
import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
WEEKDAYS_KO = ("월", "화", "수", "목", "금", "토", "일")

DEFAULT_SITE_URL = "https://stevelee0119.github.io/newsletter_v2"
DEFAULT_REPO_URL = "https://github.com/stevelee0119/newsletter_v2"
DEFAULT_STARTER_URL = "https://github.com/stevelee0119/newsletter_v2-starter"
RSS_MAX_ITEMS = 30

_ISSUE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
_SECTION_HEADERS = tuple(f"{n} " for n in ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"))
_SUBHEADING_RE = re.compile(r"^\[([^\[\]]+)\]$")
_BULLET_PREFIXES = ("• ", "✔️ ", "✅ ")
_INLINE_LINK_RE = re.compile(r"^(•\s+.+?\s+:\s+)(https?://\S+)\s*$")
_TRAILING_MEDIA_RE = re.compile(r"^(.*?)(\([^()]{1,20}\))$")


@dataclass(frozen=True)
class Issue:
    date_str: str
    day: date
    headline: str
    body_html: str
    article_count: int
    titles: list[str]


def _is_http_url(text: str) -> bool:
    return text.startswith(("http://", "https://")) and not any(c.isspace() for c in text)


def _split_bullet(line: str) -> tuple[str, str]:
    for prefix in _BULLET_PREFIXES:
        if line.startswith(prefix):
            return prefix.strip(), line[len(prefix) :].strip()
    return "•", line.strip()


def parse_issue(date_str: str, raw_text: str) -> Issue:
    """단일 뉴스레터 마크다운(플레인 텍스트) 파일을 파싱해 HTML 본문과 메타데이터를 만든다."""
    day = datetime.strptime(date_str, "%Y-%m-%d").date()
    weekday = WEEKDAYS_KO[day.weekday()]
    default_headline = f"{date_str} ({weekday}) 국방·법무 주요 뉴스 브리핑"

    lines = [ln.rstrip() for ln in raw_text.splitlines()]
    idx = 0
    while idx < len(lines) and not lines[idx].strip():
        idx += 1

    headline = default_headline
    if idx < len(lines) and lines[idx].strip().startswith("🗞️"):
        headline = lines[idx].strip()
        idx += 1

    html_parts: list[str] = []
    in_list = False
    article_count = 0
    titles: list[str] = []

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            html_parts.append("</ul>")
            in_list = False

    def open_list() -> None:
        nonlocal in_list
        if not in_list:
            html_parts.append('<ul class="news-list">')
            in_list = True

    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            continue

        if line == "//끝//":
            close_list()
            html_parts.append('<p class="end-mark">//끝//</p>')
            idx += 1
            continue

        if line.startswith(_SECTION_HEADERS):
            close_list()
            html_parts.append(f'<h2 class="sec-title">{html.escape(line)}</h2>')
            idx += 1
            continue

        sub = _SUBHEADING_RE.match(line)
        if sub:
            close_list()
            html_parts.append(f'<h3 class="sub-title">{html.escape(line)}</h3>')
            idx += 1
            continue

        if line.startswith(_BULLET_PREFIXES):
            next_line = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
            if _is_http_url(next_line):
                open_list()
                marker, content = _split_bullet(line)
                href = html.escape(next_line, quote=True)
                titles.append(content)
                article_count += 1

                media_html = ""
                title_text = content
                if marker == "•" and " | " not in content:
                    m = _TRAILING_MEDIA_RE.match(content)
                    if m and m.group(1).strip():
                        title_text = m.group(1).strip()
                        media_html = f' <span class="media">{html.escape(m.group(2))}</span>'

                marker_cls = "marker-pin" if marker in ("✔️", "✅") else "marker-dot"
                html_parts.append(
                    f'<li class="news-item">'
                    f'<span class="{marker_cls}">{html.escape(marker)}</span> '
                    f'<a href="{href}" target="_blank" rel="noopener noreferrer">'
                    f"{html.escape(title_text)}</a>{media_html}"
                    f"</li>"
                )
                idx += 2
                continue

            inline = _INLINE_LINK_RE.match(line)
            if inline:
                open_list()
                prefix_text, url_text = inline.group(1), inline.group(2)
                href = html.escape(url_text, quote=True)
                html_parts.append(
                    f'<li class="news-item schedule-item">{html.escape(prefix_text)}'
                    f'<a href="{href}" target="_blank" rel="noopener noreferrer">{html.escape(url_text)}</a></li>'
                )
                idx += 1
                continue

            open_list()
            html_parts.append(f'<li class="news-item muted-item">{html.escape(line)}</li>')
            idx += 1
            continue

        close_list()
        if _is_http_url(line):
            href = html.escape(line, quote=True)
            html_parts.append(
                f'<p class="raw-link"><a href="{href}" target="_blank" rel="noopener noreferrer">{html.escape(line)}</a></p>'
            )
        else:
            html_parts.append(f"<p>{html.escape(line)}</p>")
        idx += 1

    close_list()
    return Issue(
        date_str=date_str,
        day=day,
        headline=headline,
        body_html="\n".join(html_parts),
        article_count=article_count,
        titles=titles,
    )


def load_issues(archive_dir: Path) -> list[Issue]:
    """archive_dir 안의 YYYY-MM-DD.md 파일을 최신순으로 읽어 파싱한다."""
    if not archive_dir.exists():
        return []
    matched: list[tuple[str, Path]] = []
    for path in archive_dir.iterdir():
        if not path.is_file():
            continue
        m = _ISSUE_FILE_RE.match(path.name)
        if not m:
            continue
        try:
            datetime.strptime(m.group(1), "%Y-%m-%d")
        except ValueError:
            continue
        matched.append((m.group(1), path))

    matched.sort(key=lambda item: item[0], reverse=True)
    return [parse_issue(date_str, path.read_text(encoding="utf-8")) for date_str, path in matched]


_STYLE = """
:root {
  --bg: #f8fafc;
  --card: #ffffff;
  --text: #0f172a;
  --muted: #64748b;
  --border: #e2e8f0;
  --accent: #1d4ed8;
  --accent-soft: #eff6ff;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0b1120;
    --card: #111827;
    --text: #e5e7eb;
    --muted: #9ca3af;
    --border: #1f2937;
    --accent: #60a5fa;
    --accent-soft: #1e293b;
  }
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "Apple SD Gothic Neo", "Pretendard", "Noto Sans KR", sans-serif;
  line-height: 1.65;
  word-break: keep-all;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap { max-width: 880px; margin: 0 auto; padding: 24px 16px 64px; }
.topbar {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 20px 22px;
  margin-bottom: 20px;
}
.brand { font-size: 1.25rem; font-weight: 800; color: var(--text); display: inline-block; }
.subtitle { margin: 6px 0 14px; color: var(--muted); font-size: 0.94rem; }
.nav-links { display: flex; flex-wrap: wrap; gap: 8px; }
.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 8px;
  font-size: 0.86rem;
  font-weight: 600;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--text);
}
.btn-primary { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 22px 24px;
  margin-bottom: 20px;
}
.issue-meta { color: var(--muted); font-size: 0.88rem; margin-bottom: 6px; }
.issue-headline { font-size: 1.32rem; font-weight: 800; margin: 0 0 18px; line-height: 1.4; }
.sec-title {
  font-size: 1.12rem;
  font-weight: 800;
  margin: 28px 0 12px;
  padding-bottom: 6px;
  border-bottom: 2px solid var(--border);
}
.sub-title {
  font-size: 0.98rem;
  font-weight: 700;
  color: var(--accent);
  margin: 18px 0 8px;
}
.news-list { list-style: none; padding: 0; margin: 0; }
.news-item { padding: 6px 0; border-bottom: 1px dashed var(--border); font-size: 0.96rem; }
.news-item:last-child { border-bottom: none; }
.news-item a { color: var(--text); font-weight: 500; }
.news-item a:hover { color: var(--accent); }
.schedule-item a { color: var(--accent); word-break: break-all; }
.media { color: var(--muted); font-size: 0.86rem; font-weight: 400; }
.muted-item { color: var(--muted); }
.marker-dot { color: var(--muted); }
.end-mark { text-align: center; color: var(--muted); font-weight: 700; margin: 28px 0 4px; }
.pager { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
.search-box {
  width: 100%;
  padding: 10px 14px;
  font-size: 0.95rem;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg);
  color: var(--text);
  margin-bottom: 12px;
}
.archive-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 8px;
  max-height: 300px;
  overflow-y: auto;
  padding-right: 4px;
}
.archive-link {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 11px;
  border: 1px solid var(--border);
  border-radius: 8px;
  font-size: 0.88rem;
  color: var(--text);
  background: var(--bg);
}
.archive-link span.cnt { color: var(--muted); font-size: 0.8rem; }
.search-results { list-style: none; padding: 0; margin: 8px 0 0; }
.search-results li { padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 0.9rem; }
.search-results .hit-date { font-weight: 700; margin-right: 8px; }
.footer { text-align: center; color: var(--muted); font-size: 0.84rem; margin-top: 28px; }
"""


def _page_shell(
    *,
    title: str,
    description: str,
    canonical_url: str,
    rss_url: str,
    root_prefix: str,
    repo_url: str,
    starter_url: str,
    content_html: str,
) -> str:
    t = html.escape(title)
    d = html.escape(description, quote=True)
    c = html.escape(canonical_url, quote=True)
    r = html.escape(rss_url, quote=True)
    repo = html.escape(repo_url, quote=True)
    starter = html.escape(starter_url, quote=True)
    home = html.escape(f"{root_prefix}index.html", quote=True)
    feed = html.escape(f"{root_prefix}feed.xml", quote=True)
    return f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{t}</title>
  <meta name="description" content="{d}">
  <link rel="canonical" href="{c}">
  <link rel="alternate" type="application/rss+xml" title="국방·법무 주요 뉴스 브리핑 RSS" href="{r}">
  <meta property="og:type" content="article">
  <meta property="og:title" content="{t}">
  <meta property="og:description" content="{d}">
  <meta property="og:url" content="{c}">
  <style>{_STYLE}</style>
</head>
<body>
  <div class="wrap">
    <header class="topbar">
      <a class="brand" href="{home}">🗞️ 국방·법무 주요 뉴스 브리핑</a>
      <p class="subtitle">매일 아침 171개 키워드로 자동 수집·중복 제거·신선도 검증한 주요 매체 뉴스 아카이브</p>
      <nav class="nav-links">
        <a class="btn btn-primary" href="{home}">최신 브리핑</a>
        <a class="btn" href="{feed}">📡 RSS 구독</a>
        <a class="btn" href="{starter}" target="_blank" rel="noopener noreferrer">🚀 내 저장소에서 돌리기 (@v1)</a>
        <a class="btn" href="{repo}" target="_blank" rel="noopener noreferrer">⭐ GitHub 오픈소스</a>
      </nav>
    </header>
    {content_html}
    <footer class="footer">
      자동 생성 오픈소스: <a href="{repo}" target="_blank" rel="noopener noreferrer">stevelee0119/newsletter_v2</a> ·
      기사 제목과 원문 저작권은 각 언론사에 있습니다.
    </footer>
  </div>
</body>
</html>
"""


def _render_issue_page(
    issue: Issue,
    prev_issue: Issue | None,
    next_issue: Issue | None,
    *,
    site_url: str,
    repo_url: str,
    starter_url: str,
) -> str:
    weekday = WEEKDAYS_KO[issue.day.weekday()]
    prev_btn = (
        f'<a class="btn" href="{html.escape(prev_issue.date_str, quote=True)}.html">← 이전 호 ({html.escape(prev_issue.date_str)})</a>'
        if prev_issue
        else "<span></span>"
    )
    next_btn = (
        f'<a class="btn" href="{html.escape(next_issue.date_str, quote=True)}.html">다음 호 ({html.escape(next_issue.date_str)}) →</a>'
        if next_issue
        else "<span></span>"
    )
    desc = f"{issue.date_str}({weekday}) 국방·군 법무·법조 주요 뉴스 브리핑 ({issue.article_count}건)"
    if issue.titles:
        desc += " — " + " · ".join(issue.titles[:3])
    body = f"""
    <div class="pager">{prev_btn}{next_btn}</div>
    <article class="card">
      <div class="issue-meta">{html.escape(issue.date_str)} ({weekday}) · 수록 링크 {issue.article_count}건</div>
      <h1 class="issue-headline">{html.escape(issue.headline)}</h1>
      {issue.body_html}
    </article>
    <div class="pager">{prev_btn}{next_btn}</div>
    """
    return _page_shell(
        title=f"{issue.date_str} 국방·법무 주요 뉴스 브리핑",
        description=desc[:200],
        canonical_url=f"{site_url}/issues/{issue.date_str}.html",
        rss_url=f"{site_url}/feed.xml",
        root_prefix="../",
        repo_url=repo_url,
        starter_url=starter_url,
        content_html=body,
    )


def _render_index_page(
    issues: list[Issue],
    *,
    site_url: str,
    repo_url: str,
    starter_url: str,
) -> str:
    if not issues:
        empty_html = '<section class="card"><p>아직 발행된 뉴스레터 아카이브가 없습니다.</p></section>'
        return _page_shell(
            title="국방·법무 주요 뉴스 브리핑 아카이브",
            description="국방·군 법무·법조 일간 뉴스 브리핑 웹 아카이브",
            canonical_url=f"{site_url}/",
            rss_url=f"{site_url}/feed.xml",
            root_prefix="",
            repo_url=repo_url,
            starter_url=starter_url,
            content_html=empty_html,
        )

    latest = issues[0]
    weekday = WEEKDAYS_KO[latest.day.weekday()]
    archive_cards = "\n".join(
        f'<a class="archive-link" href="issues/{html.escape(it.date_str, quote=True)}.html">'
        f"<span>{html.escape(it.date_str)} ({WEEKDAYS_KO[it.day.weekday()]})</span>"
        f'<span class="cnt">{it.article_count}건</span></a>'
        for it in issues
    )
    script = """
    <script>
    (function() {
      const input = document.getElementById('q');
      const box = document.getElementById('hits');
      let indexData = null;
      let loading = null;
      function esc(s) {
        return s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      }
      async function ensureIndex() {
        if (indexData) return indexData;
        if (!loading) {
          loading = fetch('search-index.json').then(r => r.json()).then(d => { indexData = d; return d; });
        }
        return loading;
      }
      input.addEventListener('focus', () => { ensureIndex(); }, { once: true });
      input.addEventListener('input', async () => {
        const q = input.value.trim().toLowerCase();
        if (!q) { box.innerHTML = ''; return; }
        const data = await ensureIndex();
        const terms = q.split(/\\s+/).filter(Boolean);
        const matches = [];
        for (const it of data) {
          const matchedTitles = it.titles.filter(t => terms.every(w => t.toLowerCase().includes(w)));
          const dateMatch = terms.every(w => it.date.includes(w));
          if (dateMatch || matchedTitles.length) {
            matches.push({ date: it.date, count: it.count, sample: matchedTitles.slice(0, 3) });
            if (matches.length >= 25) break;
          }
        }
        if (!matches.length) {
          box.innerHTML = '<li class="muted-item">일치하는 호가 없습니다.</li>';
          return;
        }
        box.innerHTML = matches.map(m =>
          '<li><a class="hit-date" href="issues/' + esc(m.date) + '.html">' + esc(m.date) + '</a>' +
          (m.sample.length ? esc(m.sample.join(' · ')) : ('수록 ' + m.count + '건')) + '</li>'
        ).join('');
      });
    })();
    </script>
    """
    content = f"""
    <section class="card">
      <div class="issue-meta">전체 아카이브 {len(issues)}호 ({html.escape(issues[-1].date_str)} ~ {html.escape(latest.date_str)})</div>
      <input id="q" class="search-box" type="search" placeholder="지난 브리핑 제목·키워드·날짜 검색 (예: 헌재, 특검, KF-21, 2026-12)">
      <ul id="hits" class="search-results"></ul>
      <details>
        <summary style="cursor:pointer;font-weight:600;font-size:0.92rem;margin-top:6px;">날짜별 전체 목록 보기 ({len(issues)}호)</summary>
        <div class="archive-grid" style="margin-top:10px;">
          {archive_cards}
        </div>
      </details>
    </section>
    <article class="card">
      <div class="issue-meta">최신호 · {html.escape(latest.date_str)} ({weekday}) · 수록 링크 {latest.article_count}건 · <a href="issues/{html.escape(latest.date_str, quote=True)}.html">고유 주소</a></div>
      <h1 class="issue-headline">{html.escape(latest.headline)}</h1>
      {latest.body_html}
    </article>
    {script}
    """
    return _page_shell(
        title=f"국방·법무 주요 뉴스 브리핑 — 최신호 ({latest.date_str})",
        description=f"매일 아침 자동 생성되는 국방·군 법무·법조 뉴스 브리핑 아카이브 (총 {len(issues)}호, 최신 {latest.date_str})",
        canonical_url=f"{site_url}/",
        rss_url=f"{site_url}/feed.xml",
        root_prefix="",
        repo_url=repo_url,
        starter_url=starter_url,
        content_html=content,
    )


def _xml_escape(text: str) -> str:
    return html.escape(text, quote=True)


def render_rss(issues: list[Issue], *, site_url: str) -> str:
    """최신 RSS_MAX_ITEMS개 호를 RSS 2.0 XML로 렌더링한다."""
    selected = issues[:RSS_MAX_ITEMS]
    if selected:
        first_dt = datetime(selected[0].day.year, selected[0].day.month, selected[0].day.day, 6, 20, tzinfo=KST)
    else:
        first_dt = datetime.now(KST)
    last_build = email.utils.format_datetime(first_dt)

    items_xml: list[str] = []
    for it in selected:
        pub_dt = datetime(it.day.year, it.day.month, it.day.day, 6, 20, tzinfo=KST)
        pub_str = email.utils.format_datetime(pub_dt)
        link = f"{site_url}/issues/{it.date_str}.html"
        items_xml.append(
            f"""    <item>
      <title>{_xml_escape(it.headline)}</title>
      <link>{_xml_escape(link)}</link>
      <guid isPermaLink="true">{_xml_escape(link)}</guid>
      <pubDate>{_xml_escape(pub_str)}</pubDate>
      <description>{_xml_escape(it.body_html)}</description>
    </item>"""
        )

    joined_items = "\n".join(items_xml)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
  <channel>
    <title>국방·법무 주요 뉴스 브리핑</title>
    <link>{_xml_escape(site_url)}/</link>
    <description>국방·군 법무·법조 분야 일간 주요 뉴스 브리핑 아카이브 (newsletter_v2)</description>
    <language>ko</language>
    <lastBuildDate>{_xml_escape(last_build)}</lastBuildDate>
    <atom:link href="{_xml_escape(site_url)}/feed.xml" rel="self" type="application/rss+xml"/>
{joined_items}
  </channel>
</rss>
"""


def render_sitemap(issues: list[Issue], *, site_url: str) -> str:
    urls = [f"  <url><loc>{_xml_escape(site_url)}/</loc></url>"]
    for it in issues:
        loc = f"{site_url}/issues/{it.date_str}.html"
        urls.append(f"  <url><loc>{_xml_escape(loc)}</loc><lastmod>{it.date_str}</lastmod></url>")
    joined = "\n".join(urls)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
{joined}
</urlset>
"""


def build_site(
    archive_dir: Path,
    out_dir: Path,
    *,
    site_url: str = DEFAULT_SITE_URL,
    repo_url: str = DEFAULT_REPO_URL,
    starter_url: str = DEFAULT_STARTER_URL,
) -> int:
    """정적 웹 아카이브·검색 색인·RSS·사이트맵을 out_dir에 생성하고 호 수를 반환한다."""
    clean_site_url = site_url.rstrip("/")
    issues = load_issues(archive_dir)

    issues_dir = out_dir / "issues"
    issues_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    # issues는 최신순(index 0이 가장 최근)이므로 이전 호는 i+1, 다음 호는 i-1
    for i, issue in enumerate(issues):
        prev_issue = issues[i + 1] if i + 1 < len(issues) else None
        next_issue = issues[i - 1] if i > 0 else None
        page_html = _render_issue_page(
            issue,
            prev_issue,
            next_issue,
            site_url=clean_site_url,
            repo_url=repo_url,
            starter_url=starter_url,
        )
        (issues_dir / f"{issue.date_str}.html").write_text(page_html, encoding="utf-8")

    (out_dir / "index.html").write_text(
        _render_index_page(issues, site_url=clean_site_url, repo_url=repo_url, starter_url=starter_url),
        encoding="utf-8",
    )
    search_payload = [{"date": it.date_str, "count": it.article_count, "titles": it.titles} for it in issues]
    (out_dir / "search-index.json").write_text(
        json.dumps(search_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    (out_dir / "feed.xml").write_text(render_rss(issues, site_url=clean_site_url), encoding="utf-8")
    (out_dir / "sitemap.xml").write_text(render_sitemap(issues, site_url=clean_site_url), encoding="utf-8")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {clean_site_url}/sitemap.xml\n", encoding="utf-8")
    return len(issues)


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="newsletters/*.md 정적 웹 아카이브 및 RSS 빌더")
    parser.add_argument("--archive-dir", type=Path, default=root / "newsletters")
    parser.add_argument("--out-dir", type=Path, default=root / "out" / "site")
    parser.add_argument("--site-url", default=os.environ.get("SITE_URL") or DEFAULT_SITE_URL)
    parser.add_argument("--repo-url", default=os.environ.get("REPO_URL") or DEFAULT_REPO_URL)
    parser.add_argument("--starter-url", default=os.environ.get("STARTER_URL") or DEFAULT_STARTER_URL)
    args = parser.parse_args(argv)

    count = build_site(
        args.archive_dir,
        args.out_dir,
        site_url=args.site_url,
        repo_url=args.repo_url,
        starter_url=args.starter_url,
    )
    print(f"정적 사이트 빌드 완료: {count}호 -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
