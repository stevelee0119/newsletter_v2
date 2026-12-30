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


def _default() -> dict:
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


def test_operating_curation_values():
    """기사 엄선(2026-12-25 사용자 결정): 총량 60건, 주제 누락 점검은 5건까지. coverage_audit은 최상위 키가 통째로
    덮어쓰이므로 나머지 값(enabled·max_pool)이 기본 설정과 같아야 한다 — 빠지면 점검이 조용히 꺼진다."""
    op = _operating()
    assert op["curation"] == {"enabled": True, "total_limit": 60}
    assert op["coverage_audit"] == {**_default()["coverage_audit"], "max_additions": 5}


def test_default_config_leaves_curation_off():
    assert _default()["curation"] == {"enabled": False, "total_limit": 60}
    assert _default()["coverage_audit"]["max_additions"] == 20 and _default()["section_limits"] == {}


def test_operating_setup_rests_on_weekends():
    """이 저장소의 매일 발송은 토·일(KST)을 쉰다(2026-12-26 사용자 지시) — 요일 번호는 0=월 … 6=일."""
    from src.rest_days import rest_weekdays

    assert rest_weekdays(_operating()) == frozenset({5, 6})


def test_operating_setup_rests_on_new_year():
    """이 저장소의 매일 발송은 2027년 신정에도 쉰다(2026-12-27 사용자 지시)."""
    from datetime import date

    from src.rest_days import rest_dates

    assert rest_dates(_operating()) == frozenset({date(2027, 1, 1)})


def test_default_config_publishes_every_day():
    """불러 쓰는 실행은 기본 설정으로 돈다 — 쉬는 요일이 없어 이전처럼 매일 낸다."""
    from src.rest_days import rest_dates, rest_weekdays

    assert _default()["rest_weekdays"] == []
    assert rest_weekdays(_default()) == frozenset()
    assert _default()["rest_dates"] == []
    assert rest_dates(_default()) == frozenset()


def _generate_step(job: dict) -> dict:
    return next(step for step in job["steps"] if step.get("name") == "Generate newsletter")


def test_daily_workflow_can_publish_on_a_rest_day_only_by_hand():
    """쉬는 요일에도 내야 할 때(임시 발행·점검)를 위한 수동 스위치 — 기본은 꺼짐이고, 예약 실행에서는 켜지지 않는다."""
    workflow = _workflow("newsletter.yml")
    inputs = (workflow.get("on") or workflow[True])["workflow_dispatch"]["inputs"]
    assert inputs["run_on_rest_day"]["type"] == "boolean" and inputs["run_on_rest_day"]["default"] is False
    expr = _generate_step(workflow["jobs"]["newsletter"])["env"]["RUN_ON_REST_DAY"]
    assert "github.event_name == 'workflow_dispatch'" in expr and "inputs.run_on_rest_day" in expr


def test_forcing_a_run_does_not_publish_on_a_rest_day():
    """매일 들어오는 실행은 force 기본값(true)을 달고 온다 — 쉬는 날 스위치가 force에 묶이면 주말마다 발행된다."""
    env = _generate_step(_workflow("newsletter.yml")["jobs"]["newsletter"])["env"]
    assert "inputs.force" not in env["RUN_ON_REST_DAY"]
    assert "run_on_rest_day" not in env["FORCE_GENERATE"]


def test_callers_get_no_rest_day_switch():
    """run.yml의 공개 입력은 v1 약속이다 — 늘리지 않는다. 불러 쓰는 쪽은 설정(rest_weekdays)으로만 정한다."""
    run = _workflow("run.yml")
    call = (run.get("on") or run[True])["workflow_call"]
    assert set(call["inputs"]) == {"force", "resend"}
    for path in (".github/actions/newsletter/action.yml", ".github/workflows/run.yml"):
        text = "\n".join(line for line in (ROOT / path).read_text(encoding="utf-8").splitlines()
                         if not line.lstrip().startswith("#"))
        assert "RUN_ON_REST_DAY" not in text
