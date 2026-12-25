"""데이터 폴더와 설정 읽기.

프로그램은 기본적으로 자기 폴더의 config.yaml·newsletters/·out/을 쓴다. 환경변수
NEWSLETTER_DATA_DIR을 지정하면 발송본과 산출물을 그 폴더에 두고, 그 폴더의 config.yaml(선택)에
적힌 최상위 키만 프로그램 기본 설정 위에 덮어쓴다. 다른 저장소가 이 프로그램을 버전을 지정해
불러 쓸 때 자기 설정과 발송본을 자기 저장소에 두기 위한 장치다(PRD §4).

지정하지 않으면 동작이 이전과 같아야 한다 — 운영 워크플로(newsletter.yml)는 이 변수를 쓰지 않는다.

환경변수 NEWSLETTER_CONFIG_OVERRIDE는 덮어쓰기 파일 하나를 더 지정한다(상대 경로는 프로그램 폴더 기준).
이 저장소의 매일 발송(newsletter.yml)만 기본 설정과 다른 값을 쓰기 위한 것이다 — 불러 쓰는 실행(run.yml)은
이 변수를 쓰지 않으므로 기본 설정이 그대로 적용된다. 적용 순서는 기본 설정 ← 이 파일 ← 데이터 폴더의
config.yaml이고, 각각 최상위 키 단위로 통째로 덮어쓴다.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

log = logging.getLogger("settings")

DATA_DIR_ENV = "NEWSLETTER_DATA_DIR"
CONFIG_OVERRIDE_ENV = "NEWSLETTER_CONFIG_OVERRIDE"

# 기본 config.yaml에는 없지만 코드가 읽는 최상위 선택 키 — 덮어쓰기 파일에 있어도 오타로 보지 않는다
OPTIONAL_KEYS = frozenset({
    "claude_classify_attempts",
    "claude_classify_retry_delay",
    "classify_effort",
    "classify_max_tokens",
    "classify_thinking",
    "gemini_classify_retry_delay",
    "gemini_content_filter",
})


@dataclass(frozen=True)
class Paths:
    root: Path  # 프로그램 폴더
    data_dir: Path  # 지정하지 않으면 root
    default_config: Path  # 프로그램 기본 설정
    override_config: Path | None  # 데이터 폴더의 config.yaml(있을 때만)
    archive_dir: Path
    out_dir: Path
    operating_config: Path | None = None  # NEWSLETTER_CONFIG_OVERRIDE가 가리키는 덮어쓰기 파일(지정했을 때만)


def resolve_paths(root: Path, env: Mapping[str, str] | None = None) -> Paths:
    """프로그램 폴더와 환경변수로 설정·발송본·산출물 위치를 정한다.

    GitHub Actions는 없는 값을 빈 문자열로 넘기므로 빈 값은 지정하지 않은 것으로 본다.
    없는 폴더는 만들지 않고 오류로 끝낸다 — 오타로 엉뚱한 곳에 발송본이 쌓이는 것을 막는다.
    """
    env = os.environ if env is None else env
    root = Path(root).resolve()
    raw = (env.get(DATA_DIR_ENV) or "").strip()
    data_dir = root
    if raw:
        data_dir = Path(raw).expanduser().resolve()
        if not data_dir.is_dir():
            raise RuntimeError(f"{DATA_DIR_ENV}가 가리키는 폴더가 없습니다: {data_dir}")
    override = data_dir / "config.yaml"
    raw_operating = (env.get(CONFIG_OVERRIDE_ENV) or "").strip()
    operating = None
    if raw_operating:
        operating = Path(raw_operating).expanduser()
        operating = (operating if operating.is_absolute() else root / operating).resolve()
        if not operating.is_file():
            raise RuntimeError(f"{CONFIG_OVERRIDE_ENV}가 가리키는 파일이 없습니다: {operating}")
    return Paths(
        root=root,
        data_dir=data_dir,
        default_config=root / "config.yaml",
        override_config=override if data_dir != root and override.is_file() else None,
        archive_dir=data_dir / "newsletters",
        out_dir=data_dir / "out",
        operating_config=operating,
    )


def _read_yaml(path: Path):
    try:
        with open(path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise RuntimeError(f"{path}: YAML 형식 오류 — {e}") from e


def _override(path: Path | None, default: dict) -> dict:
    """덮어쓰기 파일 하나에서 실제로 적용할 최상위 키만 돌려준다(파일이 없으면 빈 dict)."""
    if path is None:
        return {}
    data = _read_yaml(path)
    if data is None:  # 빈 파일·주석뿐인 파일
        return {}
    if not isinstance(data, dict):
        raise RuntimeError(f"{path}: 최상위가 '키: 값' 형식이어야 합니다")
    known = set(default) | OPTIONAL_KEYS
    result = {}
    for key, value in data.items():
        if value is None:
            log.warning("%s: '%s'에 값이 없어 기본 설정을 유지합니다", path, key)
            continue
        if key not in known:
            log.warning("%s: '%s'는 프로그램이 모르는 설정 키입니다(오타 확인) — 그대로 적용합니다", path, key)
        result[key] = value
    return result


def read_override(paths: Paths) -> dict:
    """데이터 폴더의 config.yaml에서 실제로 적용할 최상위 키만 돌려준다(없으면 빈 dict)."""
    return _override(paths.override_config, _read_yaml(paths.default_config) or {})


def read_operating(paths: Paths) -> dict:
    """NEWSLETTER_CONFIG_OVERRIDE가 가리키는 파일에서 실제로 적용할 최상위 키만 돌려준다(없으면 빈 dict)."""
    return _override(paths.operating_config, _read_yaml(paths.default_config) or {})


def load_config(paths: Paths) -> dict:
    """프로그램 기본 설정에 덮어쓰기를 최상위 키 단위로 통째로 적용한다(깊은 병합 없음).

    순서: 기본 설정 ← 운영 설정 파일(NEWSLETTER_CONFIG_OVERRIDE) ← 데이터 폴더의 config.yaml.
    """
    default = _read_yaml(paths.default_config) or {}
    return {**default, **_override(paths.operating_config, default), **_override(paths.override_config, default)}
