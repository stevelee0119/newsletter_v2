"""발송 모듈 — 카카오톡 '나에게 보내기'(1순위) + 텔레그램(2순위) + Notion 동기화.

카카오 액세스 토큰은 리프레시 토큰으로 매회 갱신하며, 카카오가 새 리프레시
토큰을 발급하면 GH_PAT가 설정된 경우 GitHub Secret을 자동 갱신한다.

Notion 동기화는 카카오톡 발송과 동시에 실행되는 아카이브 채널로, 카카오·
텔레그램 성공 여부와 무관하게(선택 설정된 경우) 별도로 시도된다.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import time

import requests

log = logging.getLogger(__name__)

KAKAO_TOKEN_URL = "https://kauth.kakao.com/oauth/token"
KAKAO_MEMO_URL = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
TELEGRAM_API = "https://api.telegram.org/bot{token}/{method}"
TELEGRAM_CHUNK = 4000
TELEGRAM_INTER_CHUNK_DELAY = 0.5
NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"
NOTION_BLOCK_LIMIT = 100  # 단일 요청당 최대 자식 블록 수
NOTION_RICH_TEXT_LIMIT = 1900  # Notion rich_text content 최대 2000자 여유분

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


# ---------------------------------------------------------------- 카카오

def _kakao_refresh_access_token() -> str | None:
    """리프레시 토큰으로 액세스 토큰 발급. 회전된 리프레시 토큰은 Secret에 재저장.

    카카오 앱의 [카카오 로그인 > 보안]에서 Client Secret을 활성화한 경우
    KAKAO_CLIENT_SECRET 환경변수도 함께 설정해야 한다(미설정 시 401 오류).
    """
    rest_key = os.environ.get("KAKAO_REST_API_KEY")
    refresh_token = os.environ.get("KAKAO_REFRESH_TOKEN")
    if not rest_key or not refresh_token:
        return None

    token_data = {
        "grant_type": "refresh_token",
        "client_id": rest_key,
        "refresh_token": refresh_token,
    }
    client_secret = os.environ.get("KAKAO_CLIENT_SECRET")
    if client_secret:
        token_data["client_secret"] = client_secret

    resp = _request_with_retry(
        "POST", KAKAO_TOKEN_URL, label="카카오 토큰 갱신", data=token_data, timeout=20
    )
    _raise_with_body(resp)
    data = resp.json()

    new_refresh = data.get("refresh_token")
    if new_refresh and new_refresh != refresh_token:
        log.info("카카오 리프레시 토큰이 회전되었습니다. Secret 갱신 시도.")
        if not update_github_secret("KAKAO_REFRESH_TOKEN", new_refresh):
            log.warning(
                "GH_PAT 미설정/실패 — KAKAO_REFRESH_TOKEN Secret을 수동으로 갱신하세요: %s...",
                new_refresh[:8],
            )
    return data["access_token"]


def send_kakao(summary: str, link_url: str) -> bool:
    """카카오톡 '나에게 보내기' — 요약 + 전체보기 링크.

    summary에는 이미 링크가 본문 텍스트로 포함되어 있다(버튼 렌더링 여부와
    무관하게 항상 보이도록). 버튼은 보조 수단으로 buttons 배열을 사용한다
    (button_title 단일 필드보다 최신 문서 기준 필드).
    """
    try:
        access_token = _kakao_refresh_access_token()
        if not access_token:
            log.info("카카오 설정 없음 — 건너뜀")
            return False
        if not link_url:
            log.warning("link_url이 비어있습니다 — 버튼 없이 텍스트만 발송됩니다")
        template = {
            "object_type": "text",
            "text": summary[:200],
            "link": {"web_url": link_url, "mobile_web_url": link_url},
        }
        if link_url:
            template["buttons"] = [
                {"title": "전체 보기", "link": {"web_url": link_url, "mobile_web_url": link_url}}
            ]
        log.info("카카오톡 전송 템플릿: %s", json.dumps(template, ensure_ascii=False))
        resp = _request_with_retry(
            "POST",
            KAKAO_MEMO_URL,
            label="카카오톡 발송",
            headers={"Authorization": f"Bearer {access_token}"},
            data={"template_object": json.dumps(template, ensure_ascii=False)},
            timeout=20,
        )
        _raise_with_body(resp)
        log.info("카카오톡 발송 완료 (응답: %s)", resp.text[:300])
        return True
    except Exception as e:
        log.error("카카오톡 발송 실패: %s", e)
        return False


# ---------------------------------------------------------------- 텔레그램

def send_telegram(full_text: str) -> bool:
    """텔레그램 봇으로 전문 발송 (4,000자 단위 분할, 청크별 자동 재시도)."""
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
                    "text": chunk,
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
                    last_line.startswith(("http://", "https://", "• "))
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


# ---------------------------------------------------------------- Notion

def _notion_headers() -> dict:
    return {
        "Authorization": f"Bearer {os.environ['NOTION_API_KEY']}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }


def _notion_title_property(database_id: str, headers: dict) -> str:
    """데이터베이스 스키마에서 title 타입 속성명을 찾는다 (한/영 사용자 DB 모두 대응)."""
    resp = _request_with_retry(
        "GET",
        f"{NOTION_API_BASE}/databases/{database_id}",
        label="Notion DB 스키마 조회",
        headers=headers,
        timeout=20,
    )
    _raise_with_body(resp)
    for name, prop in resp.json()["properties"].items():
        if prop.get("type") == "title":
            return name
    raise RuntimeError("Notion 데이터베이스에 title 속성이 없습니다")


def _paragraph_block(text: str) -> dict:
    rich_text = [{"type": "text", "text": {"content": text}}] if text else []
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich_text}}


def _text_to_blocks(text: str) -> list[dict]:
    """전문을 줄 단위 문단 블록으로 변환 (Notion rich_text 2000자 제한 대응)."""
    blocks = []
    for line in text.split("\n"):
        remaining = line
        while len(remaining) > NOTION_RICH_TEXT_LIMIT:
            blocks.append(_paragraph_block(remaining[:NOTION_RICH_TEXT_LIMIT]))
            remaining = remaining[NOTION_RICH_TEXT_LIMIT:]
        blocks.append(_paragraph_block(remaining))
    return blocks


def send_notion(full_text: str, title: str) -> bool:
    """Notion 데이터베이스에 뉴스레터 페이지를 생성 (카카오톡과 동시 실행되는 아카이브)."""
    if not os.environ.get("NOTION_API_KEY") or not os.environ.get("NOTION_DATABASE_ID"):
        log.info("Notion 설정 없음 — 건너뜀")
        return False
    try:
        database_id = os.environ["NOTION_DATABASE_ID"]
        headers = _notion_headers()
        title_prop = _notion_title_property(database_id, headers)
        blocks = _text_to_blocks(full_text)

        create_resp = _request_with_retry(
            "POST",
            f"{NOTION_API_BASE}/pages",
            label="Notion 페이지 생성",
            headers=headers,
            json={
                "parent": {"database_id": database_id},
                "properties": {
                    title_prop: {"title": [{"type": "text", "text": {"content": title}}]}
                },
                "children": blocks[:NOTION_BLOCK_LIMIT],
            },
            timeout=30,
        )
        _raise_with_body(create_resp)
        page_id = create_resp.json()["id"]

        for i in range(NOTION_BLOCK_LIMIT, len(blocks), NOTION_BLOCK_LIMIT):
            batch = blocks[i : i + NOTION_BLOCK_LIMIT]
            append_resp = _request_with_retry(
                "PATCH",
                f"{NOTION_API_BASE}/blocks/{page_id}/children",
                label="Notion 블록 추가",
                headers=headers,
                json={"children": batch},
                timeout=30,
            )
            _raise_with_body(append_resp)

        log.info("Notion 동기화 완료 (%d개 블록)", len(blocks))
        return True
    except Exception as e:
        log.error("Notion 동기화 실패: %s", e)
        return False


# ---------------------------------------------------------------- 발송 오케스트레이션

def deliver(summary: str, full_text: str, link_url: str, title: str) -> bool:
    """카카오톡·Notion을 동시 시도하고, DELIVERY_MODE에 따라 텔레그램을 발송한다.

    DELIVERY_MODE:
      - all (기본): 카카오 + Notion + 텔레그램
      - fallback : 카카오 + Notion 시도 후 카카오 실패 시에만 텔레그램
      - telegram : 텔레그램 단독 발송 (부분 누락·실패 시 당일분 재발송용)
      - notion   : Notion 단독 동기화

    성공 여부는 실제 수신 채널인 카카오톡·텔레그램 기준으로 판단한다(단독 모드일 때는
    해당 채널의 성공 여부). Notion은 기본/폴백 모드에서 아카이브 동기화이므로 실패해도
    워크플로 전체를 실패시키지 않는다.
    """
    mode = os.environ.get("DELIVERY_MODE", "all").lower()
    if mode == "telegram":
        return send_telegram(full_text)
    if mode == "notion":
        return send_notion(full_text, title)

    kakao_ok = send_kakao(summary, link_url)
    send_notion(full_text, title)
    if mode == "fallback" and kakao_ok:
        return True
    telegram_ok = send_telegram(full_text)
    return kakao_ok or telegram_ok


# ---------------------------------------------------------------- GitHub Secret 갱신

def update_github_secret(name: str, value: str) -> bool:
    """GH_PAT로 저장소 Actions Secret을 갱신 (libsodium sealed box)."""
    pat = os.environ.get("GH_PAT")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not pat or not repo:
        return False
    try:
        from nacl import encoding, public

        headers = {
            "Authorization": f"Bearer {pat}",
            "Accept": "application/vnd.github+json",
        }
        key_resp = _request_with_retry(
            "GET",
            f"https://api.github.com/repos/{repo}/actions/secrets/public-key",
            label="GitHub Secret 공개키 조회",
            headers=headers,
            timeout=20,
        )
        _raise_with_body(key_resp)
        key_data = key_resp.json()

        pub_key = public.PublicKey(key_data["key"].encode(), encoding.Base64Encoder())
        sealed = public.SealedBox(pub_key).encrypt(value.encode())
        encrypted_value = base64.b64encode(sealed).decode()

        put_resp = _request_with_retry(
            "PUT",
            f"https://api.github.com/repos/{repo}/actions/secrets/{name}",
            label="GitHub Secret 저장",
            headers=headers,
            json={"encrypted_value": encrypted_value, "key_id": key_data["key_id"]},
            timeout=20,
        )
        _raise_with_body(put_resp)
        log.info("GitHub Secret %s 갱신 완료", name)
        return True
    except Exception as e:
        log.error("GitHub Secret 갱신 실패: %s", e)
        return False
