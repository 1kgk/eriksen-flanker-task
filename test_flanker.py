import argparse
import os
import random
from collections import Counter

import pytest

import flanker


@pytest.mark.parametrize("condition, target, expected", [
    ("congruent", "left", "left"),
    ("congruent", "right", "right"),
    ("incongruent", "left", "right"),
    ("incongruent", "right", "left"),
    ("neutral", "left", "neutral"),
    ("neutral", "right", "neutral"),
])
def test_flankers_for(condition, target, expected):
    assert flanker.flankers_for(condition, target) == expected


def test_build_block_is_balanced():
    counts = Counter(flanker.build_block(random.Random(1), 8))
    assert len(counts) == 6
    assert set(counts.values()) == {8}


def test_build_block_order_is_reproducible_from_seed():
    first = flanker.build_block(random.Random(1), 8)
    assert flanker.build_block(random.Random(1), 8) == first
    assert flanker.build_block(random.Random(2), 8) != first


@pytest.fixture
def keyboard(monkeypatch):
    """Replace stdin with a pipe; returns a function that sends key bytes."""
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd) as stdin, os.fdopen(write_fd, "wb", buffering=0) as keys:
        monkeypatch.setattr("sys.stdin", stdin)
        yield keys.write


def test_escape_quits(keyboard):
    keyboard(b"\x1b")
    with pytest.raises(flanker.QuitTask):
        flanker.read_keys(1)


def test_arrow_key_is_ignored(keyboard):
    keyboard(b"\x1b[A")
    assert flanker.read_keys(1) == ""


@pytest.mark.parametrize("response, rt, expected", [
    ("left", 412.34, {"response": "left", "correct": 1, "rt_ms": 412.3}),
    ("right", 412.34, {"response": "right", "correct": 0, "rt_ms": 412.3}),
    (None, None, {"response": "", "correct": 0, "rt_ms": ""}),
])
def test_run_trial_scores_response(monkeypatch, response, rt, expected):
    shown = []
    monkeypatch.setattr(flanker, "show", lambda text="": shown.append(text))
    monkeypatch.setattr(flanker, "wait", lambda ms: None)
    monkeypatch.setattr(flanker, "discard_keys", lambda: None)
    monkeypatch.setattr(flanker, "get_response", lambda onset: (response, rt))

    result = flanker.run_trial(random.Random(1), "incongruent", "left", False)

    assert shown == ["+", "> > < > >", ""]
    assert result == {
        "condition": "incongruent", "target": "left", "flankers": "right", **expected,
    }


def test_print_summary_uses_correct_main_trials_only(capsys):
    def row(phase, condition, correct, rt_ms):
        return {"phase": phase, "condition": condition, "correct": correct, "rt_ms": rt_ms}

    flanker.print_summary([
        row("practice", "congruent", 1, 9000),
        row("main", "congruent", 1, 400),
        row("main", "incongruent", 1, 450),
        row("main", "incongruent", 0, 9000),
        row("main", "incongruent", 0, ""),
    ])

    assert "Flanker effect (incongruent - congruent): 50 ms" in capsys.readouterr().out


def test_positive_int():
    assert flanker.positive_int("3") == 3
    with pytest.raises(argparse.ArgumentTypeError):
        flanker.positive_int("0")
