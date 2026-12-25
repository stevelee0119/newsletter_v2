"""기사 엄선(config curation, 선택 기능) — 설정 해석과 총량 상한 보장.

켜면 세 곳이 달라진다: 분류 지시문 규칙 8(classify._limits_rule), 주제 누락 점검 지시문(coverage._prompt),
그리고 뒤 단계가 모두 끝난 뒤의 총량 상한(이 파일의 trim_to_total, main.generate가 부른다).
꺼져 있으면(기본) 어느 것도 달라지지 않는다.
"""

OFF = {"enabled": False, "total_limit": 0}
# 켰는데 total_limit을 적지 않았을 때의 상한 — 기본 config.yaml의 값과 같다(tests/test_curation.py가 묶는다).
# 덮어쓰기 파일은 최상위 키를 통째로 바꾸므로 `curation: {enabled: true}`만 적으면 기본 설정의 값이 사라진다.
DEFAULT_TOTAL_LIMIT = 60


def curation_options(config: dict) -> dict:
    """config의 curation을 {"enabled": bool, "total_limit": int}로 읽는다. 꺼져 있으면 total_limit은 0(상한 없음).

    total_limit은 특검~판결 섹션의 총 기사 수 상한이다. 켰는데 적지 않았으면 DEFAULT_TOTAL_LIMIT, 0이면 상한 없음.
    0 이상의 정수가 아니면 설정 오류로 끝낸다 — 상한을 조용히 무시한 채 발송하지 않기 위함이다.
    """
    raw = config.get("curation")
    if raw is None:
        return dict(OFF)
    if not isinstance(raw, dict):
        raise RuntimeError(f"curation은 enabled·total_limit을 담은 묶음이어야 합니다: {raw!r}")
    if raw.get("enabled") is not True:
        return dict(OFF)
    limit = raw.get("total_limit")
    if limit is None:
        limit = DEFAULT_TOTAL_LIMIT
    elif isinstance(limit, str) and limit.strip().isdigit():
        limit = int(limit)
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        raise RuntimeError(f"curation.total_limit은 0 이상의 정수여야 합니다: {raw.get('total_limit')!r}")
    return {"enabled": True, "total_limit": limit}


def trim_to_total(
    sections: dict[str, list[dict]], limit: int, protected: frozenset[int] | set[int] = frozenset()
) -> list[tuple[str, dict]]:
    """sections를 고쳐 총 기사 수를 limit 이하로 줄이고, 뺀 (섹션 키, 기사)를 돌려준다.

    각 섹션은 중요도 순이므로 뒤에서부터 뺀다. 섹션 사이 배분은 섹션 크기에 비례한다(최대 잔여법) —
    그날 기사가 많은 분야가 더 많이 줄고 분야 구성은 유지된다. 섹션 사이의 중요도는 비교하지 못한다.
    protected(기사의 id())에 든 기사는 빼지 않고, 기사가 있는 섹션마다 1건은 남긴다. 그래서 상한에 닿지
    못하면 뺄 수 있는 만큼만 뺀다.
    """
    total = sum(len(arts) for arts in sections.values())
    room = {
        key: max(0, min(sum(1 for a in arts if id(a) not in protected), len(arts) - 1))
        for key, arts in sections.items()
    }
    excess = min(total - max(limit, 0), sum(room.values()))
    if excess <= 0:
        return []

    shares = {key: excess * len(arts) / total for key, arts in sections.items()}
    take = {key: min(int(shares[key]), room[key]) for key in sections}
    left = excess - sum(take.values())
    by_remainder = sorted(sections, key=lambda k: (-(shares[k] - int(shares[k])), -len(sections[k])))
    for key in by_remainder:
        if left and take[key] < room[key]:
            take[key] += 1
            left -= 1
    while left:  # 몫을 다 받지 못한 섹션이 있었다 — 남은 기사가 많은 섹션부터 넘겨받는다
        for key in sorted(sections, key=lambda k: -(len(sections[k]) - take[k])):
            if left and take[key] < room[key]:
                take[key] += 1
                left -= 1

    removed: list[tuple[str, dict]] = []
    for key, arts in sections.items():
        n, kept = take[key], []
        for a in reversed(arts):
            if n and id(a) not in protected:
                removed.append((key, a))
                n -= 1
            else:
                kept.append(a)
        sections[key] = kept[::-1]
    return removed
