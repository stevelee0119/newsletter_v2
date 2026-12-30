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
import shutil
import sys
import urllib.parse
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
WEEKDAYS_KO = ("월", "화", "수", "목", "금", "토", "일")

DEFAULT_SITE_URL = "https://stevelee0119.github.io/newsletter_v2"
DEFAULT_REPO_URL = "https://github.com/stevelee0119/newsletter_v2"
DEFAULT_STARTER_URL = "https://github.com/stevelee0119/newsletter_v2-starter"
RSS_MAX_ITEMS = 30

# 링크 공유 미리보기 표지(카카오톡·텔레그램·X 등). 원본은 같은 폴더의 og-cover.svg.
# 카카오톡은 미리보기를 주소별로 보관하므로, 그림을 바꿀 때는 파일 이름도 바꾼다.
COVER_FILE = "og-cover.png"
COVER_PATH = Path(__file__).resolve().parent / "site_assets" / COVER_FILE
COVER_WIDTH = 1200
COVER_HEIGHT = 630
COVER_ALT = "국방·법무 주요 뉴스 브리핑 표지"

_ISSUE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")
_SECTION_HEADERS = tuple(f"{n} " for n in ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"))
_SUBHEADING_RE = re.compile(r"^\[([^\[\]]+)\]$")
_BULLET_PREFIXES = ("• ", "✔️ ", "✅ ", "⭐ ")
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
    plain_text: str = ""
    rss_html: str = ""


def normalize_plain_text(raw_text: str) -> str:
    """발송 원문의 줄 끝 공백과 앞뒤 빈 줄만 정리하고 섹션 간격은 그대로 보존한다."""
    return "\n".join(ln.rstrip() for ln in raw_text.strip().splitlines())


def build_sns_summary(issue: Issue, issue_url: str, *, max_titles: int = 5) -> str:
    """단톡방·SNS 공유용 핵심 기사 요약 + 웹 아카이브 고유 주소 텍스트를 만든다."""
    parts = [issue.headline]
    if issue.titles:
        picked = [f"• {t}" for t in issue.titles[:max_titles]]
        remain = issue.article_count - len(picked)
        if remain > 0:
            picked.append(f"…외 {remain}건 (총 {issue.article_count}건)")
        parts.append("\n".join(picked))
    parts.append(f"👉 전체 브리핑 보기: {issue_url}")
    return "\n\n".join(parts)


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

    sec_starts = [i for i in range(idx, len(lines)) if lines[i].strip().startswith(_SECTION_HEADERS)]
    section_plain_by_idx: dict[int, str] = {}
    for pos, start_i in enumerate(sec_starts):
        end_i = sec_starts[pos + 1] if pos + 1 < len(sec_starts) else len(lines)
        sec_lines = [ln.rstrip() for ln in lines[start_i:end_i] if ln.strip() != "//끝//"]
        sec_body = "\n".join(sec_lines).strip()
        section_plain_by_idx[start_i] = f"{headline}\n\n{sec_body}" if headline else sec_body

    html_parts: list[str] = []
    rss_parts: list[str] = []
    in_list = False
    article_count = 0
    titles: list[str] = []

    def emit(fragment: str, *, rss_fragment: str | None = None) -> None:
        html_parts.append(fragment)
        rss_parts.append(fragment if rss_fragment is None else rss_fragment)

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            emit("</ul>")
            in_list = False

    def open_list() -> None:
        nonlocal in_list
        if not in_list:
            emit('<ul class="news-list">')
            in_list = True

    while idx < len(lines):
        line = lines[idx].strip()
        if not line:
            idx += 1
            continue

        if line == "//끝//":
            close_list()
            emit('<p class="end-mark">//끝//</p>')
            idx += 1
            continue

        if line.startswith(_SECTION_HEADERS):
            close_list()
            sec_copy = html.escape(section_plain_by_idx.get(idx, line), quote=True)
            sec_h2 = f'<h2 class="sec-title">{html.escape(line)}</h2>'
            emit(
                f'<div class="sec-head">{sec_h2}'
                f'<button type="button" class="btn-sec-copy" data-copy="{sec_copy}" '
                f'data-done="✅ 섹션 복사됨">📋 섹션 복사</button></div>',
                rss_fragment=sec_h2,
            )
            idx += 1
            continue

        sub = _SUBHEADING_RE.match(line)
        if sub:
            close_list()
            emit(f'<h3 class="sub-title">{html.escape(line)}</h3>')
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

                marker_cls = "marker-pin" if marker in ("✔️", "✅", "⭐") else "marker-dot"
                emit(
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
                emit(
                    f'<li class="news-item schedule-item">{html.escape(prefix_text)}'
                    f'<a href="{href}" target="_blank" rel="noopener noreferrer">{html.escape(url_text)}</a></li>'
                )
                idx += 1
                continue

            open_list()
            emit(f'<li class="news-item muted-item">{html.escape(line)}</li>')
            idx += 1
            continue

        close_list()
        if _is_http_url(line):
            href = html.escape(line, quote=True)
            emit(
                f'<p class="raw-link"><a href="{href}" target="_blank" rel="noopener noreferrer">{html.escape(line)}</a></p>'
            )
        else:
            emit(f"<p>{html.escape(line)}</p>")
        idx += 1

    close_list()
    return Issue(
        date_str=date_str,
        day=day,
        headline=headline,
        body_html="\n".join(html_parts),
        article_count=article_count,
        titles=titles,
        plain_text=normalize_plain_text(raw_text),
        rss_html="\n".join(rss_parts),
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
  --ok: #15803d;
  --ok-soft: #dcfce7;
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
    --ok: #4ade80;
    --ok-soft: #14532d;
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
button { font-family: inherit; cursor: pointer; }
.wrap { max-width: 880px; margin: 0 auto; padding: 24px 16px 64px; }
.nav-links { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 12px; }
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
  text-decoration: none;
  transition: border-color 0.15s, background 0.15s;
}
.btn:hover { border-color: var(--accent); text-decoration: none; }
.btn-primary { background: var(--accent-soft); border-color: var(--accent); color: var(--accent); }
.btn.is-copied, .btn-sec-copy.is-copied {
  background: var(--ok-soft);
  border-color: var(--ok);
  color: var(--ok);
}
.card {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 22px 24px;
  margin-bottom: 20px;
}
.issue-meta { color: var(--muted); font-size: 0.88rem; margin-bottom: 6px; }
.issue-headline { font-size: 1.32rem; font-weight: 800; margin: 0 0 14px; line-height: 1.4; }
.share-box {
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px 14px;
  margin: 0 0 18px;
}
.share-box-bottom { margin: 22px 0 0; }
.share-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.share-hint { margin: 8px 0 0; font-size: 0.82rem; color: var(--muted); line-height: 1.5; }
.sec-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 28px 0 12px;
  padding-bottom: 6px;
  border-bottom: 2px solid var(--border);
}
.sec-title {
  font-size: 1.12rem;
  font-weight: 800;
  margin: 28px 0 12px;
  padding-bottom: 6px;
  border-bottom: 2px solid var(--border);
}
.sec-head .sec-title {
  margin: 0;
  padding-bottom: 0;
  border-bottom: none;
}
.btn-sec-copy {
  flex-shrink: 0;
  padding: 3px 9px;
  border-radius: 6px;
  font-size: 0.78rem;
  font-weight: 600;
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--muted);
}
.btn-sec-copy:hover { border-color: var(--accent); color: var(--accent); }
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
.copy-toast {
  position: fixed;
  left: 50%;
  bottom: 24px;
  transform: translateX(-50%) translateY(16px);
  background: #0f172a;
  color: #f8fafc;
  border: 1px solid #334155;
  padding: 10px 16px;
  border-radius: 999px;
  font-size: 0.86rem;
  font-weight: 600;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.25);
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.18s ease, transform 0.18s ease;
  z-index: 1000;
  max-width: calc(100vw - 32px);
  text-align: center;
}
.copy-toast.is-visible { opacity: 1; transform: translateX(-50%) translateY(0); }
.rss-modal {
  border: none;
  border-radius: 14px;
  padding: 0;
  max-width: 520px;
  width: calc(100% - 32px);
  background: var(--card);
  color: var(--text);
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.35);
}
.rss-modal::backdrop { background: rgba(15, 23, 42, 0.55); }
.rss-modal-box { padding: 22px 24px; border: 1px solid var(--border); border-radius: 14px; }
.rss-modal-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 8px; }
.rss-modal-title { font-size: 1.12rem; font-weight: 800; margin: 0; }
.rss-modal-desc { font-size: 0.9rem; color: var(--muted); margin: 0 0 14px; line-height: 1.55; }
.rss-label { font-size: 0.82rem; font-weight: 700; color: var(--muted); margin: 14px 0 6px; }
.rss-url-row { display: flex; gap: 8px; flex-wrap: wrap; }
.rss-url-input {
  flex: 1 1 240px;
  padding: 8px 10px;
  font-size: 0.85rem;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg);
  color: var(--text);
}
.rss-apps { display: flex; flex-wrap: wrap; gap: 8px; }
.rss-slack-box {
  background: var(--bg);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  font-size: 0.84rem;
}
.rss-slack-code {
  display: block;
  margin: 6px 0 8px;
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--card);
  border: 1px solid var(--border);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 0.8rem;
  word-break: break-all;
}
.rss-modal-foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  font-size: 0.83rem;
}
"""

_COMMON_SCRIPT = """
  <script>
  (function() {
    const toast = document.getElementById('copy-toast');
    let toastTimer = null;
    function showToast(msg) {
      if (!toast) return;
      toast.textContent = msg;
      toast.classList.add('is-visible');
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => toast.classList.remove('is-visible'), 2200);
    }
    async function writeClipboard(text) {
      if (navigator.clipboard && window.isSecureContext) {
        try {
          await navigator.clipboard.writeText(text);
          return true;
        } catch (_) {}
      }
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-9999px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, ta.value.length);
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (_) {}
      document.body.removeChild(ta);
      return ok;
    }
    function markCopied(btn) {
      if (!btn._origLabel) btn._origLabel = btn.textContent;
      btn.textContent = btn.getAttribute('data-done') || '✅ 복사됨';
      btn.classList.add('is-copied');
      clearTimeout(btn._copyTimer);
      btn._copyTimer = setTimeout(() => {
        btn.textContent = btn._origLabel;
        btn.classList.remove('is-copied');
      }, 2000);
    }
    document.addEventListener('click', async (e) => {
      const rssOpen = e.target.closest('[data-open-rss]');
      if (rssOpen && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
        const modal = document.getElementById('rss-modal');
        if (modal) {
          e.preventDefault();
          if (typeof modal.showModal === 'function') modal.showModal();
          else modal.setAttribute('open', '');
        }
        return;
      }
      const rssClose = e.target.closest('[data-close-rss]');
      if (rssClose) {
        const modal = document.getElementById('rss-modal');
        if (modal) {
          if (typeof modal.close === 'function' && modal.open) modal.close();
          else modal.removeAttribute('open');
        }
        return;
      }
      const btn = e.target.closest('[data-copy], [data-copy-kind]');
      if (!btn) return;
      let text = btn.getAttribute('data-copy');
      const kind = btn.getAttribute('data-copy-kind');
      if (kind) {
        const article = btn.closest('article');
        const holder = article && article.querySelector('.share-payloads');
        text = holder ? holder.getAttribute('data-' + kind) : '';
      }
      if (!text) return;
      const ok = await writeClipboard(text);
      if (!ok) {
        showToast('복사에 실패했습니다. 브라우저 권한을 확인해 주세요.');
        return;
      }
      markCopied(btn);
      if (kind === 'summary') {
        showToast('요약과 아카이브 링크가 복사되었습니다. 단톡방·SNS에 붙여넣으세요.');
      } else if (kind === 'full' || btn.classList.contains('btn-sec-copy')) {
        showToast('원문이 복사되었습니다. 카카오톡·텔레그램 등에 바로 붙여넣으세요.');
      } else {
        showToast('클립보드에 복사되었습니다.');
      }
    });
    const rssModal = document.getElementById('rss-modal');
    if (rssModal) {
      rssModal.addEventListener('click', (e) => {
        if (e.target === rssModal) {
          if (typeof rssModal.close === 'function') rssModal.close();
          else rssModal.removeAttribute('open');
        }
      });
    }
  })();
  </script>
"""


def _render_share_controls(issue: Issue, *, issue_url: str) -> tuple[str, str, str]:
    """(숨은 복사 데이터 태그, 상단 복사 바, 하단 복사 바) HTML 튜플을 반환한다."""
    full_attr = html.escape(issue.plain_text, quote=True)
    summary_attr = html.escape(build_sns_summary(issue, issue_url), quote=True)
    payloads = f'<div class="share-payloads" hidden data-full="{full_attr}" data-summary="{summary_attr}"></div>'
    buttons = (
        '<div class="share-actions">'
        '<button type="button" class="btn btn-primary" data-copy-kind="full" data-done="✅ 전문 복사됨!">'
        "📋 전문 복사 (카톡·텔레그램용)</button>"
        '<button type="button" class="btn" data-copy-kind="summary" data-done="✅ 요약+링크 복사됨!">'
        "📝 요약+링크 복사 (단톡방·SNS용)</button>"
        "</div>"
    )
    top_bar = (
        f'<div class="share-box">{buttons}'
        '<p class="share-hint">모든 기사 제목·링크 원문을 그대로 붙여넣으려면 <strong>전문 복사</strong>(또는 각 섹션 오른쪽 '
        "<strong>섹션 복사</strong>), 핵심 5건과 웹 아카이브 주소만 짧게 전파하려면 <strong>요약+링크 복사</strong>를 누르세요.</p>"
        "</div>"
    )
    bottom_bar = f'<div class="share-box share-box-bottom">{buttons}</div>'
    return payloads, top_bar, bottom_bar


def _render_nav_links(*, root_prefix: str, repo_url: str, starter_url: str) -> str:
    home = html.escape(f"{root_prefix}index.html", quote=True)
    rss_guide = html.escape(f"{root_prefix}rss.html", quote=True)
    starter = html.escape(starter_url, quote=True)
    repo = html.escape(repo_url, quote=True)
    return (
        '<nav class="nav-links">'
        f'<a class="btn btn-primary" href="{home}">최신 브리핑</a>'
        f'<a class="btn" href="{rss_guide}" data-open-rss="1">📡 RSS 구독</a>'
        f'<a class="btn" href="{starter}" target="_blank" rel="noopener noreferrer">🚀 내 저장소에서 돌리기 (@v1)</a>'
        f'<a class="btn" href="{repo}" target="_blank" rel="noopener noreferrer">⭐ GitHub 오픈소스</a>'
        "</nav>"
    )


def _page_shell(
    *,
    title: str,
    description: str,
    canonical_url: str,
    cover_url: str,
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
    cover = html.escape(cover_url, quote=True)
    cover_alt = html.escape(COVER_ALT, quote=True)
    repo = html.escape(repo_url, quote=True)
    rss_guide = html.escape(f"{root_prefix}rss.html", quote=True)
    feed = html.escape(f"{root_prefix}feed.xml", quote=True)
    encoded_rss = urllib.parse.quote(rss_url, safe="")
    feedly_url = html.escape(f"https://feedly.com/i/subscription/feed%2F{encoded_rss}", quote=True)
    inoreader_url = html.escape(f"https://www.inoreader.com/?add_feed={encoded_rss}", quote=True)
    feed_app_url = html.escape(f"feed:{rss_url}", quote=True)
    slack_cmd = html.escape(f"/feed subscribe {rss_url}", quote=True)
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
  <meta property="og:site_name" content="국방·법무 주요 뉴스 브리핑">
  <meta property="og:locale" content="ko_KR">
  <meta property="og:title" content="{t}">
  <meta property="og:description" content="{d}">
  <meta property="og:url" content="{c}">
  <meta property="og:image" content="{cover}">
  <meta property="og:image:type" content="image/png">
  <meta property="og:image:width" content="{COVER_WIDTH}">
  <meta property="og:image:height" content="{COVER_HEIGHT}">
  <meta property="og:image:alt" content="{cover_alt}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{t}">
  <meta name="twitter:description" content="{d}">
  <meta name="twitter:image" content="{cover}">
  <meta name="twitter:image:alt" content="{cover_alt}">
  <style>{_STYLE}</style>
</head>
<body>
  <div class="wrap">
    {content_html}
    <footer class="footer">
      자동 생성 오픈소스: <a href="{repo}" target="_blank" rel="noopener noreferrer">stevelee0119/newsletter_v2</a> ·
      기사 제목과 원문 저작권은 각 언론사에 있습니다.
    </footer>
  </div>
  <dialog id="rss-modal" class="rss-modal" aria-labelledby="rss-modal-title">
    <div class="rss-modal-box">
      <div class="rss-modal-head">
        <h2 id="rss-modal-title" class="rss-modal-title">📡 RSS로 매일 자동 받아보기</h2>
        <button type="button" class="btn" data-close-rss="1">닫기</button>
      </div>
      <p class="rss-modal-desc">RSS 리더 앱이나 슬랙(Slack)·아웃룩에 피드 주소를 한 번 등록해 두면 매일 아침 새 브리핑이 자동으로 들어옵니다.</p>
      <div class="rss-label">1. 자주 쓰는 RSS 리더에서 바로 구독</div>
      <div class="rss-apps">
        <a class="btn btn-primary" href="{feedly_url}" target="_blank" rel="noopener noreferrer">🟢 Feedly에서 구독</a>
        <a class="btn btn-primary" href="{inoreader_url}" target="_blank" rel="noopener noreferrer">🔵 Inoreader에서 구독</a>
        <a class="btn" href="{feed_app_url}">📲 기본 RSS 앱 열기</a>
      </div>
      <div class="rss-label">2. RSS 주소 직접 복사 (아웃룩·NetNewsWire·Reeder 등)</div>
      <div class="rss-url-row">
        <input type="text" class="rss-url-input" value="{r}" readonly aria-label="RSS 피드 주소">
        <button type="button" class="btn btn-primary" data-copy="{r}" data-done="✅ 주소 복사됨!">📋 주소 복사</button>
      </div>
      <div class="rss-label">3. 슬랙(Slack) 채널에서 매일 아침 자동 수신</div>
      <div class="rss-slack-box">
        원하는 슬랙 채널 입력창에 아래 명령어를 붙여넣으세요.
        <code class="rss-slack-code">{slack_cmd}</code>
        <button type="button" class="btn" data-copy="{slack_cmd}" data-done="✅ 명령어 복사됨!">📋 슬랙 명령어 복사</button>
      </div>
      <div class="rss-modal-foot">
        <span><a href="{rss_guide}">구독 안내 페이지</a> · <a href="{feed}" target="_blank" rel="noopener noreferrer">원본 XML (feed.xml)</a></span>
        <button type="button" class="btn" data-close-rss="1">확인</button>
      </div>
    </div>
  </dialog>
  <div id="copy-toast" class="copy-toast" role="status" aria-live="polite"></div>
{_COMMON_SCRIPT}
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
    issue_url = f"{site_url}/issues/{issue.date_str}.html"
    payloads, top_share, bottom_share = _render_share_controls(issue, issue_url=issue_url)
    nav_html = _render_nav_links(root_prefix="../", repo_url=repo_url, starter_url=starter_url)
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
    meta_links: list[str] = []
    if prev_issue:
        meta_links.append(f'<a href="{html.escape(prev_issue.date_str, quote=True)}.html">← 이전 호</a>')
    if next_issue:
        meta_links.append(f'<a href="{html.escape(next_issue.date_str, quote=True)}.html">다음 호 →</a>')
    meta_tail = (" · " + " · ".join(meta_links)) if meta_links else ""
    desc = f"{issue.date_str}({weekday}) 국방·군 법무·법조 주요 뉴스 브리핑 ({issue.article_count}건)"
    if issue.titles:
        desc += " — " + " · ".join(issue.titles[:3])
    body = f"""
    <article class="card">
      {payloads}
      <div class="issue-meta">{html.escape(issue.date_str)} ({weekday}) · 수록 링크 {issue.article_count}건{meta_tail}</div>
      <h1 class="issue-headline">{html.escape(issue.headline)}</h1>
      {nav_html}
      {top_share}
      {issue.body_html}
      {bottom_share}
    </article>
    <div class="pager">{prev_btn}{next_btn}</div>
    """
    return _page_shell(
        title=f"{issue.date_str} 국방·법무 주요 뉴스 브리핑",
        description=desc[:200],
        canonical_url=issue_url,
        cover_url=f"{site_url}/{COVER_FILE}",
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
    nav_html = _render_nav_links(root_prefix="", repo_url=repo_url, starter_url=starter_url)
    if not issues:
        empty_html = f'<section class="card">{nav_html}<p>아직 발행된 뉴스레터 아카이브가 없습니다.</p></section>'
        return _page_shell(
            title="국방·법무 주요 뉴스 브리핑 아카이브",
            description="국방·군 법무·법조 일간 뉴스 브리핑 웹 아카이브",
            canonical_url=f"{site_url}/",
            cover_url=f"{site_url}/{COVER_FILE}",
            rss_url=f"{site_url}/feed.xml",
            root_prefix="",
            repo_url=repo_url,
            starter_url=starter_url,
            content_html=empty_html,
        )

    latest = issues[0]
    weekday = WEEKDAYS_KO[latest.day.weekday()]
    latest_url = f"{site_url}/issues/{latest.date_str}.html"
    payloads, top_share, bottom_share = _render_share_controls(latest, issue_url=latest_url)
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
    <article class="card">
      {payloads}
      <div class="issue-meta">최신호 · {html.escape(latest.date_str)} ({weekday}) · 수록 링크 {latest.article_count}건 · <a href="issues/{html.escape(latest.date_str, quote=True)}.html">고유 주소</a> · <a href="#archive">지난 호 검색 ↓</a></div>
      <h1 class="issue-headline">{html.escape(latest.headline)}</h1>
      {nav_html}
      {top_share}
      {latest.body_html}
      {bottom_share}
    </article>
    <section id="archive" class="card">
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
    {script}
    """
    return _page_shell(
        title=f"국방·법무 주요 뉴스 브리핑 — 최신호 ({latest.date_str})",
        description=f"매일 아침 자동 생성되는 국방·군 법무·법조 뉴스 브리핑 아카이브 (총 {len(issues)}호, 최신 {latest.date_str})",
        canonical_url=f"{site_url}/",
        cover_url=f"{site_url}/{COVER_FILE}",
        rss_url=f"{site_url}/feed.xml",
        root_prefix="",
        repo_url=repo_url,
        starter_url=starter_url,
        content_html=content,
    )


def _xml_escape(text: str) -> str:
    return html.escape(text, quote=True)


def _render_rss_guide_page(
    issues: list[Issue],
    *,
    site_url: str,
    repo_url: str,
    starter_url: str,
) -> str:
    """브라우저에서 바로 구독할 수 있는 표준 HTML5 RSS 구독 안내 페이지(rss.html)를 렌더링한다."""
    rss_url = f"{site_url}/feed.xml"
    nav_html = _render_nav_links(root_prefix="", repo_url=repo_url, starter_url=starter_url)
    encoded_rss = urllib.parse.quote(rss_url, safe="")
    feedly_url = html.escape(f"https://feedly.com/i/subscription/feed%2F{encoded_rss}", quote=True)
    inoreader_url = html.escape(f"https://www.inoreader.com/?add_feed={encoded_rss}", quote=True)
    feed_app_url = html.escape(f"feed:{rss_url}", quote=True)
    escaped_rss = html.escape(rss_url, quote=True)
    slack_cmd = html.escape(f"/feed subscribe {rss_url}", quote=True)
    recent_items = "\n".join(
        f'<li><a class="hit-date" href="issues/{html.escape(it.date_str, quote=True)}.html">'
        f"{html.escape(it.date_str)} ({WEEKDAYS_KO[it.day.weekday()]})</a>"
        f"{html.escape(it.headline)}</li>"
        for it in issues[:RSS_MAX_ITEMS]
    )
    recent_block = (
        f'<ul class="search-results">{recent_items}</ul>'
        if recent_items
        else '<p class="muted-item">아직 발행된 호가 없습니다.</p>'
    )
    body = f"""
    <section class="card">
      <div class="issue-meta">📡 RSS 2.0 자동 구독 안내</div>
      <h1 class="issue-headline">RSS로 매일 아침 새 브리핑 자동 받아보기</h1>
      {nav_html}
      <p class="rss-modal-desc">
        RSS 리더 앱이나 슬랙(Slack)·아웃룩에 아래 피드 주소를 한 번 등록해 두면 새 브리핑이 발행될 때마다 자동으로 도착합니다.
      </p>
      <div class="rss-label">1. 자주 쓰는 RSS 리더 앱에서 바로 구독</div>
      <div class="rss-apps">
        <a class="btn btn-primary" href="{feedly_url}" target="_blank" rel="noopener noreferrer">🟢 Feedly에서 구독</a>
        <a class="btn btn-primary" href="{inoreader_url}" target="_blank" rel="noopener noreferrer">🔵 Inoreader에서 구독</a>
        <a class="btn" href="{feed_app_url}">📲 기본 RSS 앱 열기</a>
      </div>
      <div class="rss-label">2. RSS 피드 주소 복사 (아웃룩·NetNewsWire·Reeder 등)</div>
      <div class="rss-url-row">
        <input type="text" class="rss-url-input" value="{escaped_rss}" readonly aria-label="RSS 피드 주소">
        <button type="button" class="btn btn-primary" data-copy="{escaped_rss}" data-done="✅ 주소 복사됨!">📋 주소 복사</button>
      </div>
      <div class="rss-label">3. 슬랙(Slack) 채널에서 매일 아침 자동 수신</div>
      <div class="rss-slack-box">
        원하는 슬랙 채널 입력창에 아래 명령어를 붙여넣으면 매일 아침 새 브리핑이 자동으로 올라옵니다.
        <code class="rss-slack-code">{slack_cmd}</code>
        <button type="button" class="btn" data-copy="{slack_cmd}" data-done="✅ 명령어 복사됨!">📋 슬랙 명령어 복사</button>
      </div>
      <div class="rss-modal-foot">
        <span>기계 판독용 원본 XML 피드: <a href="feed.xml" target="_blank" rel="noopener noreferrer">feed.xml</a></span>
        <a class="btn" href="index.html">← 최신 브리핑 보기</a>
      </div>
    </section>
    <section class="card">
      <div class="issue-meta">피드에 수록된 최근 브리핑 ({min(len(issues), RSS_MAX_ITEMS)}호)</div>
      {recent_block}
    </section>
    """
    return _page_shell(
        title="RSS 구독 안내 — 국방·법무 주요 뉴스 브리핑",
        description="Feedly·Inoreader·슬랙·아웃룩에서 국방·법무 주요 뉴스 브리핑을 RSS로 매일 자동 구독하는 방법",
        canonical_url=f"{site_url}/rss.html",
        cover_url=f"{site_url}/{COVER_FILE}",
        rss_url=rss_url,
        root_prefix="",
        repo_url=repo_url,
        starter_url=starter_url,
        content_html=body,
    )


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
        desc_html = it.rss_html or it.body_html
        items_xml.append(
            f"""    <item>
      <title>{_xml_escape(it.headline)}</title>
      <link>{_xml_escape(link)}</link>
      <guid isPermaLink="true">{_xml_escape(link)}</guid>
      <pubDate>{_xml_escape(pub_str)}</pubDate>
      <description>{_xml_escape(desc_html)}</description>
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
    urls = [
        f"  <url><loc>{_xml_escape(site_url)}/</loc></url>",
        f"  <url><loc>{_xml_escape(site_url)}/rss.html</loc></url>",
    ]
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
    shutil.copyfile(COVER_PATH, out_dir / COVER_FILE)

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
    (out_dir / "rss.html").write_text(
        _render_rss_guide_page(issues, site_url=clean_site_url, repo_url=repo_url, starter_url=starter_url),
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
