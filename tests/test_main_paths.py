"""main.py의 위치 해석 — 지정 안 하면 지금과 같고, 지정하면 데이터 폴더를 쓴다."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# 시험 환경에 남아 있으면 결과를 바꾸는 변수 — 하위 프로세스에 넘기지 않는다
DROP = {"NEWSLETTER_DATA_DIR", "NEWSLETTER_CONFIG_OVERRIDE", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "RESEND_ARCHIVE", "FORCE_GENERATE"}


def run_main(cmd: str, extra: dict) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in DROP} | extra
    return subprocess.run([sys.executable, "-m", "src.main", cmd], cwd=ROOT, env=env, capture_output=True, text=True)


def run_paths(extra: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in DROP} | extra
    done = subprocess.run([sys.executable, "-m", "src.main", "paths"], cwd=ROOT, env=env,
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_default_paths_are_the_program_folder():
    assert run_paths({}) == {
        "data_dir": str(ROOT), "default_config": str(ROOT / "config.yaml"), "override_config": None,
        "override_keys": [], "archive_dir": str(ROOT / "newsletters"), "out_dir": str(ROOT / "out"),
        "operating_config": None, "operating_keys": [],
    }


def test_operating_config_env_is_reported_and_moves_nothing(tmp_path):
    ops = tmp_path.resolve() / "ops.yaml"
    ops.write_text("lookback_hours: 12\nclassify_effort: high\n", encoding="utf-8")
    got = run_paths({"NEWSLETTER_CONFIG_OVERRIDE": str(ops)})
    assert got["operating_config"] == str(ops) and got["operating_keys"] == ["classify_effort", "lookback_hours"]
    assert got["data_dir"] == str(ROOT) and got["archive_dir"] == str(ROOT / "newsletters")
    assert got["override_config"] is None and got["override_keys"] == []


def test_data_dir_env_moves_paths_and_creates_nothing(tmp_path):
    data = tmp_path.resolve()
    (data / "config.yaml").write_text("lookback_hours: 12\n", encoding="utf-8")
    got = run_paths({"NEWSLETTER_DATA_DIR": str(data)})
    assert got["archive_dir"] == str(data / "newsletters") and got["out_dir"] == str(data / "out")
    assert got["override_config"] == str(data / "config.yaml") and got["override_keys"] == ["lookback_hours"]
    assert sorted(p.name for p in data.iterdir()) == ["config.yaml"]


def test_send_reads_the_newsletter_from_the_data_folder(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "newsletter.txt").write_text("본문", encoding="utf-8")
    done = run_main("send", {"NEWSLETTER_DATA_DIR": str(tmp_path)})
    assert done.returncode == 0, done.stderr
    assert "텔레그램 설정 없음" in done.stderr  # 파일을 찾았고, 키가 없어 발송만 건너뜀


def test_send_with_nothing_to_send_skips_and_creates_nothing(tmp_path):
    done = run_main("send", {"NEWSLETTER_DATA_DIR": str(tmp_path)})
    assert done.returncode == 0, done.stderr
    assert "발송할 산출물이 없습니다" in done.stderr
    assert list(tmp_path.iterdir()) == []


def test_resend_reads_todays_archive_from_the_data_folder(tmp_path):
    now = datetime.now(timezone(timedelta(hours=9)))
    (tmp_path / "newsletters").mkdir()
    for day in (now, now + timedelta(days=1)):  # 자정 직전에 시험이 돌아도 당일분이 있게 한다
        (tmp_path / "newsletters" / f"{day:%Y-%m-%d}.md").write_text("본문", encoding="utf-8")
    done = run_main("send", {"NEWSLETTER_DATA_DIR": str(tmp_path), "RESEND_ARCHIVE": "true"})
    assert done.returncode == 0, done.stderr
    assert "재발송합니다" in done.stderr and "텔레그램 설정 없음" in done.stderr


def test_missing_archive_folder_means_no_history(tmp_path, monkeypatch):
    """처음 돌리는 저장소에는 newsletters/가 없다 — 이력이 없는 것으로 보고 넘어간다."""
    from src import main as M
    from src.collect import filter_previously_sent

    missing = tmp_path / "newsletters"
    monkeypatch.setattr(M, "ARCHIVE_DIR", missing)
    assert M._recent_titles("2026-12-25.md", 2) == []
    articles = [{"title": "가", "link": "https://x.kr/1", "source": "연합뉴스"}]
    assert filter_previously_sent(articles, missing, "2026-12-25.md", 7) == articles
    assert not missing.exists()


# ---------------- 발송 경로(텔레그램 단일 채널) ----------------

def _send_in_process(tmp_path, monkeypatch, status: int):
    """out/newsletter.txt를 두고 main.send()를 돌려, 텔레그램으로 나간 요청을 모아 돌려준다."""
    from types import SimpleNamespace

    from src import deliver as D
    from src import main as M

    (tmp_path / "newsletter.txt").write_text("🗞️ ['26. 12. 25.(금) 국방·법무 주요 뉴스 브리핑] 🗞️\n\n• 기사 <제목>(매체)\nhttps://example.invalid/1\n",
                                             encoding="utf-8")
    sent = []

    def fake_request(method, url, **kwargs):
        sent.append((method, url, kwargs["json"]))
        return SimpleNamespace(status_code=status, text="오류 본문", headers={}, raise_for_status=_raiser(status))

    monkeypatch.setattr(M, "OUT_DIR", tmp_path)
    monkeypatch.setattr(D.requests, "request", fake_request)
    monkeypatch.setattr(D.time, "sleep", lambda s: None)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "TOKEN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.delenv("RESEND_ARCHIVE", raising=False)
    return M, sent


def _raiser(status: int):
    import requests

    def raise_for_status():
        if status >= 400:
            raise requests.HTTPError(f"{status} Client Error")
    return raise_for_status


def test_send_posts_the_generated_text_to_telegram(tmp_path, monkeypatch):
    M, sent = _send_in_process(tmp_path, monkeypatch, 200)
    M.send()
    (method, url, body), = sent
    assert method == "POST" and url == "https://api.telegram.org/botTOKEN/sendMessage"
    assert body["chat_id"] == "42" and body["parse_mode"] == "HTML"
    assert body["text"].startswith("<b>🗞️ [") and "• 기사 &lt;제목&gt;(매체)" in body["text"]  # 제목 줄만 진하게, 본문은 이스케이프


def test_send_fails_the_run_when_telegram_rejects_the_message(tmp_path, monkeypatch):
    import pytest

    M, sent = _send_in_process(tmp_path, monkeypatch, 400)
    with pytest.raises(RuntimeError, match="텔레그램 발송이 실패했습니다"):
        M.send()
    assert len(sent) == 1  # 400은 재시도하지 않는다


def test_frontpage_command_is_gone(monkeypatch, capsys):
    """조간 1면 톱 기능을 삭제하면서 시험용 명령 `python -m src.main frontpage`도 없앴다 — 모르는 명령으로 끝난다."""
    import pytest
    import requests

    from src import main as M

    class _NotFound:
        status_code = 404
        text = ""

    monkeypatch.setattr(requests, "get", lambda url, *a, **k: _NotFound())  # 삭제 전 코드가 실제 요청을 내지 않게
    monkeypatch.setattr(M, "_load_config", lambda: {"frontpage": {"timeout_seconds": 1, "papers": []}})
    monkeypatch.setattr(sys, "argv", ["main", "frontpage"])
    with pytest.raises(SystemExit) as stopped:
        M.main()
    assert stopped.value.code == 2 and "unknown command: frontpage" in capsys.readouterr().err


def test_default_config_has_no_frontpage_key():
    import yaml

    default = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8"))
    assert "frontpage" not in default
