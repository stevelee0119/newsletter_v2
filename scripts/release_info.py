"""릴리스 버전 해석과 CHANGELOG 본문 추출 — release.yml(수동 릴리스)이 쓴다.

    python scripts/release_info.py <버전> <CHANGELOG 경로> <본문 출력 경로>

버전은 1.0.0 또는 시험판 1.0.0-rc.1 형식(앞의 v는 있어도 된다). 해당 버전의 CHANGELOG 항목을
본문 파일에 쓰고, 표준 출력에 tag=…, major_tag=…, prerelease=true|false 세 줄을 낸다($GITHUB_OUTPUT용).
시험판은 정식 버전(1.0.0)의 항목을 본문으로 쓰고, 첫 줄에 시험판임과 부를 이름(@v1.0.0-rc.1)을 적는다.
형식이 틀리거나 항목이 없으면 종료 코드 1.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)(-rc\.\d+)?", re.ASCII)


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str  # v1.0.0-rc.1
    base: str  # 1.0.0
    major_tag: str  # v1
    prerelease: bool


def parse_version(raw: str) -> ReleaseInfo:
    text = raw.strip()
    if text.startswith("v"):
        text = text[1:]
    m = _VERSION.fullmatch(text)
    if not m:
        raise ValueError(f"버전 형식이 아닙니다: {raw!r} (예: 1.0.0, 시험판은 1.0.0-rc.1)")
    major, minor, patch, rc = m.groups()
    return ReleaseInfo(
        tag=f"v{text}",
        base=f"{major}.{minor}.{patch}",
        major_tag=f"v{major}",
        prerelease=rc is not None,
    )


def changelog_section(text: str, base: str) -> str:
    """`## v<base>` 제목 아래, 다음 `## ` 제목 전까지의 본문."""
    heading = re.compile(rf"## v{re.escape(base)}(\s.*)?")
    body: list[str] | None = None
    for line in text.splitlines():
        if body is None:
            if heading.fullmatch(line):
                body = []
        elif line.startswith("## "):
            break
        else:
            body.append(line)
    section = "\n".join(body or []).strip()
    if not section:
        raise LookupError(f"CHANGELOG에 '## v{base}' 항목이 없거나 비어 있습니다")
    return section


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 1
    _, raw, changelog, notes = argv
    try:
        info = parse_version(raw)
        section = changelog_section(Path(changelog).read_text(encoding="utf-8"), info.base)
    except (ValueError, LookupError, OSError) as e:
        print(f"release_info: {e}", file=sys.stderr)
        return 1
    if info.prerelease:
        # 시험판은 이동 태그를 옮기지 않으므로, 본문의 '@v1' 안내가 아직 이 버전을 가리키지 않는다
        section = (f"> 시험판입니다. `@{info.major_tag}`은 이 버전을 가리키지 않으므로 `@{info.tag}`로 불러야 합니다."
                   f"\n\n{section}")
    Path(notes).write_text(section + "\n", encoding="utf-8")
    print(f"tag={info.tag}")
    print(f"major_tag={info.major_tag}")
    print(f"prerelease={'true' if info.prerelease else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
