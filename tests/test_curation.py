"""기사 엄선의 총량 상한 — 선정이 끝난 뒤 뉴스 섹션 총 기사 수를 상한 이하로 맞춘다."""
import pytest

from src import curation as C


def _sections(**sizes):
    return {k: [{"title": f"{k}{i}"} for i in range(n)] for k, n in sizes.items()}


def _titles(arts):
    return [a["title"] for a in arts]


def test_options_default_to_off():
    assert C.curation_options({}) == {"enabled": False, "total_limit": 0}
    assert C.curation_options({"curation": None}) == {"enabled": False, "total_limit": 0}
    assert C.curation_options({"curation": {"enabled": False, "total_limit": 60}}) == {"enabled": False, "total_limit": 0}
    assert C.curation_options({"curation": {"enabled": True, "total_limit": 60}}) == {"enabled": True, "total_limit": 60}
    assert C.curation_options({"curation": {"enabled": True, "total_limit": "60"}}) == {"enabled": True, "total_limit": 60}


@pytest.mark.parametrize("bad", [-1, "많이", 1.5, [60], True])
def test_bad_total_limit_is_a_config_error(bad):
    with pytest.raises(RuntimeError, match="curation.total_limit"):
        C.curation_options({"curation": {"enabled": True, "total_limit": bad}})


def test_a_curation_block_that_is_not_a_mapping_is_a_config_error():
    with pytest.raises(RuntimeError, match="curation"):
        C.curation_options({"curation": True})


def test_nothing_is_removed_at_or_under_the_limit():
    s = _sections(a=3, b=2)
    assert C.trim_to_total(s, 5) == []
    assert C.trim_to_total(s, 9) == []
    assert [len(v) for v in s.values()] == [3, 2]


def test_removes_from_the_end_of_each_section_in_proportion():
    s = _sections(a=10, b=6, c=4)
    removed = C.trim_to_total(s, 10)
    assert [len(s[k]) for k in "abc"] == [5, 3, 2]
    assert _titles(s["a"]) == ["a0", "a1", "a2", "a3", "a4"]  # 순위가 낮은 뒤쪽부터 빠진다
    assert _titles(s["c"]) == ["c0", "c1"]
    assert sorted(a["title"] for _, a in removed) == sorted(
        ["a5", "a6", "a7", "a8", "a9", "b3", "b4", "b5", "c2", "c3"])
    assert {k for k, _ in removed} == {"a", "b", "c"}


def test_total_lands_exactly_on_the_limit_when_shares_do_not_divide_evenly():
    s = _sections(a=7, b=5, c=3)
    removed = C.trim_to_total(s, 11)
    assert sum(len(v) for v in s.values()) == 11 and len(removed) == 4
    assert len(s["a"]) >= len(s["b"]) >= len(s["c"]) >= 1  # 분야 구성의 순서는 유지된다


def test_protected_articles_are_kept():
    s = _sections(a=6)
    keep = {id(s["a"][4]), id(s["a"][5])}  # 맨 뒤 두 건(주제 누락 점검이 보탠 기사처럼)
    removed = C.trim_to_total(s, 4, protected=keep)
    assert _titles(s["a"]) == ["a0", "a1", "a4", "a5"]
    assert sorted(_titles(a for _, a in removed)) == ["a2", "a3"]


def test_every_non_empty_section_keeps_one():
    s = _sections(a=1, b=1, c=10, d=0)
    C.trim_to_total(s, 3)
    assert [len(s[k]) for k in "abcd"] == [1, 1, 1, 0]


def test_removes_what_it_can_when_the_limit_is_out_of_reach():
    s = _sections(a=2, b=2, c=2)
    removed = C.trim_to_total(s, 1)  # 섹션마다 1건은 남기므로 3건이 한계
    assert [len(v) for v in s.values()] == [1, 1, 1] and len(removed) == 3

    s = _sections(a=4)
    everything = {id(a) for a in s["a"]}
    assert C.trim_to_total(s, 1, protected=everything) == []
    assert len(s["a"]) == 4


def test_a_zero_limit_removes_down_to_one_per_section():
    s = _sections(a=3, b=2)
    C.trim_to_total(s, 0)
    assert [len(v) for v in s.values()] == [1, 1]


def test_enabling_without_total_limit_uses_the_documented_default():
    """덮어쓰기 파일은 최상위 키를 통째로 바꾸므로 `curation: {enabled: true}`만 적으면 기본 설정의 total_limit이
    사라진다. 그때 상한이 조용히 없어지지 않고 안내한 기본값(60)이 적용돼야 한다. 상한을 없애려면 0을 적는다."""
    assert C.curation_options({"curation": {"enabled": True}}) == {"enabled": True, "total_limit": 60}
    assert C.curation_options({"curation": {"enabled": True, "total_limit": None}}) == {"enabled": True, "total_limit": 60}
    assert C.curation_options({"curation": {"enabled": True, "total_limit": 0}}) == {"enabled": True, "total_limit": 0}


def test_code_default_matches_the_default_config():
    from pathlib import Path

    import yaml

    default = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.yaml").read_text(encoding="utf-8"))
    assert C.DEFAULT_TOTAL_LIMIT == default["curation"]["total_limit"] == 60
