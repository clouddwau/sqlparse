"""Dialect statement splitting benchmark.

Measures ``split(sql, dialect=...)`` on scripts that exercise each rule of
the dialect splitter: T-SQL statements without terminators, GO batches,
one long T-SQL statement whose keywords all continue it, a PL/SQL block
that runs to its '/' line, and BTEQ dot-commands. The splitter looks one
significant token ahead, so long runs of whitespace or comments are
buffered once, not rescanned.

Run with:  python benchmarks/bench_split_dialects.py
"""

import sys
from functools import partial

from _harness import Vector, main

import sqlparser

tsql = partial(sqlparser.split, dialect='tsql')
oracle = partial(sqlparser.split, dialect='oracle')
bteq = partial(sqlparser.split, dialect='teradata-bteq')


def no_terminators(n):
    return '\n'.join(f'INSERT INTO t (a) SELECT {i} FROM s' for i in range(n))


def go_batches(n):
    return '\n'.join(f'UPDATE t SET a = {i}\nGO' for i in range(n))


def continuing_keywords(n):
    return 'SELECT 1 ' + ' '.join(f'UNION ALL SELECT {i}' for i in range(n))


def plsql_block(n):
    body = '\n'.join(f'  UPDATE t SET a = {i};' for i in range(n))
    return f'BEGIN\n{body}\nEND;\n/\n'


def comment_runs(n):
    return 'SELECT 1\n' + '-- c\n' * n + 'SELECT 2'


def dot_commands(n):
    return '\n'.join(f'.SET WIDTH {i}\nSEL {i};' for i in range(n))


SIZES = (1000, 2000, 4000, 8000)
VECTORS = [
    Vector('tsql without terminators', no_terminators, SIZES, tsql),
    Vector('tsql GO batches', go_batches, SIZES, tsql),
    Vector('tsql one long statement', continuing_keywords, SIZES, tsql),
    Vector('tsql comment runs', comment_runs, (5000, 10000, 20000, 40000),
           tsql),
    Vector('oracle PL/SQL block', plsql_block, SIZES, oracle),
    Vector('bteq dot-commands', dot_commands, SIZES, bteq),
]

if __name__ == '__main__':
    sys.exit(main('dialect splitting', VECTORS,
                  note='sqlparser.split(dialect=...)', argv=sys.argv[1:]))
