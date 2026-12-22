"""Audit the lexer for super-linear time (ReDoS) on adversarial input.

For the default lexer and every dialect lexer, it builds inputs from short
units repeated to a given length, alone or after a prefix that opens a
literal or a comment, and times

* each lexer rule, matched once at the start of the input, which finds a
  regex that backtracks badly even where another rule wins, and
* the whole lexer (``tokenize``), which also finds a rule that scans to the
  end of the input and fails at every position.

Linear code takes about 4 times as long on an input 4 times longer;
quadratic code about 16 times. Growth above SUSPECT_RATIO from 1x to 4x,
then above RATIO_LIMIT from 4x to 16x, is reported. The second step is the
stricter one because the linear part of lexing hides a quadratic one at
small sizes. A finding must hold in every one of CONFIRM_ROUNDS rounds of
measurements, each time on the best times so far and above the timer noise,
so a busy machine does not fail the audit. Lexers with the same rules are
audited once.

    python scripts/regex_audit.py [--size N] [--dialect ID ...] [--quick]

Exits 1 if anything grows super-linearly.
"""
import argparse
import math
import sys
import time

from sqlparser import dialects
from sqlparser.lexer import Lexer

#: Growth from n to 4n that is worth a second look (n^1.23; linear is 4,
#: quadratic 16).
SUSPECT_RATIO = 5.5

#: Growth from 4n to 16n that confirms it (n^1.4).
RATIO_LIMIT = 7.0

#: Measurements below this many milliseconds are mostly timer noise.
MIN_MS = 2.0

#: Rounds of measurements a finding must survive.
CONFIRM_ROUNDS = 4

# Units repeated to fill an input on their own.
UNITS = [
    "'", '"', '`', '\\', "''", '""', "\\'", "'\\", '\\"', '\\\\', "''''",
    '[', ']', '[[', ']]', '$', '$$', '$a', '$a$', '$a ', '${',
    '-', '--', '-- ', '-\n', '/', '/*', '*/', '/*/', '*/*', '*', '#', '##',
    '//', '@', '@@', '@a', '#a', ':a', '&a', '&', '&&', ':', '::', '?',
    '%', '%s', '%(', '%(a)', '.', '..', '1', '1.', '.1', '1e', '1e1',
    '1.1.', 'e', '0x', "x'", "N'", "n'", "q'", "q'[", "Q'(", "r'", "b'",
    "rb'", "E'", "'''", '"""', "r'''", "'a", '"a', '[a', '`a', 'q', 'N',
    'a', 'a ', 'a.', 'a$', 'a(', 'a1', 'a,', 'a b', 'a.b', 'a.b.', 'a.*',
    '(', ')', '((', '))', '( ', ' ', '\t', '\n', '\r\n', '\r', "'\n",
    '"\n', ',', ';', '=', '<', '>', '!', '|', '||', '+', '~', '^', '{',
    '}', '{{', 'é', '\x00', ' ',
    'AS ', 'NOT ', 'IS ', 'NULL ', 'NOT NULL ', 'ORDER ', 'BY ', 'GROUP ',
    'LEFT ', 'OUTER ', 'JOIN ', 'UNION ', 'ALL ', 'END ', 'CASE ', 'WHEN ',
    'IF ', 'LOOP ', 'BEGIN ', 'FOR ', 'GO\n', 'GO ', 'DOUBLE ',
    'PRECISION ', 'CHARACTER ', 'VARYING ',
    'DELIMITER ', 'DELIMITER //\n', 'DELIMITER x\\', "DELIMITER 'a ",
]

# Prefixes that open a literal, comment or name, each followed by a filler.
PREFIXES = [
    "'", '"', '`', '[', '/*', '--', '#', '//', '$a$', '$$', "q'[", "Q'{",
    "N'", "'''", '"""', "r'", "E'", "X'", '@', 'a ', 'SELECT ',
    'CREATE TABLE ', 'DELIMITER ', 'DELIMITER $$\n', 'DELIMITER ;;\n',
]
FILLERS = [
    'a', ' ', '\\', "'", '"', '\n', '*', '-', ']', '$', '1', "''", "\\'",
    '/', '[', 'a.',
]


def probes(quick=False):
    """(prefix, unit) pairs; an input is the prefix, then the unit repeated."""
    out = [('', u) for u in UNITS]
    if not quick:
        out += [(p, f) for p in PREFIXES for f in FILLERS]
    return out


def build(prefix, unit, size):
    return prefix + unit * max(1, size // len(unit))


def best_ms(fn, text, repeat=1):
    best = math.inf
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn(text)
        best = min(best, time.perf_counter() - t0)
    return best * 1000


def grows(fn, prefix, unit, size, measure=best_ms):
    """Times at 1x, 4x and 16x if `fn` grows super-linearly, else None."""
    small = measure(fn, build(prefix, unit, size), 2)
    big = measure(fn, build(prefix, unit, 4 * size), 1)
    if big < MIN_MS or big <= SUSPECT_RATIO * small:
        return None
    # Confirm one size up, on the best times of several rounds: a slowdown of
    # the machine is gone in a later round, super-linear growth is not.
    bigger = math.inf
    for _ in range(CONFIRM_ROUNDS):
        big = min(big, measure(fn, build(prefix, unit, 4 * size), 2))
        if big < MIN_MS:
            return None
        bigger = min(bigger, measure(fn, build(prefix, unit, 16 * size), 2))
        if bigger <= RATIO_LIMIT * big:
            return None
    return small, big, bigger


def label(rx):
    """A readable name for a lexer rule."""
    pattern = getattr(rx, 'pattern', None)  # QuotedString
    if pattern is None:
        pattern = getattr(getattr(rx, '__self__', None), 'pattern', None)
    return pattern if pattern is not None else type(rx).__name__


def rules(lexer):
    """(label, factory) per rule; a factory returns a match function."""
    out = []
    for rx, _ in lexer._SQL_REGEX:
        if hasattr(rx, 'fresh'):
            out.append((label(rx), rx.fresh))
        else:
            out.append((label(rx), lambda rx=rx: rx))
    return out


def lexers(names):
    """{lexer key: [dialect names]}, merging lexers with the same rules."""
    out = {}
    for name in names:
        lexer = Lexer.for_dialect(name)
        key = (lexer._delimiter_command is not None,
               *((label(rx), str(tt)) for rx, tt in lexer._SQL_REGEX))
        out.setdefault(key, (lexer, []))[1].append(name)
    return list(out.values())


def audit(lexer, size, pairs, measure=best_ms):
    """Findings for one lexer: (what, prefix, unit, times)."""
    found = []
    for name, factory in rules(lexer):
        def match_once(text, factory=factory):
            factory()(text, 0)
        for prefix, unit in pairs:
            times = grows(match_once, prefix, unit, size, measure)
            if times:
                found.append((f'rule {name!r}', prefix, unit, times))

    def lex(text):
        for _ in lexer.get_tokens(text):
            pass
    for prefix, unit in pairs:
        times = grows(lex, prefix, unit, size, measure)
        if times:
            found.append(('tokenize', prefix, unit, times))
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--size', type=int, default=1000,
                    help='smallest input length in characters (default: 1000)')
    ap.add_argument('--dialect', action='append',
                    help="audit only this dialect; 'default' for the lexer "
                         'without a dialect (repeatable)')
    ap.add_argument('--quick', action='store_true',
                    help='repeated units only, without prefixes')
    a = ap.parse_args(argv)

    names = a.dialect or ['default', *dialects.available()]
    names = [None if n == 'default' else n for n in names]
    failed = 0
    for lexer, group in lexers(names):
        shown = ', '.join(n or 'default' for n in group)
        t0 = time.perf_counter()
        found = audit(lexer, a.size, probes(a.quick))
        dt = time.perf_counter() - t0
        print(f'{shown}: {len(lexer._SQL_REGEX)} rules, '
              f'{len(probes(a.quick))} inputs, {dt:.1f}s: '
              f'{"SUPER-LINEAR" if found else "linear"}')
        for what, prefix, unit, (t1, t4, t16) in found:
            print(f'  {what} on {prefix!r} + {unit!r} * n: '
                  f'{t1:.1f} / {t4:.1f} / {t16:.1f} ms at 1x / 4x / 16x')
        failed += len(found)
    if failed:
        print(f'FAILED: {failed} super-linear case(s)', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
