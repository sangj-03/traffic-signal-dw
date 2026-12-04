"""공개 전 점검: 저장소에 올라갈 파일에 비밀 값 · 계정 이름 · 팀 자산이 섞이지 않았는지 훑는다.

    python -m tools.publish_check        (또는 make publish-check)

올라갈 파일 = .gitignore에 걸리지 않는 파일(git 저장소라면 git이 추적하거나 추적하게 될 파일).
찾은 곳은 파일과 줄 번호로만 알린다. 비밀 값과 비공개 낱말 자체는 화면에 찍지 않는다.

보는 것
  secret        .env의 비밀번호 · 키, API 키 파일, Airflow 로그인 파일의 값이 그대로 들어간 곳
  private-term  비공개 낱말 목록(handoff/private_terms.txt, 한 줄에 하나)에 적어 둔 낱말 — 계정 이름 · 사람 이름 · 메일 주소 등
  account-path  계정 이름이 든 경로(/home/<이름>, C:\\Users\\<이름>). 시험용으로 지어낸 이름은 넘어간다
  email         메일 주소
  file-type     올리면 안 되는 파일 종류(가중치 · 배열 · 도로망 · 교통량 · 압축 · 내보낸 집계 · 수집 기록)
  large-file    큰 파일(1 MB 초과)

사람이 판단해야 하는 것(수치와 그림의 공개 범위 등)은 docs/publish-checklist.md에 있다.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import pathspec

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PRIVATE_TERMS_FILE = "handoff/private_terms.txt"  # 저장소에 올리지 않는 폴더에 둔다
MAX_BYTES = 1_000_000
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".woff", ".woff2"}
FORBIDDEN_SUFFIXES = {
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".pkl",
    ".npy",
    ".npz",  # 가중치 · 배열
    ".sumocfg",
    ".zip",
    ".tar",
    ".gz",
    ".7z",  # 시나리오 · 압축
    ".parquet",
    ".jsonl",
    ".db",
    ".sqlite",
    ".dump",  # 내보낸 집계 · 수집 기록 · DB
}
FORBIDDEN_ENDINGS = (".net.xml", ".rou.xml")  # 도로망 · 교통량
SECRET_KEY_PATTERN = re.compile(r"PASSWORD|SECRET|TOKEN|KEY")
# 문서와 시험 코드에서 자리만 채우는 이름
PLACEHOLDER_ACCOUNTS = {"someone", "someone-else", "tester", "user", "username", "runner", "name", "you", "me"}
ACCOUNT_PATH = re.compile(r"(?:/home/|/Users/|[A-Za-z]:[\\/]+Users[\\/]+)([^/\\\s\"'`,;:)]+)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
ALLOWED_EMAIL_DOMAINS = ("example.com", "example.org", "users.noreply.github.com")


@dataclass(frozen=True)
class Finding:
    check: str
    path: str
    line: int | None
    note: str

    def __str__(self) -> str:
        where = self.path if self.line is None else f"{self.path}:{self.line}"
        return f"{where}  {self.note}"


def publishable_files(root: Path) -> list[Path]:
    """저장소에 올라갈 파일. git 저장소면 git에게 묻고, 아니면 .gitignore를 직접 읽는다."""
    if (root / ".git").exists():
        listed = (
            subprocess.run(
                ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                check=True,
                capture_output=True,
            )
            .stdout.decode("utf-8")
            .split("\0")
        )
        return sorted(root / name for name in listed if name and (root / name).is_file())
    ignore_file = root / ".gitignore"
    lines = ignore_file.read_text(encoding="utf-8").splitlines() if ignore_file.exists() else []
    ignored = pathspec.GitIgnoreSpec.from_lines(lines)
    found: list[Path] = []

    def walk(folder: Path) -> None:
        for path in sorted(folder.iterdir()):
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                continue
            if path.is_dir():
                if path.name != ".git" and not ignored.match_file(rel + "/"):
                    walk(path)
            elif not ignored.match_file(rel):
                found.append(path)

    walk(root)
    return found


def _env_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


def secret_values(root: Path) -> dict[str, str]:
    """이름표 → 비밀 값. 이름표만 화면에 나간다."""
    env = _env_values(root / ".env")
    secrets = {
        f".env의 {key}": value
        for key, value in env.items()
        if SECRET_KEY_PATTERN.search(key) and not key.endswith("_FILE") and len(value) >= 8 and value != "change-me"
    }
    key_file = Path(env.get("TDATA_KEY_FILE") or "~/.tdata_key").expanduser()
    if key_file.is_file():
        key = key_file.read_text(encoding="utf-8").strip()
        if len(key) >= 8:
            secrets["API 키 파일의 값"] = key
            encoded_forms = sorted({urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key)} - {key})
            for number, encoded in enumerate(encoded_forms, start=1):
                secrets[f"API 키 파일의 값(주소에 들어간 꼴 {number})"] = encoded
    logins = root / "airflow/auth/passwords.json"
    if logins.is_file():
        try:
            for user, password in json.loads(logins.read_text(encoding="utf-8")).items():
                if isinstance(password, str) and len(password) >= 8:
                    secrets[f"Airflow 로그인 파일의 값({user})"] = password
        except (json.JSONDecodeError, AttributeError):
            pass
    return secrets


def private_terms(path: Path) -> list[str]:
    if not path.is_file():
        return []
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def _is_placeholder(name: str) -> bool:
    """자리만 채우는 이름인가: 지어낸 이름이거나, 이름 자리에 기호(<계정>, [^/]+ 등)가 온 경우."""
    return name.lower() in PLACEHOLDER_ACCOUNTS or not re.fullmatch(r"[A-Za-z0-9_.-]+", name)


def scan(root: Path = PROJECT_ROOT, *, terms_file: Path | None = None) -> list[Finding]:
    root = root.resolve()
    secrets = secret_values(root)
    terms = private_terms(terms_file if terms_file is not None else root / PRIVATE_TERMS_FILE)
    findings: list[Finding] = []
    for path in publishable_files(root):
        rel = path.relative_to(root).as_posix()
        name = path.name.lower()
        if path.suffix.lower() in FORBIDDEN_SUFFIXES or name.endswith(FORBIDDEN_ENDINGS):
            findings.append(Finding("file-type", rel, None, "올리면 안 되는 종류의 파일"))
        if path.stat().st_size > MAX_BYTES:
            findings.append(Finding("large-file", rel, None, f"{path.stat().st_size / 1e6:.1f} MB"))
        if path.suffix.lower() in BINARY_SUFFIXES:
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            for label, value in secrets.items():
                if value in line:
                    findings.append(Finding("secret", rel, line_no, label))
            lowered = line.lower()
            for number, term in enumerate(terms, start=1):
                if term.lower() in lowered:
                    findings.append(Finding("private-term", rel, line_no, f"비공개 낱말 {number}번"))
            for match in ACCOUNT_PATH.finditer(line):
                if not _is_placeholder(match.group(1)):
                    findings.append(Finding("account-path", rel, line_no, "계정 이름이 든 경로"))
            for match in EMAIL.finditer(line):
                if not match.group(0).lower().endswith(ALLOWED_EMAIL_DOMAINS):
                    findings.append(Finding("email", rel, line_no, "메일 주소"))
    return findings


CHECK_LABELS = {
    "secret": "비밀 값",
    "private-term": "비공개 낱말",
    "account-path": "계정 이름이 든 경로",
    "email": "메일 주소",
    "file-type": "올리면 안 되는 파일 종류",
    "large-file": "큰 파일",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.publish_check", description=__doc__.split("\n")[0])
    parser.add_argument("--root", type=Path, default=PROJECT_ROOT, help="점검할 폴더(기본: 이 프로젝트)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    files = publishable_files(root)
    findings = scan(root)
    n_secrets, n_terms = len(secret_values(root)), len(private_terms(root / PRIVATE_TERMS_FILE))
    print(
        f"올라갈 파일 {len(files)}개, {sum(path.stat().st_size for path in files) / 1e6:.1f} MB "
        f"(대조한 비밀 값 {n_secrets}개, 비공개 낱말 {n_terms}개)"
    )
    for check, label in CHECK_LABELS.items():
        mine = [finding for finding in findings if finding.check == check]
        print(f"  {label:14s} {'없음' if not mine else f'{len(mine)}곳'}")
        for finding in mine[:20]:
            print(f"      {finding}")
        if len(mine) > 20:
            print(f"      … 그 밖에 {len(mine) - 20}곳")
    if n_secrets == 0:
        print("  (대조할 비밀 값이 없습니다. .env와 키 파일이 있는 컴퓨터에서 돌리면 그 값이 섞였는지도 봅니다)")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
