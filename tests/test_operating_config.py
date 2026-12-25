"""이 저장소 매일 발송의 운영 설정(config.operating.yaml) — 3단계 분류를 Claude Opus 5.6으로.

운영 조건은 실측한 조건(scripts/eval_models.py의 O56-high)과 같아야 하고, 불러 쓰는 실행(run.yml·action.yml)과
측정(model-eval.yml)은 운영 설정을 타면 안 된다.
"""
from pathlib import Path

import yaml

from scripts import eval_models as E
from src import settings as S

ROOT = Path(__file__).resolve().parent.parent
ENV = "NEWSLETTER_CONFIG_OVERRIDE"
FILE = "config.operating.yaml"


def _workflow(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / name).read_text(encoding="utf-8"))


def _operating() -> dict:
    return S.load_config(S.resolve_paths(ROOT, {ENV: FILE}))


def test_daily_workflow_points_at_the_operating_file():
    job = _workflow("newsletter.yml")["jobs"]["newsletter"]
    assert job["env"][ENV] == FILE and (ROOT / FILE).is_file()


def test_callers_and_measurement_do_not_use_the_operating_file():
    for path in (".github/actions/newsletter/action.yml", ".github/workflows/run.yml",
                 ".github/workflows/model-eval.yml"):
        body = "\n".join(line for line in (ROOT / path).read_text(encoding="utf-8").splitlines()
                         if not line.lstrip().startswith("#"))
        assert ENV not in body, path


def test_every_operating_key_is_a_known_key():
    default = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    keys = set(yaml.safe_load((ROOT / FILE).read_text(encoding="utf-8")))
    assert keys <= set(default) | S.OPTIONAL_KEYS


def test_operating_condition_is_the_measured_one():
    cfg, measured = _operating(), E.CLAUDE_STAGE3["O56-high"]
    for key in ("classify_provider", "model", "classify_thinking", "classify_effort", "classify_max_tokens"):
        assert cfg[key] == measured[key], key
    assert measured["model"] == "claude-opus-5-6"


def test_operating_config_falls_back_to_the_measured_gemini_setup():
    cfg = _operating()
    assert cfg["classify_fallback"] is True and cfg["claude_classify_attempts"] == 2
    assert (cfg["gemini_classify_model"], cfg["gemini_classify_thinking_level"], cfg["gemini_classify_attempts"]) == (
        "gemini-4-neon", "MEDIUM", 3)


def test_default_config_stays_on_gemini_without_fallback():
    cfg = S.load_config(S.resolve_paths(ROOT, {}))
    assert cfg["classify_provider"] == "gemini" and cfg["classify_fallback"] is False
    assert "claude_classify_attempts" not in cfg


def test_selftest_runs_when_the_operating_setup_changes():
    paths = _workflow("selftest.yml")[True]["pull_request"]["paths"]  # YAML이 'on'을 True로 읽는다
    assert FILE in paths and ".github/workflows/newsletter.yml" in paths
