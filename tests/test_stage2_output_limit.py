"""2단계 필터의 출력 한도 — 사고와 답변을 합쳐 65,536토큰을 넘어도 결과를 잃지 않는다.

2026-12-23호(run 51174847855, 후보 672건)에서 빈 응답이 와 2단계가 통째로 건너뛰어졌다. Gemini 4 계열은 max_output_tokens를
65,536보다 크게 줘야 끊긴 응답을 이어서 만든다(https://aistudio.google.com/docs/long-decode?generate-content=true).
실제 google-genai 라이브러리가 그 규칙대로 답하는 가짜 서버와 통신하게 해 확인한다.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from src import dedupe as D

ARTS = [{"title": t, "source": s, "description": "본문", "link": f"https://x.kr/{i}", "published": "2026-12-30T05:00:00+09:00"}
        for i, (t, s) in enumerate([("특검 162명 충원", "연합뉴스"), ("특검 절반 채웠다", "뉴스1"), ("대법원 인사", "뉴시스")])]
ANSWER = {"duplicate_groups": [[0, 1]], "latest_stage_ids": [], "stale_ids": []}


@pytest.fixture
def gemini(monkeypatch):
    """사고가 65,536토큰을 넘는 상황의 서버. 받은 요청 본문을 목록으로 돌려준다."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            token = body.get("continuationToken") or body.get("generationConfig", {}).get("continuationToken")
            allowed = body.get("generationConfig", {}).get("maxOutputTokens", 65536) > 65536
            if token:
                cand = {"finishReason": "STOP", "content": {"role": "model", "parts": [{"text": json.dumps(ANSWER)}]}}
            elif allowed:
                cand = {"finishReason": "CONTINUATION", "continuationToken": "dG9r", "content": {"role": "model", "parts": []}}
            else:
                cand = {"finishReason": "MAX_TOKENS", "content": {"role": "model", "parts": []}}
            out = json.dumps({"candidates": [cand], "usageMetadata": {"promptTokenCount": 10, "thoughtsTokenCount": 5}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield seen
    server.shutdown()


def test_long_thinking_does_not_lose_the_stage2_result(gemini):
    kept = D.gemini_content_dedupe(list(ARTS), {"gemini_model": "gemini-4-hydrogen", "media_rank": ["연합뉴스", "뉴스1", "뉴시스"]})
    assert [a["title"] for a in kept] == ["특검 162명 충원", "대법원 인사"]
    assert len(gemini) == 2  # 끊긴 응답을 한 번 이어 받았다


def test_older_models_are_not_sent_a_limit_they_do_not_support(gemini):
    D.gemini_content_dedupe(list(ARTS), {"gemini_model": "gemini-3.8-flash"})
    assert "maxOutputTokens" not in gemini[0].get("generationConfig", {})
