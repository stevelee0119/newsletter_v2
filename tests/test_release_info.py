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
