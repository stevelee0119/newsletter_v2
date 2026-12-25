"""v1 동안 깨지 않기로 한 범위(CHANGELOG.md)를 PR에서 지키는 시험.

run.yml의 secrets·inputs 이름과 기본값은 다른 저장소의 실행 파일이 그대로 쓰고 있다. 실수로 바꾸면 여기서 드러난다.
"""
import re
from pathlib import Path

import yaml

from src import settings as S

ROOT = Path(__file__).resolve().parent.parent


def _workflow_call() -> dict:
    doc = yaml.safe_load((ROOT / ".github/workflows/run.yml").read_text(encoding="utf-8"))
    return doc[True]["workflow_call"]  # PyYAML은 YAML 1.1 규칙으로 'on'을 True로 읽는다


def test_run_yml_secret_names_and_which_are_required():
    assert {name: spec["required"] for name, spec in _workflow_call()["secrets"].items()} == {
        "GEMINI_API_KEY": True,
        "TELEGRAM_BOT_TOKEN": False,
        "TELEGRAM_CHAT_ID": False,
        "NAVER_CLIENT_ID": False,
        "NAVER_CLIENT_SECRET": False,
        "ANTHROPIC_API_KEY": False,
    }


def test_run_yml_input_names_types_and_defaults():
    assert {name: (spec["type"], spec["default"]) for name, spec in _workflow_call()["inputs"].items()} == {
        "force": ("boolean", True),
        "resend": ("boolean", False),
    }


def test_every_top_level_config_key_the_code_reads_is_known():
    """코드가 읽는 최상위 설정 키는 기본 config.yaml이나 OPTIONAL_KEYS에 있어야 한다.

    빠지면 받는 사람이 그 키를 덮어썼을 때 '모르는 설정 키' 경고가 잘못 나온다.
    """
    default = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    pattern = re.compile(r"""(?<![\w.])config(?:\.get\(|\[)\s*["']([a-z_]+)["']""")
    read = {key for p in (ROOT / "src").glob("*.py") for key in pattern.findall(p.read_text(encoding="utf-8"))}
    assert read, "설정 키를 하나도 찾지 못했다 — 패턴을 확인할 것"
    assert read <= set(default) | S.OPTIONAL_KEYS, sorted(read - set(default) - S.OPTIONAL_KEYS)
