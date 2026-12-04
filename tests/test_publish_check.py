"""공개 전 점검 도구 검사: 심어 둔 것을 찾는가, 올리지 않는 파일은 건너뛰는가, 찾은 값을 화면에 내지 않는가."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tools.publish_check import main, publishable_files, scan

SECRET = "s3cr3t-value-12345"
TERM = "hongildong"
# 이 파일도 저장소에 올라가 점검을 받는다. 심어 둘 값은 조각으로 두었다가 검사 안에서 이어 붙인다.
PERSON = "RealPerson"
MAILBOX = "person"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """작은 저장소 꼴 폴더: 올릴 파일, 올리지 않는 파일(.env · pgdata · handoff)."""
    (tmp_path / ".gitignore").write_text(".env\npgdata/\nhandoff/\n*.pyc\n", encoding="utf-8")
    (tmp_path / ".env").write_text(f"POSTGRES_USER=dw\nREADER_PASSWORD={SECRET}\nPOSTGRES_PASSWORD=change-me\n", encoding="utf-8")
    (tmp_path / "pgdata").mkdir()
    (tmp_path / "pgdata/dump.txt").write_text(f"password={SECRET} /home/{TERM}/x", encoding="utf-8")
    (tmp_path / "handoff").mkdir()
    (tmp_path / "handoff/private_terms.txt").write_text(f"# 비공개 낱말\n{TERM}\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src/clean.py").write_text(
        "# 경로 예: /home/<계정>/data, /home/someone/code, C:/Users/tester/Desktop\nUSER = 'dw'\n"
        "uses = 'actions/checkout@v7'\nmail = 'bot@users.noreply.github.com'\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# 설명\n값은 .env에서 읽는다.\n", encoding="utf-8")
    return tmp_path


def checks(findings) -> set[str]:
    return {finding.check for finding in findings}


def test_clean_tree_has_no_findings(repo: Path, capsys: pytest.CaptureFixture[str]):
    assert scan(repo) == []
    assert main(["--root", str(repo)]) == 0
    assert "없음" in capsys.readouterr().out


def test_ignored_files_are_not_published(repo: Path):
    names = {path.relative_to(repo).as_posix() for path in publishable_files(repo)}
    assert names == {".gitignore", "README.md", "src/clean.py"}


@pytest.mark.skipif(shutil.which("git") is None, reason="git이 없음")
def test_in_a_git_repository_the_list_is_what_git_would_track(repo: Path):
    without_git = {path.relative_to(repo).as_posix() for path in publishable_files(repo)}
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    (repo / ".git/info/exclude").write_text("local-notes.txt\n", encoding="utf-8")  # 이 컴퓨터에서만 빼 둔 파일
    (repo / "local-notes.txt").write_text(f"/home/{TERM}/x", encoding="utf-8")

    with_git = {path.relative_to(repo).as_posix() for path in publishable_files(repo)}

    assert with_git == without_git == {".gitignore", "README.md", "src/clean.py"}
    assert scan(repo) == []


def test_planted_problems_are_found_with_file_and_line(repo: Path):
    (repo / "README.md").write_text(f"# 설명\n접속: postgresql://dw:{SECRET}@localhost/db\n", encoding="utf-8")
    (repo / "src/paths.py").write_text(f"ROOT = '/data/home/{TERM}/project'\nWIN = r'C:\\Users\\{PERSON}\\net.xml'\n", encoding="utf-8")
    (repo / "src/contact.md").write_text(f"문의: {MAILBOX}@company.co.kr\n", encoding="utf-8")
    (repo / "model.pt").write_bytes(b"\x00" * 10)
    (repo / "scenario").mkdir()
    (repo / "scenario/map.net.xml").write_text("<net/>", encoding="utf-8")
    (repo / "big.csv").write_text("x\n" * 600_000, encoding="utf-8")

    findings = scan(repo)

    assert checks(findings) == {"secret", "private-term", "account-path", "email", "file-type", "large-file"}
    where = {(finding.check, finding.path, finding.line) for finding in findings}
    assert ("secret", "README.md", 2) in where
    assert ("private-term", "src/paths.py", 1) in where
    assert ("account-path", "src/paths.py", 1) in where and ("account-path", "src/paths.py", 2) in where
    assert ("email", "src/contact.md", 1) in where
    assert {path for check, path, _ in where if check == "file-type"} == {"model.pt", "scenario/map.net.xml"}
    assert ("large-file", "big.csv", None) in where


def test_found_values_are_never_printed(repo: Path, capsys: pytest.CaptureFixture[str]):
    (repo / "README.md").write_text(f"비밀번호는 {SECRET} 이고 담당은 {TERM} 입니다.\n", encoding="utf-8")

    assert main(["--root", str(repo)]) == 1

    out = capsys.readouterr().out
    assert "README.md:1" in out and ".env의 READER_PASSWORD" in out and "비공개 낱말 1번" in out
    assert SECRET not in out and TERM not in out


def test_placeholder_secret_in_example_file_is_not_a_secret(repo: Path):
    (repo / ".env.example").write_text("POSTGRES_PASSWORD=change-me\nREADER_PASSWORD=\n", encoding="utf-8")
    assert scan(repo) == []
