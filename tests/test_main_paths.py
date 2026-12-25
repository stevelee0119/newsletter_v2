"""main.py의 위치 해석 — 지정 안 하면 지금과 같고, 지정하면 데이터 폴더를 쓴다."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_paths(extra: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "NEWSLETTER_DATA_DIR"} | extra
    done = subprocess.run([sys.executable, "-m", "src.main", "paths"], cwd=ROOT, env=env,
                          capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_default_paths_are_the_program_folder():
    assert run_paths({}) == {
        "data_dir": str(ROOT), "default_config": str(ROOT / "config.yaml"), "override_config": None,
        "override_keys": [], "archive_dir": str(ROOT / "newsletters"), "out_dir": str(ROOT / "out"),
    }


def test_data_dir_env_moves_paths_and_creates_nothing(tmp_path):
    data = tmp_path.resolve()
    (data / "config.yaml").write_text("lookback_hours: 12\n", encoding="utf-8")
    got = run_paths({"NEWSLETTER_DATA_DIR": str(data)})
    assert got["archive_dir"] == str(data / "newsletters") and got["out_dir"] == str(data / "out")
    assert got["override_config"] == str(data / "config.yaml") and got["override_keys"] == ["lookback_hours"]
    assert sorted(p.name for p in data.iterdir()) == ["config.yaml"]
