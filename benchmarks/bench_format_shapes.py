"""Formatting and parsing benchmark for long generated statements.

Measures ``format(sql, reindent=True)`` and ``reindent_aligned`` on long
CASE expressions, select lists, AND chains and INSERT ... VALUES rows,
and ``parse()`` on statements far past sqlparse 0.6.1's 10,000-token
grouping limit. The reindent filters looked tokens up from the start of
their group (``TokenList.token_index``) and copied the tokens before the
current one to measure the line, which made them quadratic in the length
of a list.

Not measured: ``reindent`` on long lists of tuples, e.g.
``IN ((1, 2), (1, 3), ...)``. Each wrapped tuple is aligned under the
column where it starts, so the output itself grows with the square of the
list's length. ``format()`` keeps the 0.6.1 grouping limits for that
reason.

Run with:  python benchmarks/bench_format_shapes.py
"""

import sys
from functools import partial

from _harness import Vector, main

import sqlparser

# Limits off: they are policy, not a property of the code measured here.
NO_LIMITS = {'max_grouping_depth': None, 'max_grouping_tokens': None}
reindent = partial(sqlparser.format, reindent=True, **NO_LIMITS)
aligned = partial(sqlparser.format, reindent_aligned=True, **NO_LIMITS)
parse = partial(sqlparser.parse, **NO_LIMITS)


def case_whens(n):
    whens = ' '.join(f'WHEN x = {i} THEN {i}' for i in range(n))
    return f'SELECT CASE {whens} END FROM t'


def select_list(n):
    return 'SELECT ' + ', '.join(f'c{i} AS a{i}' for i in range(n)) + ' FROM t'


def and_chain(n):
    return 'SELECT * FROM t WHERE ' + ' AND '.join(
        f'c{i} = {i}' for i in range(n))


def insert_values(n):
    return 'INSERT INTO t (a, b, c) VALUES ' + ', '.join(
        f"({i}, 'x{i}', NULL)" for i in range(n))


SIZES = (500, 1000, 2000, 4000)
VECTORS = [
    Vector('reindent CASE', case_whens, SIZES, reindent),
    Vector('reindent select list', select_list, SIZES, reindent),
    Vector('reindent AND chain', and_chain, SIZES, reindent),
    Vector('reindent INSERT VALUES', insert_values, SIZES, reindent),
    Vector('reindent_aligned CASE', case_whens, SIZES, aligned),
    Vector('reindent_aligned select list', select_list, SIZES, aligned),
    Vector('parse INSERT VALUES', insert_values, (2500, 5000, 10000, 20000),
           parse),
]

if __name__ == '__main__':
    sys.exit(main('format shapes', VECTORS,
                  note='sqlparser.format / sqlparser.parse',
                  argv=sys.argv[1:]))
