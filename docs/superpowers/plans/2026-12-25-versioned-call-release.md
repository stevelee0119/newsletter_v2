# 버전 호출 방식 릴리스 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 다른 사람이 자기 GitHub 저장소에서 이 프로그램을 `@v1`로 불러 돌릴 수 있게 하고, 운영자가 수동 실행 한 번으로 버전을 릴리스할 수 있게 한다.

**Architecture:** 프로그램이 설정·발송본·산출물 위치를 환경변수 `NEWSLETTER_DATA_DIR`로 바깥에서 받게 한다(지정하지 않으면 지금과 동일). 재사용 워크플로 `run.yml`이 부르는 쪽 저장소를 `data/`, 프로그램을 `program/`에 내려받고, 저장소 안 복합 액션이 실제 단계를 수행한다. 릴리스는 수동 실행 워크플로 `release.yml`이 태그·GitHub Release·이동 태그 `v1`을 만든다.

**Tech Stack:** Python 3.12, PyYAML, pytest, GitHub Actions(재사용 워크플로·복합 액션), `gh` CLI.

**Spec:** `docs/superpowers/specs/2026-12-25-versioned-call-release-design.md`

## Global Constraints

- `.github/workflows/newsletter.yml`은 바꾸지 않는다. `NEWSLETTER_DATA_DIR`을 지정하지 않으면 동작이 지금과 같아야 한다.
- 환경변수 이름은 `NEWSLETTER_DATA_DIR`. 지정하면 설정은 `<DATA>/config.yaml`(선택), 발송본은 `<DATA>/newsletters/`, 산출물은 `<DATA>/out/`.
- 덮어쓰기는 최상위 키 단위로 통째로 바꾼다(깊은 병합 없음).
- 공개 호출 경로는 `.github/workflows/run.yml`. secrets 이름: `GEMINI_API_KEY`(필수), `TELEGRAM_BOT_TOKEN`·`TELEGRAM_CHAT_ID`·`NAVER_CLIENT_ID`·`NAVER_CLIENT_SECRET`·`ANTHROPIC_API_KEY`(선택). inputs: `force`(기본 `true`, 수동 실행일 때만 적용), `resend`(기본 `false`).
- `run.yml`의 공개 입력에 시험 전용 스위치를 넣지 않는다. 시험용 조절은 복합 액션(약속 범위 밖)에만 둔다.
- 부르는 쪽 저장소에는 `newsletters/`만 커밋한다. 푸시 대상은 실행 중인 브랜치(`$GITHUB_REF_NAME`).
- 선택 secret이 비어 있으면 그 단계만 건너뛴다(기존 관례).
- 키를 쓰는 실행은 PR·푸시로 돌지 않는다. PR에서 도는 점검은 키·커밋·발송이 없다.
- 태그는 `vX.Y.Z`, 이동 태그는 `v1`. 시험판(`-rc.N`)은 사전 릴리스이고 `v1`을 옮기지 않는다. 같은 태그가 있으면 실패한다.
- `release.yml`은 수동 실행만. 공개 릴리스(시험판 포함), PR 병합, 운영 워크플로 실행은 그 시점에 사용자 지시를 받고 한다.
- 워크플로의 파이썬은 3.12, 액션은 저장소가 이미 쓰는 `actions/checkout@v7`·`actions/setup-python@v7`·`actions/upload-artifact@v7`.
- 코드·워크플로를 바꾸면 `PRD.md`·`README.md`·`SETUP.md`를 같은 작업에서 고친다(`CLAUDE.md`).
- 커밋은 작업 브랜치 `claude/zen-bohr-g8asn6`에만 한다. 커밋 메시지는 한국어.

## Review Focus

설계가 함의하지만 놓치기 쉬운 입력. 각 줄의 시험은 괄호 안 작업에 있다.

1. `NEWSLETTER_DATA_DIR`이 빈 문자열로 넘어온다(Actions는 없는 값을 `""`로 넘긴다) → 지정하지 않은 것과 같아야 한다. (Task 1)
2. 덮어쓰기 파일에 값 없이 키만 적었다(`keywords:`) → 기본값을 유지하고 경고한다. 프로그램이 죽지 않는다. (Task 1)
3. 덮어쓰기 파일이 비었거나 주석뿐이다 → 덮어쓰기가 없는 것과 같다. (Task 1)
4. 릴리스 버전을 `v1.0.0`처럼 `v`를 붙여 입력한다 → `1.0.0`과 같게 받는다. (Task 4)
5. `NEWSLETTER_DATA_DIR`이 없는 폴더를 가리킨다(오타) → 폴더를 만들지 않고, 변수 이름이 든 오류로 끝난다. (Task 1)

## 파일 구조

| 파일 | 책임 |
|---|---|
| `src/settings.py` (신규) | 데이터 폴더 해석, 설정 읽기와 덮어쓰기. 네트워크·무거운 의존성 없음 |
| `src/main.py` (수정) | 위치를 `settings`에서 받음. `paths` 명령 추가 |
| `.github/actions/newsletter/action.yml` (신규) | 실제 실행 단계(설치·생성·아티팩트·커밋·발송). 약속 범위 밖의 내부 구성 |
| `.github/workflows/run.yml` (신규) | 공개 진입점. 두 저장소를 내려받고 복합 액션을 부름 |
| `.github/workflows/selftest.yml` (신규) | PR 점검: 단위 시험 + 배치 점검(키 없음) |
| `scripts/release_info.py` (신규) | 버전 문자열 해석, `CHANGELOG.md`에서 해당 버전 본문 추출 |
| `.github/workflows/release.yml` (신규) | 수동 릴리스 |
| `CHANGELOG.md` (신규) | 버전별 변경(받는 사람 관점, 한국어) |
| `tests/test_settings.py`, `tests/test_main_paths.py`, `tests/test_release_info.py` (신규) | 위 코드의 시험 |
| `README.md`, `SETUP.md`, `PRD.md`, `CLAUDE.md` (수정) | 문서 동기화 |
| 시작용 저장소 `stevelee0119/newsletter_v2-starter` | 받는 사람용 실행 파일과 안내문 |

---

### Task 0: 시험 환경

**Files:** 없음(`.venv/`는 이미 `.gitignore`에 있다)

- [ ] **Step 1: 가상환경과 의존성**

Run: `python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt "pytest>=8,<10"`

- [ ] **Step 2: 기준선 확인**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 기존 시험이 모두 통과. 실패가 있으면 이 계획의 변경 전부터 있던 것이므로 사용자에게 알리고 멈춘다.

---

### Task 1: 데이터 폴더와 설정 덮어쓰기 (`src/settings.py`)

**Files:**
- Create: `src/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Consumes: 없음
- Produces:
  - `DATA_DIR_ENV = "NEWSLETTER_DATA_DIR"`
  - `OPTIONAL_KEYS: frozenset[str]` = `{"classify_effort", "classify_max_tokens", "classify_thinking", "gemini_classify_retry_delay", "gemini_content_filter"}` (기본 `config.yaml`에 없지만 코드가 읽는 최상위 키)
  - `@dataclass(frozen=True) class Paths` — 필드 `root: Path`, `data_dir: Path`, `default_config: Path`, `override_config: Path | None`, `archive_dir: Path`, `out_dir: Path`
  - `resolve_paths(root: Path, env: Mapping[str, str] | None = None) -> Paths` (`env`가 `None`이면 `os.environ`)
  - `read_override(paths: Paths) -> dict` (검증된 덮어쓰기 내용, 없으면 `{}`)
  - `load_config(paths: Paths) -> dict`

- [ ] **Step 1: 실패하는 시험 작성**

```python
"""데이터 폴더(NEWSLETTER_DATA_DIR)와 설정 덮어쓰기 시험."""
import logging
from pathlib import Path

import pytest
import yaml

from src import settings as S

ROOT = Path(__file__).parent.parent
DEFAULT = "lookback_hours: 24\nkeywords:\n  defense: [국방부]\nfrontpage:\n  enabled: true\n"


def program(tmp_path: Path) -> Path:
    root = tmp_path / "program"
    root.mkdir()
    (root / "config.yaml").write_text(DEFAULT, encoding="utf-8")
    return root


def with_override(tmp_path: Path, text: str) -> S.Paths:
    root, data = program(tmp_path), tmp_path / "data"
    data.mkdir()
    (data / "config.yaml").write_text(text, encoding="utf-8")
    return S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": str(data)})


def test_unset_env_uses_program_folder(tmp_path):
    root = program(tmp_path)
    p = S.resolve_paths(root, {})
    assert (p.data_dir, p.archive_dir, p.out_dir) == (root, root / "newsletters", root / "out")
    assert p.default_config == root / "config.yaml" and p.override_config is None


@pytest.mark.parametrize("value", ["", "   "])
def test_empty_env_counts_as_unset(tmp_path, value):
    root = program(tmp_path)
    assert S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": value}).data_dir == root


def test_data_dir_moves_archive_and_out(tmp_path):
    root, data = program(tmp_path), tmp_path / "data"
    data.mkdir()
    p = S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": str(data)})
    assert (p.data_dir, p.archive_dir, p.out_dir) == (data, data / "newsletters", data / "out")
    assert p.override_config is None
    assert S.load_config(p) == yaml.safe_load(DEFAULT)


def test_missing_data_dir_is_an_error_and_is_not_created(tmp_path):
    missing = tmp_path / "nope"
    with pytest.raises(RuntimeError, match="NEWSLETTER_DATA_DIR"):
        S.resolve_paths(program(tmp_path), {"NEWSLETTER_DATA_DIR": str(missing)})
    assert not missing.exists()


def test_override_replaces_top_level_keys_only(tmp_path):
    cfg = S.load_config(with_override(tmp_path, "lookback_hours: 12\nfrontpage:\n  timeout_seconds: 5\n"))
    assert cfg["lookback_hours"] == 12
    assert cfg["frontpage"] == {"timeout_seconds": 5}  # 통째로 바뀐다(깊은 병합 아님)
    assert cfg["keywords"] == {"defense": ["국방부"]}  # 적지 않은 항목은 기본값


@pytest.mark.parametrize("text", ["", "# 주석만\n"])
def test_empty_override_changes_nothing(tmp_path, text):
    assert S.load_config(with_override(tmp_path, text)) == yaml.safe_load(DEFAULT)


def test_null_value_keeps_default_and_warns(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        cfg = S.load_config(with_override(tmp_path, "keywords:\n"))
    assert cfg["keywords"] == {"defense": ["국방부"]}
    assert "keywords" in caplog.text


def test_unknown_key_warns_but_applies(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        cfg = S.load_config(with_override(tmp_path, "lookbak_hours: 12\ngemini_content_filter: false\n"))
    assert cfg["lookbak_hours"] == 12 and cfg["gemini_content_filter"] is False
    assert "lookbak_hours" in caplog.text
    assert "gemini_content_filter" not in caplog.text  # 코드가 읽는 선택 키는 경고하지 않는다


@pytest.mark.parametrize("text", ["- a\n- b\n", "keywords: [unclosed\n"])
def test_bad_override_names_the_file(tmp_path, text):
    with pytest.raises(RuntimeError, match="config.yaml"):
        S.load_config(with_override(tmp_path, text))


def test_data_dir_equal_to_program_folder_is_not_an_override(tmp_path):
    root = program(tmp_path)
    p = S.resolve_paths(root, {"NEWSLETTER_DATA_DIR": str(root)})
    assert p.override_config is None and S.load_config(p) == yaml.safe_load(DEFAULT)


def test_real_default_config_loads_unchanged():
    expected = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    assert S.load_config(S.resolve_paths(ROOT, {})) == expected
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_settings.py -q`
Expected: FAIL — `src.settings`가 없다.

- [ ] **Step 3: `src/settings.py` 구현**

위 Interfaces의 이름·시그니처 그대로. 정해 둘 것:
- 경로는 `Path(value).expanduser().resolve()`로 정규화한다. `root`도 `resolve()`한다.
- 값이 비었거나 공백뿐이면 지정하지 않은 것으로 본다.
- 지정했는데 폴더가 없으면 `RuntimeError`(메시지에 `NEWSLETTER_DATA_DIR`과 경로). 폴더를 만들지 않는다.
- `override_config`는 `data_dir != root`이고 `<data_dir>/config.yaml`이 파일일 때만 그 경로, 아니면 `None`.
- `read_override`: 파일이 비면 `{}`. 매핑이 아니거나 YAML 오류면 `RuntimeError`(메시지에 파일 경로). 값이 `None`인 키는 버리고 `logging.warning`. 기본 설정과 `OPTIONAL_KEYS` 어디에도 없는 키는 `logging.warning`만 하고 적용한다.
- `load_config`: 기본 설정을 읽고 `read_override` 결과로 최상위 키를 바꾼 `dict`를 돌려준다.
- 로거 이름은 `"settings"`. 임포트는 표준 라이브러리와 `yaml`만.

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_settings.py -q`
Expected: 모두 통과.

- [ ] **Step 5: 커밋**

```bash
git add src/settings.py tests/test_settings.py
git commit -m "데이터 폴더(NEWSLETTER_DATA_DIR)와 설정 덮어쓰기 추가"
```

---

### Task 2: `main.py`가 위치를 `settings`에서 받게 하고 `paths` 명령 추가

**Files:**
- Modify: `src/main.py` (모듈 상단의 `ROOT`/`OUT_DIR`/`ARCHIVE_DIR`, `_load_config`, `main()`, 모듈 독스트링)
- Test: `tests/test_main_paths.py`

**Interfaces:**
- Consumes: Task 1의 `resolve_paths`, `read_override`, `load_config`, `Paths`
- Produces: 명령 `python -m src.main paths` — 표준 출력에 JSON 한 줄. 키: `data_dir`, `default_config`, `override_config`(없으면 `null`), `override_keys`(정렬된 목록), `archive_dir`, `out_dir`. 파일·폴더를 만들지 않는다.

- [ ] **Step 1: 실패하는 시험 작성**

```python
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
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_main_paths.py -q`
Expected: FAIL — `unknown command: paths`(종료 코드 2).

- [ ] **Step 3: `src/main.py` 수정**

- `PATHS = resolve_paths(ROOT)`, `OUT_DIR = PATHS.out_dir`, `ARCHIVE_DIR = PATHS.archive_dir`. `ROOT`는 그대로 둔다.
- `_load_config()`는 `load_config(PATHS)`를 돌려준다.
- `main()`에 `paths` 분기를 추가하고 위 JSON을 `json.dumps(..., ensure_ascii=False)`로 출력한다.
- `generate()` 시작에서 `PATHS.data_dir != PATHS.root`일 때만 `log.info`로 데이터 폴더와 덮어쓴 키를 한 줄 남긴다(지정하지 않으면 로그도 지금과 같다).
- 모듈 독스트링의 사용법에 `paths`와 `NEWSLETTER_DATA_DIR`을 한 줄씩 더한다.

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 새 시험과 기존 시험 모두 통과.

- [ ] **Step 5: 커밋**

```bash
git add src/main.py tests/test_main_paths.py
git commit -m "main: 위치를 settings에서 받고 paths 명령 추가"
```

---

### Task 3: 호출 진입점과 PR 점검 (복합 액션, `run.yml`, `selftest.yml`)

**Files:**
- Create: `.github/actions/newsletter/action.yml`
- Create: `.github/workflows/run.yml`
- Create: `.github/workflows/selftest.yml`

**Interfaces:**
- Consumes: Task 2의 `python -m src.main paths|generate|send`, `NEWSLETTER_DATA_DIR`
- Produces:
  - 복합 액션 입력: `program-path`(필수), `data-path`(필수), `mode`(`run` 기본 | `check`), `force`·`resend`(기본 `'false'`), `gemini-api-key`·`telegram-bot-token`·`telegram-chat-id`·`naver-client-id`·`naver-client-secret`·`anthropic-api-key`(기본 `''`). 출력: `paths`(`check` 모드의 JSON 한 줄).
  - 재사용 워크플로 `stevelee0119/newsletter_v2/.github/workflows/run.yml@<ref>` — Global Constraints의 secrets·inputs.

- [ ] **Step 1: 문서 확인**

구현 전에 Context7(`/websites/github_en_actions`)로 다음 두 가지를 확인한다. 다르면 사용자에게 알리고 설계를 고친 뒤 진행한다(설계 §11).
- 복합 액션 단계의 `if:`에서 `always()`와 `inputs.*`를 쓸 수 있는지.
- `job.workflow_repository`·`job.workflow_sha`를 단계의 `with:`에서 쓸 수 있는지.

- [ ] **Step 2: `.github/actions/newsletter/action.yml` 작성**

`runs.using: composite`. 모든 `run` 단계는 `shell: bash`. 단계:
1. `actions/setup-python@v7` — `python-version: "3.12"`, `cache: pip`, `cache-dependency-path: ${{ inputs.program-path }}/requirements.txt`.
2. 의존성 설치 — `pip install -r "<program-path>/requirements.txt"`.
3. (`mode == 'check'`만, `id: paths`) `working-directory: <program-path>`에서 `python -m src.main paths` 결과를 `$GITHUB_OUTPUT`의 `json`에 쓴다.
4. (`mode == 'run'`만) 생성 — `working-directory: <program-path>`, `python -m src.main generate`. env: `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `FORCE_GENERATE: ${{ inputs.force }}`.
5. (`always() && mode == 'run'`) `actions/upload-artifact@v7` — `name: selection-trace`, `path: <data-path>/out/trace.json`, `if-no-files-found: ignore`, `retention-days: 14`.
6. (`mode == 'run'`만) 발송본 커밋 — `working-directory: <data-path>`. `out/newsletter.txt`가 있을 때만: `git config user.name "newsletter-bot"`, `user.email "actions@github.com"`, `git add newsletters/`, `git commit -m "newsletter: $(TZ=Asia/Seoul date +%Y-%m-%d) [skip ci]" || true`, `git pull --rebase origin "$GITHUB_REF_NAME" || true`, `git push origin "HEAD:$GITHUB_REF_NAME"`.
7. (`mode == 'run'`만) 발송 — `working-directory: <program-path>`, `python -m src.main send`. env: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `RESEND_ARCHIVE: ${{ inputs.resend }}`.

3·4·7번 단계에는 `NEWSLETTER_DATA_DIR: ${{ github.workspace }}/${{ inputs.data-path }}`를 준다.

`newsletter.yml`과 다른 점은 두 가지뿐이다: 커밋 메시지 날짜가 KST 기준이고, 푸시 대상이 `main` 고정이 아니라 실행 중인 브랜치다.

- [ ] **Step 3: `.github/workflows/run.yml` 작성**

```yaml
name: newsletter-run

# 다른 저장소가 버전을 지정해 부르는 공개 진입점. 이름·secrets·inputs는 v1 동안 바꾸지 않는다(CHANGELOG.md, PRD.md).
on:
  workflow_call:
    inputs:
      force:
        description: "수동 실행일 때 당일분이 있어도 다시 생성할지 (예약 실행에는 적용 안 됨)"
        type: boolean
        default: true
      resend:
        description: "수동 실행에서 force=false와 함께 켜면 당일 발송본을 텔레그램으로 재발송"
        type: boolean
        default: false
    secrets:
      GEMINI_API_KEY: { required: true }
      TELEGRAM_BOT_TOKEN: { required: false }
      TELEGRAM_CHAT_ID: { required: false }
      NAVER_CLIENT_ID: { required: false }
      NAVER_CLIENT_SECRET: { required: false }
      ANTHROPIC_API_KEY: { required: false }

permissions:
  contents: write

jobs:
  newsletter:
    runs-on: ubuntu-latest
    timeout-minutes: 90
    concurrency:
      group: newsletter-run
      cancel-in-progress: false
    steps:
      - name: 부르는 쪽 저장소 (설정·발송본)
        uses: actions/checkout@v7
        with:
          path: data
      - name: 프로그램 (부른 버전 그대로)
        uses: actions/checkout@v7
        with:
          repository: ${{ job.workflow_repository }}
          ref: ${{ job.workflow_sha }}
          path: program
      - uses: ./program/.github/actions/newsletter
        with:
          program-path: program
          data-path: data
          mode: run
          force: ${{ github.event_name == 'workflow_dispatch' && inputs.force }}
          resend: ${{ github.event_name == 'workflow_dispatch' && inputs.resend }}
          gemini-api-key: ${{ secrets.GEMINI_API_KEY }}
          telegram-bot-token: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          telegram-chat-id: ${{ secrets.TELEGRAM_CHAT_ID }}
          naver-client-id: ${{ secrets.NAVER_CLIENT_ID }}
          naver-client-secret: ${{ secrets.NAVER_CLIENT_SECRET }}
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

- [ ] **Step 4: `.github/workflows/selftest.yml` 작성**

- `on`: `pull_request`(paths: `src/**`, `tests/**`, `scripts/**`, `requirements.txt`, `config.yaml`, `CHANGELOG.md`, `.github/actions/**`, `.github/workflows/run.yml`, `.github/workflows/selftest.yml`, `.github/workflows/release.yml`)와 `workflow_dispatch`. `permissions: contents: read`. secrets를 쓰지 않는다.
- job `unit`: 체크아웃 → 파이썬 3.12(`cache: pip`) → `pip install -r requirements.txt "pytest>=8,<10"` → `python -m pytest tests`.
- job `layout`: 받는 사람 저장소를 흉내 낸다.
  1. `actions/checkout@v7` — `path: program`.
  2. `mkdir -p data && printf 'lookback_hours: 12\n' > data/config.yaml`.
  3. `id: nl`, `uses: ./program/.github/actions/newsletter` — `program-path: program`, `data-path: data`, `mode: check`.
  4. 검사(파이썬 한 단계, `PATHS: ${{ steps.nl.outputs.paths }}`): `data_dir`이 `$GITHUB_WORKSPACE/data`, `archive_dir`이 그 아래 `newsletters`, `out_dir`이 그 아래 `out`, `override_config`가 그 아래 `config.yaml`, `override_keys == ["lookback_hours"]`. 그리고 `data/` 안에 `config.yaml`만 있고, `git -C program status --porcelain`이 비어 있다.

- [ ] **Step 5: 문법 확인**

Run: `.venv/bin/python -c "import yaml,sys; [yaml.safe_load(open(f, encoding='utf-8')) for f in sys.argv[1:]]; print('ok')" .github/actions/newsletter/action.yml .github/workflows/run.yml .github/workflows/selftest.yml`
Expected: `ok`

- [ ] **Step 6: 커밋·푸시하고 PR 점검 확인**

```bash
git add .github/actions/newsletter/action.yml .github/workflows/run.yml .github/workflows/selftest.yml
git commit -m "호출용 워크플로(run.yml)와 PR 점검(selftest) 추가"
git push -u origin claude/zen-bohr-g8asn6
```

Run: `gh api "repos/stevelee0119/newsletter_v2/commits/$(git rev-parse HEAD)/check-runs" --jq '.check_runs[] | {name, status, conclusion}'`
Expected: `unit`과 `layout`이 모두 `success`. 실패하면 로그의 원인을 고친 뒤 다시 확인한다(시험을 끄거나 건너뛰지 않는다).

---

### Task 4: 릴리스 도구 (`release_info.py`, `release.yml`, `CHANGELOG.md`)

**Files:**
- Create: `scripts/release_info.py`
- Create: `.github/workflows/release.yml`
- Create: `CHANGELOG.md`
- Test: `tests/test_release_info.py`

**Interfaces:**
- Consumes: 없음
- Produces:
  - `@dataclass(frozen=True) class ReleaseInfo` — `tag: str`(`"v1.0.0-rc.1"`), `base: str`(`"1.0.0"`), `major_tag: str`(`"v1"`), `prerelease: bool`
  - `parse_version(raw: str) -> ReleaseInfo` (잘못된 형식이면 `ValueError`)
  - `changelog_section(text: str, base: str) -> str` (없거나 비면 `LookupError`)
  - CLI: `python scripts/release_info.py <버전> <CHANGELOG 경로> <본문 출력 경로>` — 본문을 파일에 쓰고 표준 출력에 `tag=…`, `major_tag=…`, `prerelease=true|false` 세 줄. 오류면 메시지를 표준 오류에 쓰고 종료 코드 1.

- [ ] **Step 1: 실패하는 시험 작성**

```python
"""릴리스 버전 해석과 CHANGELOG 본문 추출 시험."""
import pytest

from scripts import release_info as R

LOG = "# 변경 기록\n\n## v1.1.0\n\n- 둘째\n\n## v1.0.0\n\n- 첫 릴리스\n- 항목 둘\n\n## v0.9.0\n"


@pytest.mark.parametrize("raw", ["1.0.0", "v1.0.0", " 1.0.0 "])
def test_release_version(raw):
    assert R.parse_version(raw) == R.ReleaseInfo(tag="v1.0.0", base="1.0.0", major_tag="v1", prerelease=False)


def test_prerelease_version():
    assert R.parse_version("2.3.4-rc.2") == R.ReleaseInfo(tag="v2.3.4-rc.2", base="2.3.4", major_tag="v2", prerelease=True)


@pytest.mark.parametrize("raw", ["", "1.0", "1.0.0-beta", "1.0.0-rc", "v", "1.0.0.0", "latest"])
def test_bad_version_is_rejected(raw):
    with pytest.raises(ValueError):
        R.parse_version(raw)


def test_section_is_the_body_until_the_next_version():
    assert R.changelog_section(LOG, "1.0.0") == "- 첫 릴리스\n- 항목 둘"


def test_section_does_not_match_a_longer_version():
    with pytest.raises(LookupError):
        R.changelog_section("## v1.0.01\n\n- 다른 버전\n", "1.0.0")


@pytest.mark.parametrize("base", ["2.0.0", "0.9.0"])  # 없는 버전, 본문이 빈 버전
def test_missing_or_empty_section_is_an_error(base):
    with pytest.raises(LookupError):
        R.changelog_section(LOG, base)


def test_heading_may_carry_a_trailing_note():
    assert R.changelog_section("## v1.0.0 — 첫 공개\n\n- 내용\n", "1.0.0") == "- 내용"
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_release_info.py -q`
Expected: FAIL — `scripts.release_info`가 없다.

- [ ] **Step 3: `scripts/release_info.py` 구현**

- 허용 형식은 앞뒤 공백과 앞의 `v` 하나를 뗀 뒤 `^\d+\.\d+\.\d+(-rc\.\d+)?$`.
- 제목 줄은 `## v<base>` 뒤에 줄 끝이거나 공백이 오는 줄. 본문은 다음 `## ` 줄 전까지이며 앞뒤 공백을 뗀다.
- 시험판은 `base`의 항목을 본문으로 쓴다(시험판 전용 항목을 요구하지 않는다).
- `src/`와 `scripts/`는 `__init__.py` 없이 네임스페이스 패키지로 돈다(기존 시험의 `from src import …`와 `python -m scripts.eval_models`가 그렇게 동작한다). `__init__.py`를 추가하지 않는다. 시험은 저장소 루트에서 `python -m pytest`로 돌린다.

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 모두 통과.

- [ ] **Step 5: `CHANGELOG.md` 작성**

머리말(받는 사람 관점으로 적는다는 한 줄, v1 약속 범위 요약 — 설계 §6.3의 두 목록)과 `## v1.0.0` 항목. 항목 내용: 다른 저장소에서 `run.yml@v1`로 불러 쓸 수 있음, `NEWSLETTER_DATA_DIR`와 설정 덮어쓰기 규칙, 필수·선택 secrets. 날짜는 적지 않는다(릴리스 날짜는 GitHub Release에 남는다).

Run: `.venv/bin/python scripts/release_info.py v1.0.0-rc.1 CHANGELOG.md /tmp/notes.md && cat /tmp/notes.md`
Expected: `tag=v1.0.0-rc.1`, `major_tag=v1`, `prerelease=true` 세 줄과 v1.0.0 항목 본문.

- [ ] **Step 6: `.github/workflows/release.yml` 작성**

- `on: workflow_dispatch`만. 입력 `version`(필수, 설명 `예: 1.0.0 (시험판은 1.0.0-rc.1)`). `permissions: contents: write`. `concurrency: group: release`.
- 단계 순서:
  1. `github.ref`가 `refs/heads/${{ github.event.repository.default_branch }}`가 아니면 실패.
  2. `actions/checkout@v7` — `fetch-depth: 0`(태그 포함).
  3. 파이썬 3.12 → `pip install -r requirements.txt "pytest>=8,<10"` → `python -m pytest tests`.
  4. `id: info` — `python scripts/release_info.py "<version>" CHANGELOG.md notes.md >> "$GITHUB_OUTPUT"`. 버전은 `env`로 넘긴다(표현식을 셸 문자열에 직접 넣지 않는다).
  5. `git rev-parse -q --verify "refs/tags/<tag>"`가 성공하면 "이미 있는 태그" 오류로 실패.
  6. `gh release create "<tag>" --title "<tag>" --notes-file notes.md --target "$GITHUB_SHA"` — 시험판이면 `--prerelease`를 더한다. `GH_TOKEN: ${{ github.token }}`.
  7. 시험판이 아닐 때만: `git tag -f "<major_tag>" "$GITHUB_SHA"` 후 `git push -f origin "<major_tag>"`.

- [ ] **Step 7: 문법 확인 후 커밋**

Run: `.venv/bin/python -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml', encoding='utf-8')); print('ok')"`
Expected: `ok`. (`release.yml`의 실제 동작은 병합 뒤 Task 7의 시험판에서 처음 검증된다.)

```bash
git add scripts/release_info.py tests/test_release_info.py CHANGELOG.md .github/workflows/release.yml
git commit -m "수동 릴리스 워크플로와 CHANGELOG 추가"
```

---

### Task 5: 문서 동기화

**Files:**
- Modify: `README.md`, `SETUP.md`, `PRD.md`, `CLAUDE.md`

문장은 구현자가 쓴다. 아래 사실은 빠짐없이, 값은 그대로 넣는다.

- [ ] **Step 1: `README.md`**

- "빠른 시작"을 두 갈래로 나눈다: **내 저장소에서 불러 쓰기(권장)** 와 **이 저장소를 직접 운영·로컬 실행**(기존 내용).
- 불러 쓰기 절에 넣을 것:
  - 시작용 저장소 링크 `https://github.com/stevelee0119/newsletter_v2-starter`와 세 단계(복사 → Secrets 등록 → 수동 실행).
  - 받는 사람 저장소 모습과 실행 파일(설계 §5의 내용. 호출은 `@v1`).
  - `@v1`은 v1.0.0 릴리스부터 동작하며, 최신 버전은 릴리스 목록 `https://github.com/stevelee0119/newsletter_v2/releases`에서 확인한다는 문장.
  - 설정 덮어쓰기 규칙과 두세 줄짜리 예(`lookback_hours`, `keywords`).
  - 버전 고정 방법(`@v1.0.0`, 커밋 SHA).
  - 비용은 각자 부담이며 수치는 같은 문서의 "비용" 절을 가리킨다(가장 최근 추정: 실행당 약 $1.3 안팎, 이후 후보 확대로 더 늘 수 있음).
  - 받는 사람의 키는 매 실행마다 이 저장소에서 내려받은 코드에 전달된다는 사실과 고정으로 통제할 수 있다는 점.
  - 비공개 저장소는 Actions 무료 분량 한도가 있다는 점.
- "프로젝트 구조"에 새 파일을, "문서"에 `CHANGELOG.md`를 더한다. 로컬 실행 설명에 `NEWSLETTER_DATA_DIR`과 `python -m src.main paths`를 한 줄씩 더한다.

- [ ] **Step 2: `SETUP.md`**

- 맨 앞에 "A. 내 저장소에서 불러 쓰기(권장)"를 추가한다: 준비물, 시작용 저장소 복사(또는 파일 직접 추가), Secrets 등록 위치, 수동 실행으로 확인, 설정 덮어쓰기, 버전 고정.
- 기존 내용은 "B. 이 저장소를 직접 운영하기"로 묶는다. 키 발급 절(§1~§3-1)은 A·B 공통임을 적는다.
- 문제 해결에 추가: 푸시가 403이면 실행 파일의 `permissions: contents: write`를 확인한다. 기본 브랜치에 PR 필수 규칙이 있으면 발송본 커밋이 거부된다.

- [ ] **Step 3: `PRD.md`**

- §2 사용자 결정 사항: 릴리스 대상(직접 돌릴 사람), 방식(버전 호출), 시작용 저장소 생성, 윈도우 설치본 중단(모두 2026-12-25).
- §4 아키텍처: 호출 구조(`run.yml` → `data/`·`program/` 체크아웃 → 복합 액션), `NEWSLETTER_DATA_DIR`과 덮어쓰기 규칙(경고 규칙 포함), `paths` 명령, `selftest.yml`, `release.yml` 절차, v1 약속 범위.
- §4 "필요한 GitHub Secrets": 부르는 쪽 저장소에도 같은 이름으로 등록한다는 점.
- §6 리스크: 설계 §9의 항목(동시 장애, 공급망, 유지 기대, secret 추가, 두 벌의 실행 단계, 공개 유지, 약관·저작권 별도 검토).
- §7 마일스톤: 이번 작업.

- [ ] **Step 4: `CLAUDE.md`**

- 문서 동기화 표에 `CHANGELOG.md` 행: 받는 사람에게 보이는 변경이 있을 때.
- 새 절 "릴리스 규칙": `newsletter.yml`의 실행 단계와 `.github/actions/newsletter/action.yml`은 함께 고친다. `run.yml`의 이름·secrets·inputs, 데이터 폴더 구조, 덮어쓰기 규칙은 v1 동안 깨지 않는다. `release.yml` 실행(시험판 포함)은 사용자가 지시했을 때만 한다. 설정 키 이름·형식을 바꾸면 `CHANGELOG.md`에 "설정 변경 필요"로 적는다.
- "검증 관례"에 추가: PR에서 `selftest`(단위 시험·배치 점검, 키 없음)가 돈다. `run.yml` 전체 경로는 시작용 저장소에서 수동 실행으로만 확인한다.

- [ ] **Step 5: 확인 후 커밋·푸시**

Run: `grep -n "newsletter_v2-starter\|NEWSLETTER_DATA_DIR\|CHANGELOG" README.md SETUP.md PRD.md CLAUDE.md | wc -l`
Expected: 네 문서 모두에서 해당 내용이 잡힌다(0이 아니다). 그리고 `.venv/bin/python -m pytest tests -q`가 통과한다.

```bash
git add README.md SETUP.md PRD.md CLAUDE.md
git commit -m "문서 동기화: 불러 쓰기 안내·릴리스 규칙"
git push
```

PR 본문을 구현 내용에 맞게 고친다(기존 PR 21, 초안 유지).

---

### Task 6: 병합과 운영 회귀 확인 (사용자 지시 필요)

- [ ] **Step 1: 전체 리뷰와 PR 준비** — 선택한 실행 방식의 최종 리뷰를 마치고 PR 점검이 모두 통과했는지 확인한 뒤, 사용자에게 병합을 요청한다. 병합은 사용자가 하거나 사용자가 지시했을 때만 한다.
- [ ] **Step 2: 운영 회귀 확인** — 병합 뒤, 사용자에게 알리고 `daily-newsletter`를 수동 실행한다(`force=true`). 운영 텔레그램으로 1회 재발송되고 Gemini 비용이 1회분 든다(설계 §7).
  Expected: 실행 로그에 수집 → `분류 완료` → `생성 완료` → `발송 완료`가 있고, `main`에 당일 발송본 커밋이 생긴다. 실패하면 병합분을 되돌리는 PR을 올리고 원인을 보고한다(다음 06:20 실행 전에).

---

### Task 7: 시작용 저장소와 시험판 (사용자 지시 필요)

**Files (시작용 저장소 `stevelee0119/newsletter_v2-starter`):**
- Create: `.github/workflows/newsletter.yml`
- Create: `README.md`

- [ ] **Step 1: 저장소 생성** — 사용자에게 새 저장소 양식을 띄운다(이름 `newsletter_v2-starter`, 공개). 생성되면 세션에 붙인다.
- [ ] **Step 2: 시험판 릴리스** — 사용자 지시를 받아 `release.yml`을 `1.0.0-rc.1`로 실행한다.
  Expected: 태그 `v1.0.0-rc.1`과 사전 릴리스가 생기고, 태그 `v1`은 없다.
- [ ] **Step 3: 시작용 저장소 내용 푸시**

`.github/workflows/newsletter.yml`(시험 동안은 `@v1.0.0-rc.1`, Task 8에서 `@v1`로 바꾼다):

```yaml
name: daily-newsletter

on:
  schedule:
    - cron: "20 21 * * *"   # 매일 06:20 KST (UTC 21:20)
  workflow_dispatch:

permissions:
  contents: write

jobs:
  newsletter:
    # 시작용 저장소 자체에서는 예약 실행을 돌리지 않는다. 복사한 저장소에서는 그대로 실행된다.
    if: github.repository != 'stevelee0119/newsletter_v2-starter' || github.event_name == 'workflow_dispatch'
    uses: stevelee0119/newsletter_v2/.github/workflows/run.yml@v1.0.0-rc.1
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
      TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
      NAVER_CLIENT_ID: ${{ secrets.NAVER_CLIENT_ID }}
      NAVER_CLIENT_SECRET: ${{ secrets.NAVER_CLIENT_SECRET }}
```

`README.md`: 세 단계 안내, Secrets 표(이름·필수 여부·발급 안내는 본 저장소 `SETUP.md` 링크), 설정 덮어쓰기, 버전 고정, 비용·신뢰 안내, 본 저장소 링크.

- [ ] **Step 4: 다른 저장소에서 실제 호출** — 사용자가 시작용 저장소에 `GEMINI_API_KEY`를 등록한다(텔레그램은 선택). 사용자에게 알리고 수동 실행한다.
  Expected: 실행이 성공하고, 시작용 저장소에 `newsletters/<오늘>.md` 커밋이 생기며, 그 커밋이 바꾼 파일은 그 하나뿐이다(`program/`·`out/` 없음). 아티팩트 `selection-trace`가 있다. 텔레그램을 등록했다면 수신된다.
  실패하면 본 저장소에서 고쳐 병합한 뒤 `1.0.0-rc.2`로 다시 한다.

---

### Task 8: 정식 릴리스와 마무리 (사용자 지시 필요)

- [ ] **Step 1: 정식 릴리스** — 사용자 지시를 받아 `release.yml`을 `1.0.0`으로 실행한다.
  Expected: 태그 `v1.0.0`과 릴리스가 생기고, `v1`이 같은 커밋을 가리킨다.
- [ ] **Step 2: 시작용 저장소 마무리** — 실행 파일의 호출을 `@v1`로 바꾸고, 시험으로 생긴 `newsletters/`를 지워 커밋한다. 저장소를 템플릿으로 지정한다(`gh api -X PATCH repos/stevelee0119/newsletter_v2-starter -F is_template=true`).
  Expected: `gh api repos/stevelee0119/newsletter_v2-starter --jq .is_template`가 `true`, 기본 브랜치에 `newsletters/`가 없다.
- [ ] **Step 3: 결과 보고** — 통과한 검증과 하지 못한 검증을 구분해 사용자에게 보고한다. 릴리스 안내에는 실제로 통과한 것만 적는다.
