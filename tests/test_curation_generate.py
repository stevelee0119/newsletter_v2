"""생성 흐름(generate)의 끝단을 가짜 단계로 돌려 발송본을 본다 — 기사 엄선의 총량 상한, 발송본의 섹션 구성."""
import json
import logging

import pytest

from src import main as M
from src.classify import SECTION_KEYS
from src.expert_feeds import EXPERT_KEYWORD

SIZES = {"special_counsel": 10, "defense_general": 6, "law_investigation": 4}
CURATED = {"curation": {"enabled": True, "total_limit": 12}}


def _article(title, **extra):
    return {"title": title, "link": f"https://example.invalid/{title}", "source": "매체", "keyword": "군사법원",
            "category": "defense", **extra}


def _run(monkeypatch, tmp_path, config, posts=0, audit_adds=0):
    """generate()를 가짜 단계로 돌려 (발송본 글, trace, 수집 호출 기록)을 돌려준다."""
    monkeypatch.setattr(M, "ARCHIVE_DIR", tmp_path / "newsletters")
    monkeypatch.setattr(M, "OUT_DIR", tmp_path / "out")
    articles = [_article(f"{key}-{i}") for key, n in SIZES.items() for i in range(n)]
    blog = [_article(f"blog-{i}", source=f"블로그{i}", keyword=EXPERT_KEYWORD, marker="📝") for i in range(posts)]
    extra = [_article(f"audit-{i}") for i in range(audit_adds)]
    collected = []

    def collect(cfg):
        collected.append(1)
        return [dict(a) for a in articles]

    monkeypatch.setattr(M, "_load_config", lambda: {"classify_provider": "anthropic", **config})
    monkeypatch.setattr(M, "collect_all", collect)
    monkeypatch.setattr(M, "expand_dynamic", lambda articles, config, *a, **k: [])
    monkeypatch.setattr(M, "dedupe", lambda arts, config, over_limit, merged: list(arts))
    monkeypatch.setattr(M, "fetch_expert_posts", lambda config, *a, **k: list(blog))
    monkeypatch.setattr(M, "resolve_links", lambda articles, **k: None)
    monkeypatch.setattr(M, "filter_previously_sent", lambda arts, *a, **k: arts)
    monkeypatch.setattr(M, "filter_resolved_freshness", lambda arts, *a, **k: arts)
    monkeypatch.setattr(M, "gemini_content_dedupe", lambda candidates, config: candidates)
    monkeypatch.setattr(M, "final_duplicate_check", lambda sections, config: sections)
    monkeypatch.setattr(M, "audit_pool", lambda arts, config: [])
    monkeypatch.setattr(M, "find_uncovered", lambda *a, **k: [("defense_general", a) for a in extra])
    monkeypatch.setattr(M, "fetch_schedules", lambda *a, **k: [])

    def fake_classify(candidates, config, stats=None, recent_titles=None):
        sections = {key: [] for key in SECTION_KEYS}
        for a in candidates:
            if a.get("marker"):
                sections["defense_intl_law"].append(a)
            else:
                sections[a["title"].rsplit("-", 1)[0]].append(a)
        return sections

    monkeypatch.setattr(M, "classify", fake_classify)
    M.generate(force=True)
    text = next((tmp_path / "newsletters").glob("*.md")).read_text(encoding="utf-8")
    trace = json.loads((tmp_path / "out" / "trace.json").read_text(encoding="utf-8"))
    return text, trace, collected


def _links(text):
    return [line for line in text.splitlines() if line.startswith("https://example.invalid/")]


def test_bad_total_limit_stops_before_collection(monkeypatch, tmp_path):
    collected = []
    monkeypatch.setattr(M, "ARCHIVE_DIR", tmp_path / "newsletters")
    monkeypatch.setattr(M, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(M, "_load_config", lambda: {"classify_provider": "anthropic",
                                                    "curation": {"enabled": True, "total_limit": "많이"}})
    monkeypatch.setattr(M, "collect_all", lambda cfg: collected.append(1) or [])
    with pytest.raises(RuntimeError, match="curation.total_limit"):
        M.generate(force=True)
    assert collected == [], "설정 오류를 확인하기 전에 수집을 시작했다"


def test_total_stays_within_the_limit_including_expert_posts(monkeypatch, tmp_path):
    text, _, _ = _run(monkeypatch, tmp_path, CURATED, posts=2)
    links = _links(text)
    assert len(links) == 12
    assert sum("blog-" in link for link in links) == 2  # 전문 블로그 글은 블로그마다 1건 그대로
    assert "special_counsel-0" in text and "special_counsel-9" not in text  # 각 섹션의 뒤 순위부터 빠진다


def test_articles_added_by_the_coverage_audit_survive_the_trim(monkeypatch, tmp_path):
    text, _, _ = _run(monkeypatch, tmp_path, CURATED, audit_adds=2)
    links = _links(text)
    assert len(links) == 12
    assert "audit-0" in text and "audit-1" in text  # 꼭 알아야 할 주제로 보탠 기사는 꼴찌 취급하지 않는다


def test_trimmed_articles_are_logged_and_traced(monkeypatch, tmp_path, caplog):
    with caplog.at_level(logging.INFO):
        _, trace, _ = _run(monkeypatch, tmp_path, CURATED)
    assert "총량 상한 12건 초과 — 8건 제외 (20 -> 12)" in caplog.text
    stages = [row["stage"] for row in trace]
    assert stages.count("총량 상한 제외") == 8 and stages.count("수록") == 12


@pytest.mark.parametrize("config", [{}, {"curation": {"enabled": False, "total_limit": 12}},
                                    {"curation": {"enabled": True, "total_limit": 0}}])
def test_no_trim_and_no_extra_trace_stage_without_a_total_limit(monkeypatch, tmp_path, config):
    text, trace, _ = _run(monkeypatch, tmp_path, config, posts=2)
    assert len(_links(text)) == 22
    assert "총량 상한 제외" not in {row["stage"] for row in trace}


def test_newsletter_has_no_front_page_section_even_with_a_leftover_setting(monkeypatch, tmp_path):
    """'오늘의 조간 1면 톱' 기능은 삭제됐다(2026-12-25 사용자 지시). 불러 쓰는 쪽 덮어쓰기 파일에 frontpage가
    남아 있어도 신문 지면을 읽지 않고 섹션도 싣지 않는다 — 발송본은 '오늘의 주요 일정 종합'에서 끝난다."""
    import requests

    asked = []

    class _NotFound:
        status_code = 404
        text = ""

    monkeypatch.setattr(requests, "get", lambda url, *a, **k: asked.append(url) or _NotFound())
    leftover = {"frontpage": {"enabled": True, "timeout_seconds": 1, "papers": [{"name": "조선일보", "oid": "023"}]}}
    text, _, _ = _run(monkeypatch, tmp_path, leftover)
    assert asked == [], "삭제한 기능이 신문 지면을 요청했다"
    assert "조간 1면 톱" not in text
    headings = [line for line in text.splitlines() if "\u20e3" in line[:4]]
    assert headings and headings[-1].endswith("오늘의 주요 일정 종합")
