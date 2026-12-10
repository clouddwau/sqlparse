"""Throughput benchmark: absolute parse() and format() times.

The bench_*.py scripts check how time grows with input size. This one
measures how long typical large statements take, for comparing a change
against main on the same machine. It is not run by `make benchmark` and
has no pass/fail threshold: timings depend on the host.

Run with:  python benchmarks/throughput.py [--repeat N]

To compare two checkouts, run it in each and compare the columns.
"""

import argparse
import sys
import time

import sqlparser


def values_rows(n):
    rows = ', '.join(f"({i}, 'x{i}', {i}.5)" for i in range(n))
    return f'INSERT INTO t (a, b, c) VALUES {rows}'


def wide_select(n):
    cols = ', '.join(f'COALESCE(t.c{i}, 0) AS a{i}' for i in range(n))
    return (f'SELECT {cols} FROM t JOIN u ON t.id = u.id '
            'WHERE t.x > 1 AND u.y IN (1, 2, 3)')


def union_where(n):
    return ' UNION ALL '.join(f'SELECT a FROM t{i} WHERE b = {i}'
                              for i in range(n))


def tsql_procedure(n):
    body = '\n'.join(f'  IF @x = {i} BEGIN UPDATE t SET a = {i} '
                     'WHERE id = @id; END' for i in range(n))
    return f'CREATE PROCEDURE p AS BEGIN\n{body}\nEND'


# name, SQL, dialect, whether to time format(reindent=True) too
CASES = [
    ('INSERT 1,500 rows', values_rows(1500), None, False),
    ('SELECT 400 columns', wide_select(400), None, True),
    ('300 x UNION ALL WHERE', union_where(300), None, True),
    ('T-SQL procedure, 300 IFs', tsql_procedure(300), 'tsql', True),
]


def best_ms(fn, repeat):
    best = float('inf')
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best * 1000


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--repeat', type=int, default=7,
                    help='runs per measurement; the best is shown')
    args = ap.parse_args(argv)
    print(f'sqlparser {sqlparser.__version__}, Python '
          f'{sys.version.split()[0]}, best of {args.repeat}')
    print(f'{"":26}  {"parse":>9}  {"format":>9}')
    for name, sql, dialect, fmt in CASES:
        parse = best_ms(lambda: sqlparser.parse(sql, dialect=dialect),
                        args.repeat)
        line = f'{name:26}  {parse:6.1f} ms'
        if fmt:
            f = best_ms(lambda: sqlparser.format(sql, reindent=True,
                                                 dialect=dialect),
                        args.repeat)
            line += f'  {f:6.1f} ms'
        print(line)
    return 0


if __name__ == '__main__':
    sys.exit(main())
