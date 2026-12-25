# Claude 모델 전환 2단계(3단계 분류를 Opus 5.6으로) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 이 저장소의 매일 발송에서 3단계 분류를 측정한 조건 그대로 Claude Opus 5.6으로 돌리고, 실패하면 같은 모델 재전송 뒤 Gemini 4 Neon으로 대체한다. 불러 쓰는 사람의 기본 설정은 그대로 둔다.

**Architecture:** 설정에 환경변수로 지정하는 덮어쓰기 층(`NEWSLETTER_CONFIG_OVERRIDE`)을 더하고 `newsletter.yml`만 `config.operating.yaml`을 가리킨다. `classify()`의 Claude 경로에 재전송 루프와 Gemini 대체를 더하고, `generate()`가 대체를 실행 페이지 경고로 드러낸다.

**Tech Stack:** Python 3.12, `anthropic>=2.17,<3`, `google-genai`, pytest 8~9, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-25-claude-stage3-switch-design.md`

## Global Constraints

- 기본 `config.yaml`의 값은 바꾸지 않는다(주석만). 받는 사람(`run.yml`·`action.yml`)의 실행 결과·필요 키가 달라지면 안 된다.
- `run.yml`의 secrets·inputs, 데이터 폴더 구조, 덮어쓰기 규칙(최상위 키 통째로)을 바꾸지 않는다.
- 기존 설정의 동작은 그대로다: `classify_provider: gemini`는 `classify_fallback`이 `false`가 아니면 Claude로 대체, `classify_provider: anthropic`은 `classify_fallback`이 `true`일 때만 Gemini로 대체. `claude_classify_attempts` 기본 1.
- 운영 조건은 측정 조건 `O56-high`와 같다: `model: claude-opus-5-6`, `classify_thinking: adaptive`, `classify_effort: high`, `classify_max_tokens: 64000`. 서버 측 `fallbacks`·프롬프트 캐시는 쓰지 않는다.
- 측정(`scripts/eval_models.py`)에서 한 조건이 다른 모델로 대체되면 안 된다(`classify_fallback=False` 유지, 재전송 기본 1).
- 코드가 읽는 새 최상위 키는 `settings.OPTIONAL_KEYS`에 넣는다(`tests/test_contract.py`).
- 실제 API 호출 시험은 하지 않는다. `python -m pytest tests`가 키 없이 통과해야 한다.
- 키를 저장소·로그에 넣지 않는다. 릴리스(`release.yml`)는 돌리지 않는다.
- 문서 동기화: `PRD.md`·`README.md`·`SETUP.md`·`CHANGELOG.md`를 같은 작업에서 고친다(CLAUDE.md).

## Review Focus

1. Claude 키가 없거나 빈 문자열(Actions의 없는 secret) → 재전송으로 시간을 쓰지 않고 바로 Neon으로 대체되고 경고가 남는다. (Task 2)
2. Claude와 대체 Gemini가 모두 실패 → 두 오류가 함께 보이는 예외로 끝나고, 대체 경로가 다시 Claude를 부르지 않는다. (Task 2)
3. 받는 사람이 데이터 폴더 `config.yaml`로 덮어쓰는 실행에는 운영 설정이 섞이지 않고, 두 층이 모두 있으면 데이터 폴더가 이긴다. (Task 1)
4. `NEWSLETTER_CONFIG_OVERRIDE`가 빈 문자열·오타 경로 → 빈 값은 미지정, 없는 파일은 변수 이름을 넣은 오류. (Task 1)
5. 대체 사유에 줄바꿈·`%`가 들어 있어도 경고 한 줄이 깨지지 않는다. (Task 3)

---

### Task 1: 설정 덮어쓰기 층 — `NEWSLETTER_CONFIG_OVERRIDE`

**Files:**
- Modify: `src/settings.py`
- Modify: `src/main.py` (`paths` 출력, `generate()` 시작 로그)
- Test: `tests/test_settings.py`, `tests/test_main_paths.py`

**Interfaces:**
- Produces: `settings.CONFIG_OVERRIDE_ENV = "NEWSLETTER_CONFIG_OVERRIDE"`; `Paths.operating_config: Path | None = None`(마지막 필드); `settings.read_operating(paths: Paths) -> dict`; `load_config(paths)`는 기본 ← 운영 파일 ← 데이터 폴더 순으로 덮어쓴다. `python -m src.main paths` JSON에 `operating_config`(문자열 또는 null)·`operating_keys`(정렬된 목록)가 더해진다.

- [ ] **Step 1: 실패하는 시험을 쓴다** (`tests/test_settings.py`)

```python
def with_operating(tmp_path, text, env=None):
    root = program(tmp_path)
    (root / "ops.yaml").write_text(text, encoding="utf-8")
    return S.resolve_paths(root, {"NEWSLETTER_CONFIG_OVERRIDE": "ops.yaml", **(env or {})})

def test_operating_override_is_off_by_default(tmp_path):
    assert S.resolve_paths(program(tmp_path), {}).operating_config is None

@pytest.mark.parametrize("value", ["", "   "])
def test_empty_operating_env_counts_as_unset(tmp_path, value): ...   # operating_config is None

def test_operating_override_replaces_top_level_keys(tmp_path):
    p = with_operating(tmp_path, "lookback_hours: 12\n")
    assert p.operating_config == p.root / "ops.yaml"       # 상대 경로는 프로그램 폴더 기준
    assert S.load_config(p)["lookback_hours"] == 12 and S.read_operating(p) == {"lookback_hours": 12}

def test_absolute_operating_path_is_used_as_is(tmp_path): ...
def test_missing_operating_file_is_an_error_naming_the_variable(tmp_path):   # match="NEWSLETTER_CONFIG_OVERRIDE"
def test_data_folder_override_wins_over_operating_override(tmp_path):
    # ops.yaml: lookback_hours: 12, frontpage: {enabled: false} / data/config.yaml: lookback_hours: 6
    # → lookback_hours == 6, frontpage == {"enabled": False}; read_override(p) == {"lookback_hours": 6}
def test_operating_override_warns_about_unknown_keys_and_keeps_defaults_for_nulls(tmp_path, caplog): ...
def test_bad_operating_file_names_the_file(tmp_path):   # "- a\n" → RuntimeError match="ops.yaml"
```

`tests/test_main_paths.py`: `paths` 출력에 기본 실행은 `operating_config is None`·`operating_keys == []`, 환경변수를 주면 파일 경로와 키가 나온다(이 파일의 기존 시험이 하위 프로세스를 쓰는 방식 그대로).

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_settings.py tests/test_main_paths.py -q` → 새 시험이 `operating_config`·`read_operating` 없음으로 실패.
- [ ] **Step 3: 구현** — `resolve_paths`가 변수를 읽어 경로를 정하고(없는 파일은 `RuntimeError`), `_override`를 파일 경로를 받는 형태로 일반화해 두 층에 같이 쓴다. `main.py`의 `paths` 출력과 `generate()` 로그("운영 설정 덮어쓰기: 파일 (키)")를 더한다.
- [ ] **Step 4: 통과 확인** — `python -m pytest tests -q` → 전부 통과.
- [ ] **Step 5: 커밋** — `설정: 환경변수로 지정하는 덮어쓰기 파일(NEWSLETTER_CONFIG_OVERRIDE) 추가`

### Task 2: Claude 재전송과 Gemini 대체

**Files:**
- Modify: `src/classify.py`, `src/settings.py`(`OPTIONAL_KEYS`에 `claude_classify_attempts`·`claude_classify_retry_delay`)
- Test: `tests/test_classify_claude.py`(재전송), 새 `tests/test_classify_fallback.py`(대체)

**Interfaces:**
- Consumes: 기존 `_classify_gemini(candidates, config, stats, recent_titles)`, `_create(client, call_kwargs, **extra)`.
- Produces: `classify()`가 `classify_provider: anthropic`·`classify_fallback is True`일 때 Claude 실패를 Gemini로 대체하고 `stats`에 `fallback_from`(Claude 모델)·`fallback_reason`을 남긴다. `_classify_claude`는 `stats["attempts"]`(보낸 횟수)를 남긴다. `_claude_retryable(e: Exception) -> bool`.

- [ ] **Step 1: 실패하는 시험을 쓴다**

재전송(`tests/test_classify_claude.py`; `_create`를 응답·예외 목록을 차례로 내는 가짜로 바꾸고 `time.sleep`을 기록):
  - `claude_classify_attempts: 2`, 첫 응답 `schema_enforcement_failed`·둘째 `end_turn` → 결과 반환, 호출 2회, `stats["attempts"] == 2`, 대기 `[15.0]`(`claude_classify_retry_delay` 기본).
  - 키가 없으면(기본 1) `schema_enforcement_failed`에서 호출 1회로 예외(기존 시험 유지).
  - `refusal`은 `attempts: 3`이어도 호출 1회로 예외.
  - `max_tokens`·텍스트 블록 없음·JSON 오류는 다시 보낸다.
  - `_claude_retryable`: `APIConnectionError` → True; `APIStatusError` 상태 200(스트림 도중)·408·409·429·500·529 → True; 400·401·403·404 → False; `TypeError`·`RuntimeError` → False.
  - 마지막 시도까지 실패하면 마지막 오류를 낸다. `claude_classify_retry_delay: 2`, `attempts: 3` → 대기 `[2.0, 4.0]`.

대체(`tests/test_classify_fallback.py`; `_classify_claude`·`_classify_gemini`를 가짜로):
  - `anthropic` + `classify_fallback: True`, Claude 예외 → Gemini 결과 반환, `stats["fallback_from"] == "claude-opus-5-6"`, `fallback_reason`에 Claude 오류 문구, Gemini가 채운 `provider == "gemini"`.
  - `anthropic` + 키 없음 / `False` → Claude 예외가 그대로 나오고 Gemini를 부르지 않는다.
  - `anthropic` + `True`, 둘 다 실패 → 예외 메시지에 두 오류 문구가 모두 있고 Claude는 1회만 불린다.
  - `gemini` + 키 없음(기본 대체), Gemini 예외 → Claude 결과, `fallback_from == gemini_classify_model`. Claude도 실패하면 그 예외가 나오고 Gemini를 다시 부르지 않는다.
  - `gemini` + `False` → Gemini 예외 그대로.
  - Claude 성공 시 Gemini를 부르지 않고 `fallback_from`이 없다.

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_classify_claude.py tests/test_classify_fallback.py -q`.
- [ ] **Step 3: 구현** — 응답 한 번을 받아 검사하는 부분을 함수로 떼고(`_ClaudeResponseError(retryable)`), `_classify_claude`에 시도 루프를 둔다(대기는 `delay * 2 ** (attempt - 1)`). `classify()`에 Claude→Gemini 대체를 더한다. 도큐스트링의 설정 키 설명을 고친다.
- [ ] **Step 4: 통과 확인** — `python -m pytest tests -q`.
- [ ] **Step 5: 커밋** — `분류: Claude 경로 재전송과 Gemini 대체(classify_fallback 양방향)`

### Task 3: 대체를 실행 페이지 경고로

**Files:**
- Modify: `src/main.py`
- Test: 새 `tests/test_classify_notice.py`

**Interfaces:**
- Consumes: Task 2의 `stats`(`provider`·`model`·`fallback_from`·`fallback_reason`·`attempts`·토큰).
- Produces: `main.fallback_annotation(stats: dict) -> str | None` — 대체가 없으면 `None`, 있으면 `"::warning title=분류 모델 대체::<원래 모델> 실패로 <쓴 모델>로 대체 — <사유>"`(메시지의 `%`·줄바꿈은 `%25`·`%0D`·`%0A`로 바꾼 한 줄). `generate()`는 `classify(..., stats=stats)`로 부르고, 대체가 있으면 경고 로그를 남기며 `GITHUB_ACTIONS == "true"`일 때 그 줄을 표준 출력에 낸다.

- [ ] **Step 1: 실패하는 시험** — 대체 없음 → `None`; 대체 있음 → 접두사·두 모델 이름·사유 포함; 사유에 `"a\nb 100%"` → 결과가 한 줄이고 `%0A`·`%25` 포함.
- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_classify_notice.py -q`.
- [ ] **Step 3: 구현.**
- [ ] **Step 4: 통과 확인** — `python -m pytest tests -q`.
- [ ] **Step 5: 커밋** — `생성: 분류에 쓴 모델을 로그에 남기고 대체는 실행 경고로 드러냄`

### Task 4: 운영 설정·워크플로·문서

**Files:**
- Create: `config.operating.yaml`
- Modify: `.github/workflows/newsletter.yml`(작업 `env`), `.github/workflows/selftest.yml`(`paths`에 `config.operating.yaml`·`.github/workflows/newsletter.yml`), `.github/actions/newsletter/action.yml`(머리 주석의 "다른 점"에 한 줄), `config.yaml`(주석만)
- Modify: `PRD.md`, `README.md`, `SETUP.md`, `CHANGELOG.md`
- Test: 새 `tests/test_operating_config.py`

- [ ] **Step 1: 실패하는 시험** (`tests/test_operating_config.py`)
  - `newsletter.yml`의 작업 `env`에 `NEWSLETTER_CONFIG_OVERRIDE == "config.operating.yaml"`이 있고 그 파일이 있다.
  - `action.yml`·`run.yml`·`model-eval.yml` 본문에 `NEWSLETTER_CONFIG_OVERRIDE`가 없다.
  - 운영 설정의 모든 키가 기본 설정 키이거나 `OPTIONAL_KEYS`다.
  - `load_config(resolve_paths(ROOT, {env: "config.operating.yaml"}))`의 `classify_provider`·`model`·`classify_thinking`·`classify_effort`·`classify_max_tokens`가 `scripts.eval_models.CLAUDE_STAGE3["O56-high"]`의 같은 키와 같고, `classify_fallback is True`, `claude_classify_attempts == 2`, 대체 경로 값은 기본(`gemini-4-neon`·`MEDIUM`·3).
  - 기본 설정(환경변수 없음)은 `classify_provider == "gemini"`, `classify_fallback is False`.
- [ ] **Step 2: 실패 확인.**
- [ ] **Step 3: 파일·워크플로를 만든다.**
- [ ] **Step 4: 문서를 고친다** — 설계 §5.5. PRD "모델 비교 실측"에 3차 실측(설계 §2의 표·판정·심사 비일관성·한계)을 적는다. CHANGELOG `v1.0.1`에는 받는 사람에게 보이는 것만: `classify_fallback`이 `anthropic`에서도 동작, 새 선택 키 둘, 분류 모델 대체 경고, 기본 설정은 그대로.
- [ ] **Step 5: 통과 확인** — `python -m pytest tests -q`; 워크플로 YAML이 읽히는지 확인.
- [ ] **Step 6: 커밋** — `운영: 3단계 분류를 Claude Opus 5.6으로(실패 시 Neon 대체), 문서 갱신`

---

## 마무리 점검

- `python -m pytest tests -q` 전부 통과.
- `git diff --stat origin/main -- config.yaml`의 변경이 주석뿐인지: `python -c "import yaml,subprocess;a=yaml.safe_load(subprocess.run(['git','show','origin/main:config.yaml'],capture_output=True,text=True).stdout);b=yaml.safe_load(open('config.yaml',encoding='utf-8'));print(a==b)"` → `True`.
- `git diff --name-only origin/main -- .github/workflows/run.yml` → 출력 없음.
- `EVAL_SET=claude python -c "import scripts.eval_models as E; print(sorted(E.SET.stage3))"` → `['GN-medium', 'O56-high', 'S56-high']`.
