"""릴리스 버전 해석과 CHANGELOG 본문 추출 시험."""
import pytest

from scripts import release_info as R

LOG = "# 변경 기록\n\n## v1.1.0\n\n- 둘째\n\n## v1.0.0\n\n- 첫 릴리스\n- 항목 둘\n\n## v0.9.0\n"


@pytest.mark.parametrize("raw", ["1.0.0", "v1.0.0", " 1.0.0 "])
def test_release_version(raw):
    assert R.parse_version(raw) == R.ReleaseInfo(tag="v1.0.0", base="1.0.0", major_tag="v1", prerelease=False)


def test_prerelease_version():
    assert R.parse_version("2.3.4-rc.2") == R.ReleaseInfo(tag="v2.3.4-rc.2", base="2.3.4", major_tag="v2", prerelease=True)


@pytest.mark.parametrize("raw", ["", "1.0", "1.0.0-beta", "1.0.0-rc", "v", "1.0.0.0", "latest", "１.0.0"])  # 끝은 전각 숫자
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


def _cli(tmp_path, version):
    changelog, notes = tmp_path / "CHANGELOG.md", tmp_path / "notes.md"
    changelog.write_text(LOG, encoding="utf-8")
    return R.main(["release_info.py", version, str(changelog), str(notes)]), notes


def test_cli_prints_the_three_outputs_and_writes_the_notes(tmp_path, capsys):
    code, notes = _cli(tmp_path, "v1.0.0")
    assert code == 0
    assert capsys.readouterr().out == "tag=v1.0.0\nmajor_tag=v1\nprerelease=false\n"  # release.yml이 $GITHUB_OUTPUT에 넣는다
    assert notes.read_text(encoding="utf-8") == "- 첫 릴리스\n- 항목 둘\n"


def test_cli_prerelease_notes_say_which_ref_to_call(tmp_path, capsys):
    """시험판 때는 이동 태그(v1)가 이 버전을 가리키지 않는다 — 본문 첫 줄에 부를 이름을 적는다."""
    code, notes = _cli(tmp_path, "1.0.0-rc.1")
    assert code == 0
    assert capsys.readouterr().out == "tag=v1.0.0-rc.1\nmajor_tag=v1\nprerelease=true\n"
    text = notes.read_text(encoding="utf-8")
    first = text.splitlines()[0]
    assert "시험판" in first and "@v1.0.0-rc.1" in first
    assert text.endswith("\n\n- 첫 릴리스\n- 항목 둘\n")


@pytest.mark.parametrize("version", ["1.0", "2.0.0"])  # 형식 오류, CHANGELOG에 없는 버전
def test_cli_failure_prints_nothing_on_stdout(tmp_path, capsys, version):
    code, notes = _cli(tmp_path, version)
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "release_info" in captured.err
    assert not notes.exists()
