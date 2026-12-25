"""분류 모델이 대체되면 실행 페이지에 경고로 드러낸다 — 조용히 다른 모델로 계속 도는 일을 막는다."""
from src import main as M
from src.classify import SECTION_KEYS


def test_no_annotation_without_a_fallback():
    assert M.fallback_annotation({"provider": "anthropic", "model": "claude-opus-5-6", "attempts": 1}) is None
    assert M.fallback_annotation({}) is None


def test_annotation_names_both_models_and_the_reason():
    line = M.fallback_annotation({"provider": "gemini", "model": "gemini-4-neon",
                                  "fallback_from": "claude-opus-5-6", "fallback_reason": "크레딧 소진"})
    assert line.startswith("::warning title=분류 모델 대체::")
    assert "claude-opus-5-6" in line and "gemini-4-neon" in line and "크레딧 소진" in line


def test_annotation_stays_on_one_line_whatever_the_reason_contains():
    line = M.fallback_annotation({"model": "gemini-4-neon", "fallback_from": "claude-opus-5-6",
                                  "fallback_reason": "a\r\nb 100%"})
    assert "\n" not in line and "\r" not in line
    assert "a%0D%0Ab 100%25" in line  # Actions 명령의 메시지 이스케이프(%, CR, LF)


def _generate_with(monkeypatch, tmp_path, capsys, stats_update: dict, actions: str | None):
    """generate()를 가짜 단계들로 돌려 분류 뒤 출력만 본다."""
    monkeypatch.setattr(M, "ARCHIVE_DIR", tmp_path / "newsletters")
    monkeypatch.setattr(M, "OUT_DIR", tmp_path / "out")
    article = {"title": "기사", "link": "https://example.invalid/1", "source": "매체", "keyword": "군사법원",
               "category": "defense"}
    monkeypatch.setattr(M, "_load_config", lambda: {"classify_provider": "anthropic", "frontpage": {"enabled": False}})
    monkeypatch.setattr(M, "collect_all", lambda config: [dict(article)])
    monkeypatch.setattr(M, "expand_dynamic", lambda articles, config, *a, **k: [])
    monkeypatch.setattr(M, "fetch_expert_posts", lambda config, *a, **k: [])
    monkeypatch.setattr(M, "resolve_links", lambda articles, **k: None)
    monkeypatch.setattr(M, "gemini_content_dedupe", lambda candidates, config: candidates)
    monkeypatch.setattr(M, "final_duplicate_check", lambda sections, config: sections)
    monkeypatch.setattr(M, "find_uncovered", lambda *a, **k: [])
    monkeypatch.setattr(M, "fetch_schedules", lambda *a, **k: [])
    monkeypatch.setattr(M, "fetch_frontpages", lambda *a, **k: None)

    def fake_classify(candidates, config, stats=None, recent_titles=None):
        assert stats is not None, "generate()가 stats를 넘겨야 쓴 모델을 알 수 있다"
        stats.update(stats_update)
        return {key: [] for key in SECTION_KEYS}

    monkeypatch.setattr(M, "classify", fake_classify)
    if actions is None:
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    else:
        monkeypatch.setenv("GITHUB_ACTIONS", actions)
    assert M.generate(force=True) is True
    return capsys.readouterr().out


FELL_BACK = {"provider": "gemini", "model": "gemini-4-neon", "fallback_from": "claude-opus-5-6",
             "fallback_reason": "크레딧 소진", "input_tokens": 10, "output_tokens": 5}


def test_generate_prints_the_annotation_on_actions_when_classification_fell_back(monkeypatch, tmp_path, capsys):
    out = _generate_with(monkeypatch, tmp_path, capsys, FELL_BACK, "true")
    assert out.count("::warning title=분류 모델 대체::") == 1


def test_generate_prints_no_annotation_outside_actions_or_without_a_fallback(monkeypatch, tmp_path, capsys):
    assert "::warning" not in _generate_with(monkeypatch, tmp_path, capsys, FELL_BACK, None)
    ok = {"provider": "anthropic", "model": "claude-opus-5-6", "attempts": 1, "input_tokens": 10, "output_tokens": 5}
    assert "::warning" not in _generate_with(monkeypatch, tmp_path, capsys, ok, "true")
