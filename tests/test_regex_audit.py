"""Tests for scripts/regex_audit.py (the lexer ReDoS audit)."""
import functools
import importlib.util
import re
import sys
from pathlib import Path

import pytest

from sqlparser import dialects
from sqlparser import tokens as T
from sqlparser.lexer import Lexer

_path = Path(__file__).resolve().parent.parent / 'scripts' / 'regex_audit.py'
_spec = importlib.util.spec_from_file_location('regex_audit', _path)
regex_audit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(regex_audit)


def traced():
    """True under a tracer such as coverage.

    A tracer slows every line of Python but not the regex engine, so the
    linear Python loop of the lexer hides a quadratic regex: timing ratios
    mean nothing then.
    """
    if sys.gettrace() is not None:
        return True
    coverage = sys.modules.get('coverage')
    return bool(coverage and coverage.Coverage.current())


def fake_measure(times):
    """A measure function that reports `times` by input length."""
    def measure(fn, text, repeat=1):
        return times[len(text)]
    return measure


def test_grows_needs_two_steps_of_super_linear_growth():
    # 1x / 4x / 16x inputs of 100 / 400 / 1600 characters.
    quadratic = fake_measure({100: 1.0, 400: 16.0, 1600: 256.0})
    assert regex_audit.grows(None, '', 'a', 100, quadratic) == (1, 16, 256)
    linear = fake_measure({100: 1.0, 400: 4.0, 1600: 16.0})
    assert regex_audit.grows(None, '', 'a', 100, linear) is None
    # A noisy first step that the second step doesn't confirm.
    noise = fake_measure({100: 0.1, 400: 3.0, 1600: 12.0})
    assert regex_audit.grows(None, '', 'a', 100, noise) is None
    # Linear lexing hides a quadratic rule at the first step only.
    masked = fake_measure({100: 5.6, 400: 40.5, 1600: 495.7})
    assert regex_audit.grows(None, '', 'a', 100, masked) is not None
    # Too fast to tell.
    tiny = fake_measure({100: 0.01, 400: 1.0, 1600: 100.0})
    assert regex_audit.grows(None, '', 'a', 100, tiny) is None


def spiky_measure(times, spikes):
    """Like fake_measure, but the nth measurement of a length listed in
    `spikes` as (length, n) takes the time given there instead."""
    calls = {}

    def measure(fn, text, repeat=1):
        n = calls[len(text)] = calls.get(len(text), 0) + 1
        return spikes.get((len(text), n), times[len(text)])
    return measure


def test_grows_ignores_a_busy_machine():
    # Seen in 0.9.0: one slow 4x run of input that lexes in 0.1 ms, then a
    # ratio of two times that are both timer noise.
    fast = {100: 0.02, 400: 0.1, 1600: 0.8}
    spike = spiky_measure(fast, {(400, 1): 2.6})
    assert regex_audit.grows(None, '', 'a', 100, spike) is None
    # Linear input above the noise, slowed down while both sizes are first
    # measured (4.8 ms to 33.5 ms was seen on a macOS runner).
    linear = {100: 1.2, 400: 4.8, 1600: 19.2}
    busy = spiky_measure(linear, {(400, 1): 7.0, (1600, 1): 40.0})
    assert regex_audit.grows(None, '', 'a', 100, busy) is None


def test_grows_reports_quadratic_growth_on_a_busy_machine():
    times = {100: 1.0, 400: 16.0, 1600: 256.0}
    busy = spiky_measure(times, {(400, 2): 90.0, (1600, 1): 900.0,
                                 (1600, 3): 700.0})
    assert regex_audit.grows(None, '', 'a', 100, busy) == (1, 16, 256)


def test_build_repeats_the_unit_after_the_prefix():
    assert regex_audit.build("q'[", 'ab', 7) == "q'[ababab"
    assert regex_audit.build('', 'abc', 1) == 'abc'


def test_every_rule_of_every_lexer_gets_a_name():
    for name in [None, *dialects.available()]:
        for label, factory in regex_audit.rules(Lexer.for_dialect(name)):
            assert isinstance(label, str) and label
            assert callable(factory())


def test_lexers_with_the_same_rules_are_audited_once():
    groups = regex_audit.lexers([None, 'tsql', 'azure-sql', 'bigquery'])
    names = sorted(sorted(map(str, g)) for _, g in groups)
    assert ['azure-sql', 'tsql'] in names
    assert len(groups) == 3


@pytest.mark.skipif(traced(), reason='timing ratios are skewed by tracing')
def test_audit_finds_a_rule_that_fails_at_every_position():
    # At each position the rule scans to the end of the input and fails,
    # so lexing n characters takes n^2 steps.
    lexer = Lexer()
    lexer.default_initialization()
    lexer._SQL_REGEX.insert(0, (re.compile(r'(?:a )*b').match, T.Error))
    found = regex_audit.audit(lexer, 1000, [('', 'a ')])
    assert [what for what, *_ in found] == ['tokenize']


def linear_measure(fn, text, repeat=1):
    """Run `fn` once, then report a time proportional to the input length.

    Wall-clock ratios at small sizes are noise on a shared CI runner (one
    macOS run saw 4.8 ms grow to 33.5 ms on linear input), so tests of the
    command line use this; `make regex-audit` does the real timing in CI.
    """
    fn(text)
    return len(text) / 100


def test_main_on_the_default_lexer(capsys, monkeypatch):
    monkeypatch.setattr(regex_audit, 'audit', functools.partial(
        regex_audit.audit, measure=linear_measure))
    assert regex_audit.main(['--dialect', 'default', '--quick',
                             '--size', '200']) == 0
    out = capsys.readouterr().out
    assert 'default: ' in out and out.rstrip().endswith(': linear')


def test_main_reports_super_linear_cases(capsys, monkeypatch):
    def quadratic(fn, text, repeat=1):
        return (len(text) / 100) ** 2
    monkeypatch.setattr(regex_audit, 'audit', functools.partial(
        regex_audit.audit, measure=quadratic))
    assert regex_audit.main(['--dialect', 'default', '--quick',
                             '--size', '200']) == 1
    captured = capsys.readouterr()
    assert 'default: ' in captured.out and 'SUPER-LINEAR' in captured.out
    assert 'FAILED' in captured.err
