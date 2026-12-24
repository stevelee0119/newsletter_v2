"""발송 모듈 — 텔레그램 봇 발송(유일한 채널).

일시적 네트워크 오류·429/5xx는 지수 백오프로 재시도하고, 4,000자 단위로 나눠 보낸다.
"""

from __future__ import annotations

import html
import logging
import os
import re
import time

import requests

log = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"
TELEGRAM_CHUNK = 4000
TELEGRAM_INTER_CHUNK_DELAY = 0.5

_SECTION_HEADERS = tuple(f"{n} " for n in ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"))
_SUBHEADING_RE = re.compile(r"^\[[^\[\]]+\]$")

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
DEFAULT_MAX_ATTEMPTS = 4
DEFAULT_RETRY_BASE_DELAY = 1.5


def _raise_with_body(resp: requests.Response) -> None:
    """실패 시 응답 본문(정확한 오류 코드/메시지)까지 예외 메시지에 포함시킨다."""
    try:
        resp.raise_for_status()
    except requests.HTTPError as e:
        raise requests.HTTPError(f"{e} | 응답 본문: {resp.text[:500]}", response=resp) from None


def _retry_delay(attempt: int, base_delay: float, resp: requests.Response | None = None) -> float:
    """재시도 대기 시간(초) 계산 — 429 응답의 Retry-After / retry_after 우선 반영."""
    if resp is not None and resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), 1.0)
            except ValueError:
                pass
        try:
            body = resp.json()
            ra = (body.get("parameters") or {}).get("retry_after") or body.get("retry_after")
            if ra is not None:
                return max(float(ra), 1.0)
        except Exception:
            pass
    return base_delay * (2 ** (attempt - 1))


def _request_with_retry(
    method: str,
    url: str,
    *,
    label: str = "HTTP 요청",
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    base_delay: float = DEFAULT_RETRY_BASE_DELAY,
    **kwargs,
) -> requests.Response:
    """일시적 네트워크 오류(ConnectionResetError·Timeout 등) 및 429/5xx 응답 시 지수 백오프로 재시도."""
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        req_kwargs = dict(kwargs)
        if attempt > 1:
            # 반쯤 닫힌 연결 풀 소켓 재사용을 피하기 위해 재시도 시 새 TCP 연결 사용
            headers = dict(req_kwargs.get("headers") or {})
            headers.setdefault("Connection", "close")
            req_kwargs["headers"] = headers
        try:
            resp = requests.request(method, url, **req_kwargs)
            if resp.status_code in RETRYABLE_STATUS_CODES and attempt < max_attempts:
                delay = _retry_delay(attempt, base_delay, resp)
                log.warning(
                    "%s 일시적 HTTP %d (시도 %d/%d) — %.1f초 후 재시도",
                    label, resp.status_code, attempt, max_attempts, delay,
                )
                time.sleep(delay)
                continue
            return resp
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last_exc = e
            if attempt >= max_attempts:
                raise
            delay = _retry_delay(attempt, base_delay)
            log.warning(
                "%s 네트워크 오류 (시도 %d/%d): %s — %.1f초 후 재시도",
                label, attempt, max_attempts, e, delay,
            )
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


# ---------------------------------------------------------------- 텔레그램

def _is_bold_line(line: str) -> bool:
    """기사가 아닌 최상단 제목·대제목·소제목·끝 표시 줄인지 판별."""
    if not line:
        return False
    if line == "//끝//":
        return True
    if line.startswith("🗞️ [") and line.endswith("] 🗞️"):
        return True
    if line.startswith(_SECTION_HEADERS):
        return True
    return bool(_SUBHEADING_RE.match(line))


def _format_telegram_html(text: str) -> str:
    """텔레그램 HTML parse_mode용 변환 — 기사가 아닌 제목·소제목·끝 표시만 <b>…</b> 처리.

    본문·URL의 '<', '>', '&'는 html.escape로 이스케이프해 HTML 파싱 오류를 방지한다.
    """
    out: list[str] = []
    for line in text.split("\n"):
        escaped = html.escape(line, quote=False)
        if _is_bold_line(line.strip()):
            out.append(f"<b>{escaped}</b>")
        else:
            out.append(escaped)
    return "\n".join(out)


def send_telegram(full_text: str) -> bool:
    """텔레그램 봇으로 전문 발송 (4,000자 단위 분할, HTML 강조, 청크별 자동 재시도)."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        log.info("텔레그램 설정 없음 — 건너뜀")
        return False

    chunks = _split_text(full_text, TELEGRAM_CHUNK)
    url = TELEGRAM_API.format(token=token, method="sendMessage")
    for idx, chunk in enumerate(chunks, start=1):
        if idx > 1:
            time.sleep(TELEGRAM_INTER_CHUNK_DELAY)
        try:
            resp = _request_with_retry(
                "POST",
                url,
                label=f"텔레그램 발송({idx}/{len(chunks)})",
                json={
                    "chat_id": chat_id,
                    "text": _format_telegram_html(chunk),
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                timeout=20,
            )
            _raise_with_body(resp)
        except Exception as e:
            log.error("텔레그램 발송 실패 (청크 %d/%d): %s", idx, len(chunks), e)
            return False
    log.info("텔레그램 발송 완료 (%d개 메시지)", len(chunks))
    return True


def _split_text(text: str, limit: int) -> list[str]:
    """텔레그램 메시지 길이 상한에 맞춰 분할.

    단순 줄바꿈 기준으로 자르면 섹션 헤더만 앞 메시지에 남거나 기사 제목과
    URL 줄이 서로 다른 메시지로 쪼개질 수 있으므로, 완결된 기사 항목(URL 줄
    또는 단일 줄 불릿) 뒤이면서 다음 줄이 단독 URL이나 종결 표식('//끝//')이
    아닌 경계를 우선 선택한다.
    """
    chunks: list[str] = []
    remaining = text
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        best_cut = -1
        idx = 0
        while True:
            nl = remaining.find("\n", idx, limit)
            if nl == -1:
                break
            pos = nl + 1
            before = remaining[:nl].rstrip("\n")
            after = remaining[pos:].lstrip("\n")
            if before and after:
                last_line = before.rsplit("\n", 1)[-1].strip()
                next_line = after.split("\n", 1)[0].strip()
                if (
                    last_line.startswith(("http://", "https://", "• ", "✔️ ", "✅ "))
                    and not next_line.startswith(("http://", "https://"))
                    and next_line != "//끝//"
                ):
                    best_cut = nl
            idx = pos
        cut = best_cut if best_cut > 0 else remaining.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(remaining[:cut].rstrip("\n"))
        remaining = remaining[cut:].lstrip("\n")
    return chunks


# ---------------------------------------------------------------- 발송

def deliver(full_text: str) -> bool:
    """텔레그램으로 전문을 발송한다(유일한 발송 채널). 성공 여부를 반환."""
    return send_telegram(full_text)
