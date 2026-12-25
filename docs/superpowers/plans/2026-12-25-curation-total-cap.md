# 기사 엄선(총량 상한) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 이 저장소의 매일 발송에서 각 분야의 주요·관심 뉴스만 싣고 뉴스 섹션 총량을 60건 이하로 유지한다. 불러 쓰는 실행의 기본 동작은 바꾸지 않는다.

**Architecture:** 선택 설정 `curation`(기본 꺼짐)이 켜지면 ① 분류 지시문 규칙 8이 엄선 문구(총량 포함)로 바뀌고 ② 주제 누락 점검 지시문에 중요도 조건이 붙고 ③ 뒤 단계가 끝난 뒤 코드가 총량 상한을 보장한다(각 섹션의 뒤 순위부터, 섹션 크기에 비례). 운영 값은 `config.operating.yaml`에만 둔다.

**Tech Stack:** Python 3.12, pytest. 새 의존성 없음.

**Spec:** `docs/superpowers/specs/2026-12-25-curation-total-cap-design.md`

## Global Constraints

- `curation`이 꺼져 있거나 없으면 분류 지시문·주제 누락 점검 지시문·생성 결과가 이전과 같다(지시문은 글자까지).
- `run.yml`·`action.yml`은 바꾸지 않는다. 기본 `config.yaml`에는 `curation: {enabled: false, total_limit: 60}`만 더한다.
- 운영 값(`config.operating.yaml`): `curation: {enabled: true, total_limit: 60}`, `coverage_audit: {enabled: true, max_pool: 2000, max_additions: 5}`.
- 전문 블로그 글(블로그마다 1건)과 주제 누락 점검이 보탠 기사는 총량 상한에서 빼지 않는다. 총량에는 전문 블로그 글을 포함한다.
- 키를 쓰는 실행·발송·릴리스는 하지 않는다. 시험 명령: `python -m pytest tests -q --no-header -p no:cacheprovider`.
- 문서 동기화(CLAUDE.md): PRD·README·SETUP·CHANGELOG(v1.0.1)를 같은 작업에서 고친다.

## Review Focus

1. `curation`이 꺼짐·없음 → 규칙 8 문구와 주제 누락 점검 지시문이 이전과 글자까지 같다. (Task 2)
2. `total_limit`이 정수가 아니거나 음수 → 수집을 시작하기 전에 설정 오류로 끝난다. (Task 1, Task 3)
3. 총량을 넘는데 뺄 수 있는 기사가 모자람(보호 기사·섹션 최소 1건) → 뺄 수 있는 만큼만 빼고 예외 없이 끝난다. (Task 1)
4. 주제 누락 점검이 보탠 기사·전문 블로그 글은 빠지지 않고, 블로그 글을 포함한 최종 총량이 상한 이하다. (Task 3)
5. 운영 설정의 `coverage_audit` 덮어쓰기가 `enabled`·`max_pool`을 잃지 않는다(최상위 키는 통째로 바뀐다). (Task 3)

---

### Task 1: 총량 상한 함수

**Files:**
- Create: `src/curation.py`
- Test: `tests/test_curation.py`

**Interfaces:**
- Produces: `curation_options(config: dict) -> dict` — `{"enabled": bool, "total_limit": int}`. 꺼져 있으면 `total_limit`은 0. `total_limit`이 0 이상의 정수(또는 정수로 읽히는 값)가 아니면 `RuntimeError`(메시지에 `curation.total_limit` 포함).
- Produces: `trim_to_total(sections: dict[str, list[dict]], limit: int, protected: frozenset[int] | set[int] = frozenset()) -> list[tuple[str, dict]]` — `sections`를 고쳐 총 기사 수를 `limit` 이하로 줄이고 뺀 `(섹션 키, 기사)`를 돌려준다. `protected`는 빼지 않을 기사의 `id()`.

- [ ] **Step 1: 실패하는 시험 작성** — `tests/test_curation.py`

```python
def _sections(**sizes):  # {"a": 3} → {"a": [{"title": "a0"}, {"title": "a1"}, {"title": "a2"}]}
    return {k: [{"title": f"{k}{i}"} for i in range(n)] for k, n in sizes.items()}

def test_options_default_to_off():
    assert C.curation_options({}) == {"enabled": False, "total_limit": 0}
    assert C.curation_options({"curation": {"enabled": False, "total_limit": 60}}) == {"enabled": False, "total_limit": 0}
    assert C.curation_options({"curation": {"enabled": True, "total_limit": 60}}) == {"enabled": True, "total_limit": 60}
    assert C.curation_options({"curation": {"enabled": True}}) == {"enabled": True, "total_limit": 0}

@pytest.mark.parametrize("bad", [-1, "많이", 1.5, [60], True])
def test_bad_total_limit_is_a_config_error(bad):
    with pytest.raises(RuntimeError, match="curation.total_limit"):
        C.curation_options({"curation": {"enabled": True, "total_limit": bad}})

def test_nothing_is_removed_at_or_under_the_limit():      # 5건, limit 5 → [] , sections 그대로
def test_removes_from_the_end_of_each_section_in_proportion():
    s = _sections(a=10, b=6, c=4)                          # 20건 → 10건: a 5, b 3, c 2를 뒤에서
    removed = C.trim_to_total(s, 10)
    assert [len(s[k]) for k in "abc"] == [5, 3, 2]
    assert [a["title"] for a in s["a"]] == ["a0", "a1", "a2", "a3", "a4"]
    assert len(removed) == 10 and all(isinstance(k, str) for k, _ in removed)
def test_total_lands_exactly_on_the_limit_when_shares_do_not_divide_evenly():  # a=7,b=5,c=3 → limit 11: 합 11
def test_protected_articles_are_kept():                    # a 뒤 2건을 보호 → 그 앞에서 뺀다, 보호 기사는 남는다
def test_every_non_empty_section_keeps_one():              # a=1,b=1,c=10 → limit 3: a 1, b 1, c 1
def test_removes_what_it_can_when_the_limit_is_out_of_reach():  # 전부 보호 또는 섹션 수 > limit → 예외 없음, 뺀 것만 반환
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_curation.py -q` → Expected: FAIL (`src.curation` 없음)
- [ ] **Step 3: `src/curation.py` 구현** — 배분은 최대 잔여법: 섹션 몫 = 초과분 × 섹션 크기 ÷ 총량, 내림 후 남는 수를 소수부가 큰 순(같으면 큰 섹션 먼저)으로 1씩. 섹션별로 뺄 수 있는 수(보호 제외, 최소 1건 유지)를 넘는 몫은 여유가 남은 섹션(큰 섹션 먼저)으로 넘긴다. 각 섹션에서는 보호되지 않은 기사를 뒤에서부터 뺀다. `bool`은 정수로 받지 않는다.
- [ ] **Step 4: 통과 확인** — `python -m pytest tests/test_curation.py -q` → Expected: PASS
- [ ] **Step 5: Commit** — `엄선: 총량 상한 함수(curation_options, trim_to_total)`

### Task 2: 지시문 — 엄선 규칙과 주제 누락 점검의 중요도 조건

**Files:**
- Modify: `src/classify.py` (`_limits_rule`, `_system`, `_gemini_call`, `_classify_gemini`, `_classify_claude`)
- Modify: `src/coverage.py` (`_prompt`, `find_uncovered`)
- Test: `tests/test_curation_prompts.py`

**Interfaces:**
- Consumes: `curation_options` (Task 1)
- Produces: `classify._limits_rule(limits: dict, curation: dict | None = None) -> str`, `classify._system(limits: dict, curation: dict | None = None) -> str` — `curation`은 `curation_options`의 반환값. `None`이거나 꺼져 있으면 이전 문구.
- Produces: `coverage._prompt(sections, pool, recent_titles, curated: bool = False) -> str`

- [ ] **Step 1: 실패하는 시험 작성** — `tests/test_curation_prompts.py`

```python
OLD_RULE = ("섹션별 기사 수 상한은 없다. ...")   # 현재 _limits_rule({})의 반환값을 그대로 옮겨 적는다

def test_rule_is_unchanged_when_curation_is_off():
    assert K._limits_rule({}) == OLD_RULE
    assert K._limits_rule({}, {"enabled": False, "total_limit": 0}) == OLD_RULE
    assert K._limits_rule({"rulings": 3}) == '섹션별 최대 기사 수: {"rulings": 3}'

def test_curated_rule_states_the_standard_and_the_total():
    rule = K._limits_rule({}, {"enabled": True, "total_limit": 60})
    for phrase in ("주요 뉴스", "관심 뉴스", "같은 쟁점", "60건", "규칙 12", "규칙 2"):
        assert phrase in rule
    assert "모두 싣" not in rule

def test_curated_rule_without_a_total_names_no_number():   # total_limit 0 → "건을 넘기지" 문구 없음, 엄선 기준은 있음
def test_curated_rule_keeps_section_limits_when_both_are_set():  # '섹션별 최대 기사 수: {"rulings": 3}'도 들어 있다
def test_both_providers_send_the_curated_rule():           # 가짜 Claude 클라이언트의 system, 가짜 Gemini의 system_instruction에 "주요 뉴스"
def test_providers_send_the_old_rule_by_default():         # curation 키 없는 config → system에 OLD_RULE
def test_coverage_prompt_is_unchanged_when_curation_is_off():  # _prompt(s, p, r) == _prompt(s, p, r, False), "꼭 알아야" 없음
def test_coverage_prompt_asks_for_major_topics_only_when_curated():  # "꼭 알아야 할 주요 주제만" 있음
def test_find_uncovered_passes_the_setting():               # _ask를 가로채 받은 prompt에 문구 유무 확인(GEMINI_API_KEY는 가짜 값)
```

- [ ] **Step 2: 실패 확인** → Expected: FAIL (`_limits_rule`이 두 번째 인자를 받지 않음)
- [ ] **Step 3: 구현** — 엄선 문구는 설계 §4.2의 여섯 항목을 모두 담는다. 주제 누락 점검 문구는 설계 §4.3. 두 공급자 모두 `curation_options(config)`를 `_system`에 넘긴다.
- [ ] **Step 4: 통과 확인 + 전체 시험** → Expected: PASS
- [ ] **Step 5: Commit** — `엄선: 분류 규칙 8의 엄선 문구와 주제 누락 점검의 중요도 조건(curation 설정)`

### Task 3: 생성 흐름 연결, 설정, 문서

**Files:**
- Modify: `src/main.py` (`generate`)
- Modify: `config.yaml`, `config.operating.yaml`
- Modify: `tests/test_operating_config.py`
- Test: `tests/test_curation_generate.py`
- Modify: `PRD.md`, `README.md`, `SETUP.md`, `CHANGELOG.md`

**Interfaces:**
- Consumes: `curation_options`, `trim_to_total` (Task 1)

- [ ] **Step 1: 실패하는 시험 작성** — `tests/test_curation_generate.py`(가짜 단계로 `generate()`를 돌린다 — `tests/test_classify_notice.py`의 방식)

```python
def test_bad_total_limit_stops_before_collection():        # collect_all이 불리지 않고 RuntimeError(curation.total_limit)
def test_total_stays_within_the_limit_including_expert_posts():
    # 분류가 섹션 3곳에 10·6·4건, 전문 블로그 2곳, total_limit 12 → 발송본의 기사 링크 수 == 12, 블로그 글 2건 포함
def test_articles_added_by_the_coverage_audit_survive_the_trim():   # find_uncovered가 보탠 기사 제목이 발송본에 있다
def test_trimmed_articles_are_logged_and_traced():          # 로그 "총량 상한", trace.json에 stage "총량 상한 제외"
def test_no_trim_and_no_extra_trace_stage_without_curation():  # curation 없음 → 20건 그대로, trace에 그 stage 없음
```

`tests/test_operating_config.py`에 더한다:

```python
def test_operating_curation_values():
    op = _operating()
    assert op["curation"] == {"enabled": True, "total_limit": 60}
    assert op["coverage_audit"] == {**_default()["coverage_audit"], "max_additions": 5}

def test_default_config_leaves_curation_off():
    assert _default()["curation"] == {"enabled": False, "total_limit": 60}
```

- [ ] **Step 2: 실패 확인** → Expected: FAIL
- [ ] **Step 3: 구현** — `generate`: 필수 키 확인 옆에서 `curation_options(config)`를 불러 설정 오류를 먼저 낸다. 주제 누락 점검이 실제로 보탠 기사의 `id()`를 모은다. 보충 매체 추가 뒤 `posts = one_per_feed(chosen_posts, expert_posts)`를 먼저 구하고, `total_limit`이 있으면 `stages`에 `("총량 상한 제외", 현재 기사)`를 더한 뒤 `trim_to_total(sections, max(total_limit - len(posts), 0), protected)`를 부른다. 뺀 기사는 `총량 상한 N건 초과 — M건 제외`와 기사별 한 줄로 로그에 남긴다. 설정 두 파일을 Global Constraints대로 고친다.
- [ ] **Step 4: 통과 확인 + 전체 시험** → Expected: PASS
- [ ] **Step 5: 문서** — PRD(§3.4 섹션별 기사 수·주제 누락 점검, 파이프라인 그림, 모듈 표, 설정 키 표, 리스크, 마일스톤), README(기능·구조·설정표), SETUP(§6 분량 조절), CHANGELOG v1.0.1(새 선택 설정 `curation`, 기본 꺼짐).
- [ ] **Step 6: Commit** — `운영: 기사 엄선(주요·관심 뉴스, 총량 60건 상한), 문서 갱신`

## 마무리 확인

- `python -m pytest tests -q --no-header -p no:cacheprovider` → 전부 통과
- `python -m pyflakes src scripts tests` → 출력 없음
- `git diff --name-only origin/main -- .github/workflows/run.yml .github/actions/newsletter/action.yml` → `action.yml`만(앞 계획의 주석 한 줄), `run.yml` 없음
- `NEWSLETTER_CONFIG_OVERRIDE=config.operating.yaml python -m src.main paths` → `operating_keys`에 `curation`·`coverage_audit` 포함
