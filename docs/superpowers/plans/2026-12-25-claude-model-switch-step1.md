# Claude 모델 전환 1단계(측정 조건 추가) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `model-eval`에 측정 묶음 `claude`를 더해, 운영과 같은 후보로 Gemini 4 Neon·Claude Opus 5.6(high)·Claude Sonnet 5.6(high)의 3단계 분류를 Claude 크레딧 $20 안에서 한 번에 비교한다.

**Architecture:** `scripts/eval_models.py`의 묶음 선택을 모듈 최상위 분기에서 `select_set()`으로 옮기고, 새 묶음은 2단계(hydrogen) 1회·2단계 심사 생략·운영과 같은 입력 구성으로 돈다. 심사 호출은 후보 목록까지를 캐시 앞부분으로 두고, 같은 앞부분을 쓰는 호출 중 하나를 먼저 보낸 뒤 나머지를 보낸다. `src/classify.py`의 Claude 경로는 `end_turn`이 아닌 응답을 오류로 처리한다. 매일 발송 경로(`src/main.py`)는 건드리지 않는다.

**Tech Stack:** Python 3.12, `anthropic>=2.17,<3`(스트리밍 `client.messages.stream`), `google-genai`, pytest 8~9, GitHub Actions(`workflow_dispatch`).

**Spec:** `docs/superpowers/specs/2026-12-25-claude-model-switch-design.md`

## Global Constraints

- 매일 발송 경로(`src/main.py generate`)의 결과가 달라지면 안 된다. `src/main.py`는 수정하지 않는다.
- 측정은 발송·커밋을 하지 않는다. 산출물은 `out/eval/`에만 쓴다.
- 한 조건이 다른 모델로 대체된 채 채점되면 안 된다. `classify_fallback=False` 유지, 서버 측 `fallbacks` 미사용.
- 키를 저장소·로그에 넣지 않는다. 키를 쓰는 실행은 PR·푸시로 돌리지 않는다(`model-eval`은 `workflow_dispatch` 전용 유지).
- 기존 묶음(`confirm`·`stage2`·`full`)의 조건과 흐름은 바꾸지 않는다.
- 모델 ID는 `claude-opus-5-6`·`claude-sonnet-5-6`·`claude-fable-5-2`를 그대로 쓴다(날짜 접미사 없음). 단가(100만 토큰당 입력/출력): Opus 5.6 `4.0/20.0`, Sonnet 5.6 `2.0/10.0`.
- Opus 5.6·Sonnet 5.6 조건: `classify_thinking: "adaptive"`, `classify_effort: "high"`, `classify_max_tokens: 64000`.
- 캐시: 쓰기 1.25배, 읽기 배율 Fable 5.2 `0.025`, Opus·Sonnet 5.5/5.6 `0.05`, 그 밖 `0.1`.
- 실제 API 호출 시험은 하지 않는다. 단위 시험은 키 없이 돈다(`python -m pytest tests`).
- 문서 동기화: `PRD.md`·`SETUP.md`·`CHANGELOG.md`를 같은 작업에서 고친다(CLAUDE.md).

## Review Focus

1. 한 조건의 실행이 전부 실패 → 심사 비용을 쓰지 않고 중단. 일부만 실패 → 성공분만 채점하고 계속. (Task 4 `abort_reasons`)
2. 2단계(hydrogen) 실패 → 걸러지지 않은 후보가 3단계에 들어가지 않게 중단. (Task 4 `stage3_inputs`)
3. 심사 호출 한 건 실패·거부·출력 잘림 → 보고서는 나오고 그 실행만 채점 없음. 먼저 보낸 호출이 실패해도 나머지가 멈추지 않음. (Task 3 `run_judges`, `judge_verdict`)
4. `EVAL_SET`이 비었거나 모르는 값 → 이전처럼 전체 조건. (Task 2 `select_set`)
5. 조건에 쓰인 모델의 단가가 표에 없음 → 비용이 조용히 0으로 나오지 않게 시험으로 막음. (Task 2)

---

### Task 1: Claude 분류 경로 — 완결되지 않은 응답을 오류로

**Files:**
- Modify: `src/classify.py` (`_classify_claude`의 응답 처리부)
- Modify: `CHANGELOG.md` (`## v1.0.1 (아직 릴리스하지 않음)` 항목 추가)
- Test: `tests/test_classify_claude.py` (새 파일)

**Interfaces:**
- Produces: `_classify_claude(...)`가 `stop_reason != "end_turn"`이면 `RuntimeError`(메시지에 stop_reason 포함)를 낸다. `stats["stop_reason"]`은 예외 전에 채워진다. JSON은 마지막 텍스트 블록에서 읽는다.

- [ ] **Step 1: 실패하는 시험 작성** — `K._create`를 가짜 응답(`SimpleNamespace(stop_reason, content, usage)`)으로, `K.anthropic.Anthropic`을 빈 객체로 바꿔 `K._classify_claude(cands, cfg, stats)`를 부른다. `cfg = {"model": "claude-opus-5-6", "classify_thinking": "adaptive", "classify_effort": "high"}`.

```python
def test_schema_failure_is_an_error():      # stop_reason="schema_enforcement_failed", 본문은 파싱되는 JSON
    with pytest.raises(RuntimeError, match="schema_enforcement_failed"): ...
    assert stats["stop_reason"] == "schema_enforcement_failed"
def test_truncated_output_is_an_error():    # stop_reason="max_tokens"
    with pytest.raises(RuntimeError, match="max_tokens"): ...
def test_refusal_message_is_kept():         # stop_reason="refusal" → match="refusal"
def test_json_is_read_from_last_text_block():  # content=[text("참고"), text(JSON)], end_turn
    sections, summary = ...
    assert sections[K.SECTION_KEYS[0]] == [cands[0]] and summary == "요약"
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_classify_claude.py -q` → schema·max_tokens·last-block 시험 FAIL.
- [ ] **Step 3: 구현** — `refusal` 검사 바로 뒤에 `end_turn`이 아닌 응답을 `RuntimeError("분류 응답이 완결되지 않았습니다 (stop_reason=…, 토큰 in=… out=…)")`로 처리, `text_blocks[0]` → `text_blocks[-1]`.
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS, `python -m pytest tests -q` 전체 PASS.
- [ ] **Step 5: CHANGELOG** — `## v1.0.0` 위에 `## v1.0.1 (아직 릴리스하지 않음)`과 한 줄: 분류를 Claude로 돌릴 때 응답이 형식에 맞지 않거나 중간에 끊기면 그 결과를 쓰지 않고 오류로 끝난다.
- [ ] **Step 6: Commit** — `git add src/classify.py tests/test_classify_claude.py CHANGELOG.md`

### Task 2: 측정 묶음 선택·새 조건·단가

**Files:**
- Modify: `scripts/eval_models.py` (상단 상수·묶음 분기·`cost`)
- Test: `tests/test_eval_models.py` (새 파일)

**Interfaces:**
- Produces:
  - `ALL_STAGE2: dict`, `ALL_STAGE3: dict` — 전체 조건표(`ALL_STAGE3`에 `O56-high`·`S56-high` 추가, `input: "G"`).
  - `@dataclass(frozen=True) class EvalSet: stage2: dict; stage3: dict; e2e: bool = False; judge_stage2: bool = True; stage2_once: bool = False; prod_input: bool = False`
  - `select_set(name: str | None) -> EvalSet` — `"confirm"`·`"stage2"`는 지금과 같은 조건, `"claude"`는 `stage2={"G-hydrogen"}`, `stage3={GN-medium, O56-high, S56-high}`(모두 `input: "H"`), `judge_stage2=False, stage2_once=True, prod_input=True`. 그 밖(None·""·"full"·모르는 값)은 전체.
  - 모듈 전역 `SET = select_set(os.environ.get("EVAL_SET"))`, `STAGE2 = SET.stage2`, `STAGE3 = SET.stage3`, `E2E = SET.e2e`(기존 이름 유지).
  - `S2_FOR_INPUT = {"G": "G-flash", "H": "G-hydrogen"}`
  - `CACHE_READ: dict[str, float]`, `cost(model: str, inp: int, out: int, cache_write: int = 0, cache_read: int = 0) -> float`

- [ ] **Step 1: 실패하는 시험 작성**

```python
def test_claude_set():
    s = E.select_set("claude")
    assert list(s.stage2) == ["G-hydrogen"]
    assert list(s.stage3) == ["GN-medium", "O56-high", "S56-high"]
    assert {v["input"] for v in s.stage3.values()} == {"H"}
    assert (s.judge_stage2, s.stage2_once, s.prod_input, s.e2e) == (False, True, True, False)
    assert s.stage3["O56-high"]["model"] == "claude-opus-5-6" and s.stage3["S56-high"]["model"] == "claude-sonnet-5-6"
    for n in ("O56-high", "S56-high"):
        assert (s.stage3[n]["classify_thinking"], s.stage3[n]["classify_effort"], s.stage3[n]["classify_max_tokens"]) == ("adaptive", "high", 64000)
def test_existing_sets_keep_their_conditions():
    assert list(E.select_set("confirm").stage3) == ["GN-medium", "raw-GN-medium", "raw-O-medium"]
    assert list(E.select_set("confirm").stage2) == ["G-flash"]
    s = E.select_set("stage2"); assert s.e2e and list(s.stage3) == ["GN-after-flash", "GN-after-hydrogen"] and list(s.stage2) == ["G-flash", "G-hydrogen"]
    for s in (E.select_set("confirm"), E.select_set("stage2")): assert s.judge_stage2 and not s.stage2_once and not s.prod_input
@pytest.mark.parametrize("name", [None, "", "full", "없는묶음"])
def test_unknown_set_means_all_conditions(name):
    s = E.select_set(name); assert s.stage3 == E.ALL_STAGE3 and s.stage2 == E.ALL_STAGE2 and not s.prod_input
def test_every_condition_model_has_a_price():   # ALL_STAGE2·ALL_STAGE3의 model/gemini_model/gemini_classify_model 전부 PRICES에 있음
def test_new_model_prices():
    assert E.PRICES["claude-opus-5-6"] == (4.0, 20.0) and E.PRICES["claude-sonnet-5-6"] == (2.0, 10.0)
def test_cost_counts_cache_tokens():
    assert E.cost("claude-fable-5-2", 1000, 1000, cache_write=1_000_000, cache_read=1_000_000) == 10.248
    assert E.cost("claude-opus-5-6", 1_000_000, 100_000) == 6.0
def test_claude_conditions_set_thinking_explicitly():  # 5.6 모델을 쓰는 모든 조건은 adaptive + effort 지정
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_eval_models.py -q` → `select_set` 없음으로 FAIL.
- [ ] **Step 3: 구현** — 위 Interfaces대로. 기존 모듈 최상위 `if os.environ.get("EVAL_SET") == …` 분기는 `select_set` 안으로 옮긴다.
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS.
- [ ] **Step 5: Commit**

### Task 3: 심사 — 캐시 앞부분, 먼저 보내기, 실패 허용

**Files:**
- Modify: `scripts/eval_models.py` (`_judge_call`, `judge_stage3`, `judge_stage2`, 새 `judge_request`·`judge_verdict`·`run_judges`)
- Test: `tests/test_eval_models.py`

**Interfaces:**
- Consumes: Task 2의 `cost(..., cache_write, cache_read)`.
- Produces:
  - `judge_request(system: str, shared: str, tail: str, schema: dict) -> dict` — `client.messages.stream(**…)`에 넘길 인자. 사용자 메시지는 텍스트 블록 2개: `shared`(`cache_control={"type": "ephemeral"}`), `tail`(표시 없음).
  - `judge_verdict(msg) -> dict` — `stop_reason == "end_turn"`이면 마지막 텍스트 블록의 JSON, 아니면 `{}`.
  - `_judge_call(system, shared, tail, schema, started: threading.Event | None = None) -> tuple[dict, dict]` — 스트림 이벤트를 돌며 첫 `content_block_start`에서 `started.set()`. meta에 `cache_write_tokens`·`cache_read_tokens` 추가.
  - `judge_stage3(cands, sections_ids, summary, limits, today, started=None)`, `judge_stage2(cands, groups, stale, today, started=None)` — `shared = "오늘 날짜(KST): …\n\n후보 기사 목록:\n<JSON>"`, `tail`은 그 뒤 전부.
  - `run_judges(jobs: list[tuple[str, Callable[[threading.Event | None], T]]], workers: int = 8) -> list[T]` — 결과는 `jobs` 순서. 키가 같은 묶음마다 첫 작업을 `started`와 함께 먼저 시작하고, `started`가 서거나 첫 작업이 끝나면 나머지를 시작한다.

- [ ] **Step 1: 실패하는 시험 작성**

```python
def test_judge_request_caches_only_the_shared_block():
    a = E.judge_request("sys", "후보", "결과A", {"type": "object"}); b = E.judge_request("sys", "후보", "결과B", {"type": "object"})
    ca, cb = a["messages"][0]["content"], b["messages"][0]["content"]
    assert ca[0] == cb[0] == {"type": "text", "text": "후보", "cache_control": {"type": "ephemeral"}}
    assert ca[1] == {"type": "text", "text": "결과A"} and "cache_control" not in cb[1]
    assert {k: v for k, v in a.items() if k != "messages"} == {k: v for k, v in b.items() if k != "messages"}
    assert a["thinking"] == {"type": "adaptive"} and a["output_config"]["format"]["type"] == "json_schema"
def test_judge_stage3_shared_prefix_is_identical_across_results():  # _judge_call을 가로채 shared 인자를 모은다: 편집 결과가 달라도 shared 동일, tail 상이
def test_judge_verdict_reads_last_text_block_only_on_end_turn():
    # end_turn + [text("메모"), text('{"a": 1}')] → {"a": 1}; refusal·max_tokens·schema_enforcement_failed → {}
def test_run_judges_sends_one_first_then_the_rest():
    # 같은 키 3건: 첫 작업이 started.set() 하기 전에는 나머지가 시작하지 않는다(시작 순서 기록), 결과는 jobs 순서
def test_run_judges_does_not_hang_when_first_job_never_signals():
    # 첫 작업이 started를 건드리지 않고 반환(또는 예외를 삼킨 결과 반환)해도 나머지가 실행된다 — 5초 안에 끝남
def test_run_judges_groups_by_key():  # 키 2종: 각 묶음에서 1건씩 먼저 시작
```

- [ ] **Step 2: 실패 확인** — `python -m pytest tests/test_eval_models.py -q -k "judge"` FAIL.
- [ ] **Step 3: 구현** — `run_judges`는 묶음마다 스레드풀(`max_workers=min(len, workers)`)을 쓰고, 첫 작업을 `try/finally: started.set()`으로 감싼다.
- [ ] **Step 4: 통과 확인** — PASS.
- [ ] **Step 5: Commit**

### Task 4: 실행 흐름 — 운영과 같은 입력, 사전 점검, 중단 규칙, 보고서

**Files:**
- Modify: `scripts/eval_models.py` (`main`, `run_stage3`, `preflight_gemini` → `preflight`, 새 `stage2_input`·`stage3_inputs`·`abort_reasons`·`error_sum`)
- Test: `tests/test_eval_models.py`

**Interfaces:**
- Consumes: Task 2 `SET`·`S2_FOR_INPUT`, Task 3 `run_judges`·`judge_stage3(…, started)`.
- Produces:
  - `stage2_input(config: dict, now: datetime, prod: bool) -> tuple[list[dict], list[str] | None]` — `prod=False`: `collect_all → dedupe → resolve_links`, 두 번째 값 `None`(지금과 같음). `prod=True`: `collect_all → expand_dynamic(실패 시 경고 후 계속) → 보충 매체(config["fallback_media"]["sources"]) 제외 → dedupe → resolve_links → filter_previously_sent(pre2, ARCHIVE_DIR, "<오늘>.md", history_dedupe_days 기본 7) → filter_resolved_freshness(pre2, lookback_hours 기본 24, drop_unverified=freshness_drop_unverified 기본 True, defer_unresolved=True, now=now)`, 두 번째 값 `_recent_titles("<오늘>.md", history_context_days 기본 2)`. `ARCHIVE_DIR`·`_recent_titles`는 `src.main`에서 가져온다.
  - `stage3_inputs(s2: list[dict], pre2: list[dict], stage3: dict) -> dict[str, list[dict]]` — 조건이 쓰는 입력 종류만 담는다(`"raw"`=pre2, `"G"`/`"H"`=해당 2단계 1회차 `kept_articles`). 필요한 2단계 1회차에 `stats["error"]`가 있으면 `RuntimeError("2단계 <조건> #1 실패 — …")`.
  - `abort_reasons(s3: list[dict], names) -> list[str]` — 대체된 실행(`stats["fallback_from"]`)이 있거나 성공(`"selected"`) 실행이 하나도 없는 조건이 있으면 사유 줄 목록, 아니면 `[]`.
  - `error_sum(verdicts: list[dict]) -> float | None` — 실행별(중복 쌍+과거+무관+섹션오류+중요누락) 건수 합의 평균.
  - `preflight(config: dict) -> None` — `STAGE3`에 나오는 (공급자, 모델)마다 그 모델을 쓰는 첫 조건의 설정으로 3건짜리 입력을 한 번 분류. 실패하면 `SystemExit("사전 점검 실패(<모델>) — 측정 중단: …")`.
  - `run_stage3(name, cands, config, rep, recent=None)` — `classify(cands, cfg, stats, recent_titles=recent)`.
  - 보고서: 3단계 행에 `error_sum`, `overlap_vs_ref`(기준 = `GN-medium`, 없으면 `S-off`)·`report["ref"]`, `report["judge_cache_read_tokens"]`·`report["judge_cache_write_tokens"]`, `report["stage3_inputs"]`(종류별 건수), `report["failed_runs"]`. `report.md` 표에 `판정오류합` 열, 머리말에 캐시 읽기 토큰과 실패 실행 수.

- [ ] **Step 1: 실패하는 시험 작성**

```python
def test_stage2_input_follows_production_order(monkeypatch):
    # 각 함수를 기록기로 바꾼다. 호출 순서 == ["collect","dynamic","dedupe","resolve","sent","fresh","recent"]
    # dedupe가 받은 기사에 보충 매체(국방일보) 기사가 없다. fresh는 defer_unresolved=True로 불린다. 반환 (후보, 제목 목록)
def test_stage2_input_survives_dynamic_search_failure(monkeypatch):  # expand_dynamic이 예외 → 나머지 순서대로 진행
def test_stage2_input_without_prod_is_unchanged(monkeypatch):        # 순서 == ["collect","dedupe","resolve"], 제목 None
def test_stage3_inputs_uses_hydrogen_output():
    s2 = [{"cond": "G-hydrogen", "rep": 1, "stats": {}, "kept_articles": ["a"]}]
    assert E.stage3_inputs(s2, ["p"], {"x": {"input": "H"}}) == {"H": ["a"]}
def test_stage3_inputs_refuses_failed_stage2():
    s2 = [{"cond": "G-hydrogen", "rep": 1, "stats": {"error": "토큰 0"}, "kept_articles": ["p"]}]
    with pytest.raises(RuntimeError, match="G-hydrogen"): E.stage3_inputs(s2, ["p"], {"x": {"input": "H"}})
def test_abort_only_when_a_condition_has_no_successful_run():
    ok = {"cond": "A", "rep": 1, "selected": [], "stats": {}}; bad = {"cond": "A", "rep": 2, "error": "거부", "stats": {}}
    assert E.abort_reasons([ok, bad], ["A"]) == []
    assert E.abort_reasons([bad, {**bad, "rep": 3}], ["A"]) != []
    assert E.abort_reasons([ok, {"cond": "B", "rep": 1, "selected": [], "stats": {"fallback_from": "gemini", "fallback_reason": "x"}}], ["A", "B"]) != []
def test_error_sum_is_mean_of_per_run_totals():
    v = lambda d, s, i, m, o: {"residual_duplicate_pairs": [[0, 1]] * d, "stale_selected_ids": [0] * s, "irrelevant_selected_ids": [0] * i, "misplaced": [{}] * m, "important_omitted_ids": [0] * o}
    assert E.error_sum([v(1, 0, 0, 0, 1), v(0, 1, 1, 1, 1)]) == 3.0 and E.error_sum([]) is None
def test_preflight_calls_each_model_once(monkeypatch):   # claude 묶음: classify가 gemini-4-neon·claude-opus-5-6·claude-sonnet-5-6로 한 번씩, classify_fallback False
def test_preflight_stops_before_collection_on_failure(monkeypatch):  # classify 예외 → SystemExit, 메시지에 모델명
```

- [ ] **Step 2: 실패 확인** — FAIL.
- [ ] **Step 3: 구현** — `main()` 순서: 키 확인 → 설정(`classify_fallback=False`) → `preflight` → `stage2_input(config, now, SET.prod_input)` → 2단계(`SET.stage2_once`면 1회) → `stage3_inputs`(실패 시 `aborted.txt` 쓰고 중단) → 3단계(`recent` 전달) → `abort_reasons`(있으면 `aborted.txt` 쓰고 중단, 없으면 실패 실행은 경고만) → `run_judges`(3단계는 성공 실행만, 키=심사 기준 후보 목록; 2단계는 `SET.judge_stage2`일 때만; 심사 예외는 그 실행의 `judge={}`, `judge_meta={"error": …}`) → 조판본·보고서.
- [ ] **Step 4: 통과 확인** — `python -m pytest tests -q` 전체 PASS. `python -c "import scripts.eval_models"`가 `EVAL_SET=claude`·`EVAL_SET=`·미설정에서 모두 오류 없이 끝난다.
- [ ] **Step 5: Commit**

### Task 5: 워크플로와 문서

**Files:**
- Modify: `.github/workflows/model-eval.yml` (`eval_set` 선택지 `claude` 추가·기본값, 설명)
- Modify: `PRD.md` (§4 모델 비교 실측), `SETUP.md` (측정 안내 문단), `README.md`(사실과 달라진 줄이 있을 때만)

- [ ] **Step 1: 워크플로** — `options: [claude, confirm, stage2, full]`, `default: "claude"`, 설명에 `claude=현행 Neon 대 Opus 5.6·Sonnet 5.6`. 트리거는 `workflow_dispatch`만 그대로.
- [ ] **Step 2: PRD** — 새 묶음(조건·입력 구성·2단계 1회·심사 캐시), 측정 보호 변경(사전 점검이 Claude 조건도 포함, 중단 규칙), 판정 기준(스펙 §6.6), 워크플로 기본값, 1회 비용(스펙 §7), 한계(심사 편향·입력 구성 이중 관리).
- [ ] **Step 3: SETUP** — 비용 안내를 묶음별로(`claude` 약 $12~16 Claude + 약 $3 Gemini), 일부 실행 실패 시 보고서에 실패 수가 남는다는 점.
- [ ] **Step 4: 확인** — `python -m pytest tests -q` PASS. `python -c "import yaml; yaml.safe_load(open('.github/workflows/model-eval.yml'))"` 오류 없음.
- [ ] **Step 5: Commit, push, 초안 PR**
