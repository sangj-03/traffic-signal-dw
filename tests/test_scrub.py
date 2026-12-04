"""적재 전에 값 다듬기: 절대 경로를 지우고, JSON에 못 넣는 수를 빈 값으로 바꾼다."""

from __future__ import annotations

from pathlib import Path

import pytest

from ingest.scrub import make_scrubber

ROOT = Path("/data/home/tester/project")


@pytest.fixture
def scrub():
    return make_scrubber(ROOT)


def test_path_under_source_root_becomes_relative(scrub):
    assert scrub("/data/home/tester/project/team_eval/run_ny/weights/best.pt") == "team_eval/run_ny/weights/best.pt"


def test_other_home_paths_lose_the_account_name(scrub):
    assert scrub("/home/tester/other/file.txt") == "~/other/file.txt"
    assert scrub("/data/home/someone-else/x.csv") == "~/x.csv"


def test_windows_user_folder_loses_the_account_name(scrub):
    assert scrub("C:/Users/SomeOne/Desktop/net.net.xml") == "~/Desktop/net.net.xml"
    assert scrub(r"C:\Users\SomeOne\Desktop\net.net.xml") == r"~/Desktop\net.net.xml"


def test_path_in_the_middle_of_a_sentence(scrub):
    text = "FileNotFoundError: '/data/home/tester/project/realmap/x.json' 없음"
    assert scrub(text) == "FileNotFoundError: 'realmap/x.json' 없음"


def test_strings_without_paths_are_untouched(scrub):
    for text in ("seed_0001", "CoLight (6x6)", "", "2026-11-26 12:41:02"):
        assert scrub(text) == text


def test_non_finite_numbers_become_null(scrub):
    assert scrub(float("nan")) is None
    assert scrub(float("inf")) is None
    assert scrub(float("-inf")) is None
    assert scrub(1.5) == 1.5
    assert scrub(0) == 0


def test_nested_values_are_scrubbed_and_types_kept(scrub):
    value = {
        "path": "/home/tester/a.txt",
        "numbers": [1, 2.5, float("nan")],
        "inner": {"flag": True, "none": None, "items": ("/home/tester/b", 3)},
    }
    assert scrub(value) == {
        "path": "~/a.txt",
        "numbers": [1, 2.5, None],
        "inner": {"flag": True, "none": None, "items": ["~/b", 3]},
    }
