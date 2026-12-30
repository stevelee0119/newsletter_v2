"""오케스트레이션 진입점.

사용법:
    python -m src.main generate   # 수집 -> 중복제거 -> 분류 -> 조판, 파일 산출
    python -m src.main send       # 생성된 산출물을 즉시 발송
    python -m src.main run        # generate + send (로컬 테스트용)
    python -m src.main paths      # 설정·발송본·산출물 위치를 JSON 한 줄로 출력 (파일 생성 없음)

환경변수 NEWSLETTER_DATA_DIR을 지정하면 newsletters/·out/을 그 폴더에 두고, 그 폴더의 config.yaml(선택)에
적힌 최상위 키만 기본 설정 위에 덮어쓴다(src/settings.py). 지정하지 않으면 이 저장소 폴더를 쓴다.

generate 산출물:
    newsletters/YYYY-MM-DD.md  — 저장소 커밋 대상(아카이브)
    out/newsletter.txt         — 텔레그램 발송용 전문
당일 newsletters 파일이 이미 존재하면(이미 발송됨) 아무것도 생성하지 않고,
send는 out/ 산출물이 없으면 no-op으로 종료한다(생성을 건너뛴 실행이 같은 호를 다시 보내지 않게).
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .classify import classify, missing_classify_key
from .coverage import audit_pool, fill_from_fallback_media, find_uncovered
from .curation import curation_options, trim_to_total
from .collect import collect_all, filter_previously_sent, filter_resolved_freshness, resolve_links
from .dedupe import dedupe, final_duplicate_check, gemini_content_dedupe
from .dynamic import expand as expand_dynamic
from .deliver import send_telegram
from .expert_feeds import fetch_expert_posts, one_per_feed
from .format_newsletter import format_newsletter
from .rest_days import is_rest_day, rest_dates, rest_weekdays, skipped_days
from .schedules import fetch_schedules
from .settings import load_config, read_operating, read_override, resolve_paths

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("main")

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
# 설정·발송본·산출물 위치 — NEWSLETTER_DATA_DIR을 지정하지 않으면 이 저장소 폴더(이전과 동일)
PATHS = resolve_paths(ROOT)
OUT_DIR = PATHS.out_dir
ARCHIVE_DIR = PATHS.archive_dir


def _load_config() -> dict:
    return load_config(PATHS)


def _now() -> datetime:
    return datetime.now(KST)


def _archive_path(now: datetime) -> Path:
    return ARCHIVE_DIR / f"{now.strftime('%Y-%m-%d')}.md"


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in ("1", "true", "yes")


# 기사 줄이 아닌 '• ' 줄: 일정·고정 링크('• 라벨 : 링크'·'• 라벨 : 확인 못 함'), 안내문('• (…'),
# 그리고 조간 1면 톱('• 신문명 | 제목') — 이 섹션은 2026-12-25에 없앴지만 그 전 발송본에는 남아 있다.
_NON_ARTICLE_LINE = re.compile(r" : (?:https?://\S+|확인 못 함)\s*$|^• [^\s|]+ \| |^• \(")


def _recent_titles(today_name: str, days: int) -> list[str]:
    """최근 days일(달력 기준, 당일 파일 제외) 발송본의 기사 제목 — 3단계 분류의 재보도 판단용(규칙 5).

    생성이 며칠 빠져도 더 오래된 호를 끌어오지 않도록 파일 개수가 아니라 날짜로 거른다. 제목에 ' : '나 '|'가
    들어간 기사도 남기도록 일정 줄과 예전 발송본의 1면 톱 줄은 형식으로 가려낸다(Sourcery PR #10 지적).
    """
    if days <= 0 or not ARCHIVE_DIR.exists():
        return []
    try:
        today = datetime.strptime(Path(today_name).stem, "%Y-%m-%d").date()
    except ValueError:
        return []
    start = today - timedelta(days=days)
    files = []
    for p in ARCHIVE_DIR.glob("*.md"):
        try:
            d = datetime.strptime(p.stem, "%Y-%m-%d").date()
        except ValueError:
            continue
        if start <= d < today:
            files.append(p)
    titles = []
    for p in sorted(files):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("• ") and not _NON_ARTICLE_LINE.search(line):
                titles.append(line[2:].strip())
    return titles


def _write_trace(stages: list[tuple[str, list[dict]]]) -> None:
    """기사별 최종 도달 단계를 out/trace.json에 남긴다 — 수작업본과 대조할 때 누락 단계를 바로 찾기 위함.

    stages는 파이프라인 순서의 (단계 이름, 그 단계에 있던 기사)이며, 뒤 단계가 앞 단계를 덮어쓴다.
    """
    reached: dict[int, tuple[str, dict]] = {}
    for name, arts in stages:
        for a in arts:
            reached[id(a)] = (name, a)
    rows = [
        {"stage": name, "category": a.get("category"), "coverage": a.get("coverage"), "source": a.get("source"),
         "title": a["title"], "link": a["link"], "published": a.get("published")}
        for name, a in reached.values()
    ]
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "trace.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


def fallback_annotation(stats: dict) -> str | None:
    """분류 모델이 대체됐으면 GitHub Actions 실행 페이지에 경고로 뜨는 명령 한 줄, 아니면 None.

    메시지의 %·줄바꿈은 Actions 명령 규칙대로 바꿔 한 줄을 유지한다(사유에는 API 오류 본문이 그대로 들어온다).
    """
    origin = stats.get("fallback_from")
    if not origin:
        return None
    message = f"{origin} 실패로 {stats.get('model') or '다른 모델'}로 대체 — {stats.get('fallback_reason') or '사유 미상'}"
    message = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::warning title=분류 모델 대체::{message}"


def _report_classification(stats: dict) -> None:
    """분류에 실제로 쓴 모델을 로그에 남기고, 대체됐으면 경고로 드러낸다(조용히 다른 모델로 계속 돌지 않게)."""
    log.info("3단계 분류 모델: %s (%s%s)", stats.get("model"), stats.get("provider"),
             f", 보낸 횟수 {stats['attempts']}" if stats.get("attempts") else "")
    notice = fallback_annotation(stats)
    if notice is None:
        return
    log.warning("분류 모델 대체: %s 실패로 %s 사용 — %s", stats.get("fallback_from"), stats.get("model"),
                stats.get("fallback_reason"))
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(notice, flush=True)


def generate(force: bool = False) -> bool:
    """뉴스레터 생성. 이미 당일분이 있고 force=False이면 스킵. 쉬는 요일이면 force여도 스킵."""
    now = _now()
    archive = _archive_path(now)
    if PATHS.data_dir != PATHS.root:
        log.info("데이터 폴더: %s (설정 덮어쓰기: %s)", PATHS.data_dir,
                 ", ".join(sorted(map(str, read_override(PATHS)))) or "없음")
    if PATHS.operating_config:
        log.info("운영 설정 덮어쓰기: %s (%s)", PATHS.operating_config.name,
                 ", ".join(sorted(map(str, read_operating(PATHS)))) or "없음")
    # 환경변수 FORCE_GENERATE=true이거나 매개변수 force=True이면 강제 재생성 허용
    is_forced = force or _env_flag("FORCE_GENERATE")
    if archive.exists() and not is_forced:
        log.info("당일 뉴스레터가 이미 존재합니다 (%s) — 생성 스킵 (강제 생성은 FORCE_GENERATE=true 또는 --force)", archive.name)
        return False
    if archive.exists() and is_forced:
        log.info("당일 뉴스레터가 이미 존재하지만 강제 옵션으로 재생성합니다 (%s)", archive.name)

    config = _load_config()
    # 쉬는 요일(rest_weekdays)과 쉬는 날짜(rest_dates)에는 만들지 않는다. 매일 들어오는 수동 실행도 force
    # 기본값이 true이므로 force로는 넘기지 않고, 쉬는 날에 굳이 내려는 실행만 RUN_ON_REST_DAY로 따로 밝힌다.
    rest = rest_weekdays(config)
    rest_on = rest_dates(config)
    if is_rest_day(now.date(), rest, rest_on) and not _env_flag("RUN_ON_REST_DAY"):
        log.info("오늘(%s)은 쉬는 날입니다 — 생성·발송하지 않습니다. 쉰 날의 기사는 다음 발행일 호에 함께 싣습니다 "
                 "(쉬는 날에도 내려면 RUN_ON_REST_DAY=true)", now.strftime("%Y-%m-%d"))
        return False
    # 분류에 꼭 필요한 키가 없으면 수 분 걸리는 수집을 시작하기 전에 멈춘다(어차피 분류에서 실패한다)
    missing = missing_classify_key(config)
    if missing:
        raise RuntimeError(
            f"{missing}가 없습니다 — 수집을 시작하지 않고 중단합니다. 저장소 Settings → Secrets and variables → "
            "Actions에 이 이름으로 등록했는지, 불러 쓰는 경우 실행 파일의 secrets:에서 넘겼는지 확인하세요"
        )
    curation = curation_options(config)  # 기사 엄선 설정 — 값이 잘못됐으면 여기서(수집 전에) 설정 오류로 끝난다

    # 쉬어서 내지 않은 날이 바로 앞에 있으면 그 몫까지 싣는다: 수집 범위를 하루씩 늘린다(토·일을 쉰 월요일 = 72시간).
    # 이 값 하나를 수집·발행일 재검증·분류 지시문이 함께 따른다. 일정 검색만 원래 범위를 쓴다(오늘 날짜 기사만 찾는다).
    base_lookback = config.get("lookback_hours", 24)
    skipped = skipped_days(now.date(), rest, lambda day: (ARCHIVE_DIR / f"{day.isoformat()}.md").exists(), rest_on)
    if skipped:
        config["lookback_hours"] = base_lookback + 24 * skipped
        log.info("쉬어서 내지 않은 %d일(%s ~ %s) 몫까지 싣습니다 — 수집 범위 %s시간 → %s시간",
                 skipped, (now.date() - timedelta(days=skipped)).isoformat(),
                 (now.date() - timedelta(days=1)).isoformat(), base_lookback, config["lookback_hours"])
    # 수집 기간은 실행 시각에서 거꾸로 센다. 첫 월요일 호처럼 범위가 달라지는 날을 로그로 확인할 수 있게 남긴다.
    lookback = config.get("lookback_hours", 24)
    starts = (now - timedelta(hours=lookback)).strftime("%Y-%m-%d %H:%M")
    log.info("수집 기간: %s ~ %s (KST, %g시간)", starts, now.strftime("%Y-%m-%d %H:%M"), lookback)
    if is_rest_day(now.date(), rest, rest_on):  # RUN_ON_REST_DAY로 연 실행만 여기까지 온다
        log.warning("쉬는 날 수동 발행 — 이 호는 %s부터 다룹니다. 그 앞에서 마지막 발행일 호 뒤에 나온 기사는 이 호에도 "
                    "다음 발행일 호에도 실리지 않습니다(평소 발행 시각보다 늦게 돌린 만큼 비는 구간이 생깁니다)", starts)

    articles = collect_all(config)
    if not articles:
        raise RuntimeError("수집된 기사가 없습니다 — RSS 접근을 확인하세요")
    # 2차 동적 검색: 많이 보도된 사건의 핵심어로 한 번 더 검색(설정 키워드 밖 관련 기사 보강, 실패해도 계속)
    try:
        articles = articles + expand_dynamic(articles, config)
    except Exception as e:
        log.warning("2차 동적 검색 실패(건너뜀): %s", e)

    # 보충 매체(국방일보)는 따로 떼어 둔다 — 같은 사건의 대표가 되거나 자리를 차지하지 않게 하고, 끝에 모자랄 때만 쓴다
    fallback_sources = set((config.get("fallback_media") or {}).get("sources") or [])
    fallback_articles = [a for a in articles if a["source"] in fallback_sources]
    articles = [a for a in articles if a["source"] not in fallback_sources]

    over_limit: list[dict] = []
    merged: list[dict] = []
    candidates = dedupe(articles, config, over_limit, merged)
    log.info("원문 링크 복원 및 본문 수집 중 (%d건)", len(candidates))
    resolve_links(candidates)
    try:
        candidates += fetch_expert_posts(config, now - timedelta(hours=config.get("lookback_hours", 24)))
    except Exception as e:  # 보조 출처 — 실패해도 계속
        log.warning("전문 블로그 수집 실패(건너뜀): %s", e)
    stages = [("1차 중복 병합", merged), ("후보 상한 초과", over_limit), ("발행일·기발송 제외", list(candidates))]

    # 원문 기준 신선도 1차 재검증 + 기발송 기사 제외 — LLM 분류 전에 과거 기사와 발행일 표기가
    # 아예 없는 매체 기사를 빼서 섹션 정원을 차지하지 못하게 한다. 원문 링크가 아직 복원되지
    # 않은 기사만 최종 재검증까지 판정을 미룬다(최종 링크 복원 재시도 기회 보장).
    lookback_hours = config.get("lookback_hours", 24)
    drop_unverified = bool(config.get("freshness_drop_unverified", True))
    candidates = filter_previously_sent(
        candidates, ARCHIVE_DIR, archive.name, int(config.get("history_dedupe_days", 7))
    )
    before = len(candidates)
    candidates = filter_resolved_freshness(
        candidates, lookback_hours, drop_unverified=drop_unverified, defer_unresolved=True, now=now
    )
    if len(candidates) != before:
        log.info("분류 전 발행일 재검증으로 %d건 제외 (%d -> %d)", before - len(candidates), before, len(candidates))
    expert_posts = [a for a in candidates if a.get("marker")]
    candidates = [a for a in candidates if not a.get("marker")]
    stages.append(("2단계 중복·과거 제외", candidates))
    candidates = gemini_content_dedupe(candidates, config) + expert_posts
    stages.append(("3단계 분류 탈락", candidates))
    # 쉰 날에는 발송본이 없다 — 그만큼 더 거슬러 올라가야 마지막 호들의 제목이 재보도 판단에 들어온다
    recent = _recent_titles(archive.name, int(config.get("history_context_days", 2)) + skipped)
    classify_stats: dict = {}
    sections = classify(candidates, config, stats=classify_stats, recent_titles=recent)
    _report_classification(classify_stats)

    selected = [a for arts in sections.values() for a in arts]
    log.info("최종 선정: %d건", len(selected))
    stages.append(("최종 점검 제외", selected))

    unresolved_selected = [a for a in selected if "news.google.com" in a["link"]]
    if unresolved_selected:
        log.info("최종 선정 기사 중 미복원 구글 링크 %d건 — 최종 복원 재시도", len(unresolved_selected))
        resolve_links(unresolved_selected, max_workers=2)

    total_before = sum(len(arts) for arts in sections.values())
    for key, arts in sections.items():
        sections[key] = filter_resolved_freshness(
            arts, lookback_hours, drop_unverified=drop_unverified, now=now
        )
    total_after = sum(len(arts) for arts in sections.values())
    if total_after != total_before:
        log.info("발행일 재검증으로 %d건 제외 (%d -> %d)", total_before - total_after, total_before, total_after)

    # 전문 블로그는 블로그마다 1건으로 맞추므로 아래 점검에서 떼어 두었다가 마지막에 붙인다
    chosen_posts = [a for arts in sections.values() for a in arts if a.get("marker")]
    sections = {key: [a for a in arts if not a.get("marker")] for key, arts in sections.items()}

    # 국방·특검 주제 누락 점검 — 보도 매체가 적어 앞에서 빠졌어도 새 주제면 보탠다(2026-12-22 사용자 지시)
    def verify(arts: list[dict]) -> list[dict]:
        resolve_links(arts)
        arts = filter_previously_sent(arts, ARCHIVE_DIR, archive.name, int(config.get("history_dedupe_days", 7)))
        return filter_resolved_freshness(arts, lookback_hours, drop_unverified=drop_unverified, now=now)

    audit_added: set[int] = set()  # 이 단계가 보탠 기사 — 총량 상한에서 빼지 않는다
    try:
        placed = {id(a) for arts in sections.values() for a in arts}
        unselected = [a for a in candidates if id(a) not in placed and not a.get("marker")]
        pool = audit_pool([*unselected, *over_limit, *merged], config)
        found = find_uncovered(sections, pool, config, recent)
        stages.append(("주제 점검 후 발행일·기발송 제외", [a for _, a in found]))
        ok = {id(a) for a in verify([a for _, a in found])}
        for key, a in found:
            if id(a) in ok:
                sections[key].append(a)
                audit_added.add(id(a))
    except Exception as e:  # 보강 단계 — 실패해도 기존 선정본으로 발송
        log.warning("국방·특검 주제 누락 점검 실패(건너뜀): %s", e)

    # 섹션 정원이 없어도 같은 사건은 1건만(2026-12-19 사용자 지시) — 선정본만 다시 점검.
    # 발행일 최종 재검증 뒤에 돌린다: 먼저 돌리면 남긴 기사가 재검증에서 빠질 때 같은 사건의
    # 다른 매체 기사까지 이미 지워져 사건 전체가 누락된다.
    stages.append(("최종 점검 제외", [a for arts in sections.values() for a in arts]))
    sections = final_duplicate_check(sections, config)
    try:
        fill_from_fallback_media(sections, fallback_articles, config, verify)
    except Exception as e:
        log.warning("보충 매체 추가 실패(건너뜀): %s", e)
    posts = one_per_feed(chosen_posts, expert_posts)
    # 기사 엄선의 총량 상한(config curation.total_limit) — 분류 모델이 스스로 맞추게 했지만 수를 정확히 못 맞추거나
    # 뒤 단계가 기사를 보탰을 수 있어 여기서 보장한다. 전문 블로그 글은 총량에 넣되 빼지 않는다.
    total_limit = curation["total_limit"]
    if total_limit:
        stages.append(("총량 상한 제외", [a for arts in sections.values() for a in arts]))
        before = sum(len(arts) for arts in sections.values()) + len(posts)
        removed = trim_to_total(sections, max(total_limit - len(posts), 0), protected=audit_added)
        after = before - len(removed)
        if removed:
            log.info("총량 상한 %d건 초과 — %d건 제외 (%d -> %d)", total_limit, len(removed), before, after)
            for key, a in removed:
                log.info("총량 상한 제외 [%s] %s (%s)", key, a["title"][:50], a["source"])
        if after > total_limit:
            log.warning("총량 상한 %d건을 맞추지 못함 — %d건 수록(주제 누락 점검이 보탠 기사·전문 블로그 글·섹션당 1건은 "
                        "빼지 않는다)", total_limit, after)
    sections["defense_intl_law"] = [*sections["defense_intl_law"], *posts]
    stages.append(("수록", [a for arts in sections.values() for a in arts]))
    _write_trace(stages)

    try:
        schedules = fetch_schedules({**config, "lookback_hours": base_lookback}, now)
    except Exception as e:  # 일정 섹션 실패가 뉴스레터 생성을 막지 않도록
        log.warning("오늘의 주요 일정 수집 실패 — 고정 링크만 표기: %s", e)
        schedules = []

    full_text = format_newsletter(sections, config, now, schedules)

    OUT_DIR.mkdir(exist_ok=True)
    ARCHIVE_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "newsletter.txt").write_text(full_text, encoding="utf-8")
    archive.write_text(full_text, encoding="utf-8")
    log.info("생성 완료: %s (%d자)", archive.name, len(full_text))
    return True


def send() -> None:
    full_path = OUT_DIR / "newsletter.txt"
    now = _now()
    resend_archive = _env_flag("RESEND_ARCHIVE")
    if full_path.exists():
        full_text = full_path.read_text(encoding="utf-8")
    elif resend_archive and _archive_path(now).exists():
        archive = _archive_path(now)
        log.info("기존 아카이브(%s)로 텔레그램 재발송합니다", archive.name)
        full_text = archive.read_text(encoding="utf-8")
    else:
        log.info("발송할 산출물이 없습니다 — 스킵 (쉬는 요일이거나, 이미 발송되었거나, 생성 실패)")
        return

    if not (os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")):
        log.warning("텔레그램 설정 없음 — 발송 건너뜀 (생성물은 out/·newsletters/에 남음)")
        return
    if not send_telegram(full_text):
        raise RuntimeError("텔레그램 발송이 실패했습니다")
    log.info("발송 완료")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    force = "--force" in sys.argv
    if cmd == "generate":
        generate(force=force)
    elif cmd == "send":
        send()
    elif cmd == "paths":
        print(json.dumps({
            "data_dir": str(PATHS.data_dir),
            "default_config": str(PATHS.default_config),
            "override_config": str(PATHS.override_config) if PATHS.override_config else None,
            "override_keys": sorted(map(str, read_override(PATHS))),
            "archive_dir": str(PATHS.archive_dir),
            "out_dir": str(PATHS.out_dir),
            "operating_config": str(PATHS.operating_config) if PATHS.operating_config else None,
            "operating_keys": sorted(map(str, read_operating(PATHS))),
        }, ensure_ascii=False))
    elif cmd == "run":
        if generate(force=force):
            send()
    else:
        print(f"unknown command: {cmd}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
