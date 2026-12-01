"""Fixes the fork makes to sqlparse 0.6.1 bugs, with or without a dialect."""
import pytest

import sqlparser
from sqlparser import sql
from sqlparser import tokens as T
from sqlparser.engine import grouping
from sqlparser.utils import skip_between


# --- bytes input -------------------------------------------------------------

def test_bytes_fallback_does_not_decode_escape_sequences():
    # Not valid UTF-8 (0xff), so the latin-1 fallback is used. The old
    # 'unicode-escape' fallback decoded the \x27 text into a quote, which
    # closed the string early and produced a second statement: DROP TABLE.
    data = b"SELECT 'x\\x27; DROP TABLE t; --' \xff"
    stmts = sqlparser.split(data)
    assert len(stmts) == 1
    assert stmts[0] == "SELECT 'x\\x27; DROP TABLE t; --' \xff"
    assert [s.get_type() for s in sqlparser.parse(data)] == ['SELECT']


def test_bytes_fallback_keeps_every_byte():
    data = bytes(range(256))
    tokens = list(sqlparser.lexer.tokenize(data))
    assert ''.join(v for _, v in tokens) == data.decode('latin-1')


def test_bytes_utf8_and_explicit_encoding_unchanged():
    assert sqlparser.split('SELECT \'é\';'.encode()) == ["SELECT 'é';"]
    data = 'SELECT \'é\';'.encode('cp1252')
    assert sqlparser.split(data, encoding='cp1252') == ["SELECT 'é';"]


# --- Function.get_window -----------------------------------------------------

def test_get_window_without_over_is_none():
    # sqlparse PR #866
    func = sqlparser.parse('foo(x)')[0].tokens[0]
    assert isinstance(func, sql.Function)
    assert func.get_window() is None
    func = sqlparser.parse('foo(x) OVER (PARTITION BY y)')[0].tokens[0]
    assert isinstance(func.get_window(), sql.Parenthesis)


# --- BETWEEN chains in the reindent filters ----------------------------------

def _recursive_reference(tlist, m, idx=-1):
    tidx, token = tlist.token_next_by(m=m, idx=idx)
    if token and token.normalized == 'BETWEEN':
        tidx, token = _recursive_reference(tlist, m, tidx)
        if token and token.normalized == 'AND':
            tidx, token = _recursive_reference(tlist, m, tidx)
    return tidx, token


@pytest.mark.parametrize('text', [
    'SELECT * FROM t WHERE a BETWEEN 1 AND 2 AND b = 1 OR c BETWEEN 3 AND 4',
    'SELECT * FROM t WHERE a BETWEEN 1 AND 2',
    'SELECT * FROM t WHERE a BETWEEN 1 BETWEEN 2 AND 3 AND 4 AND x',
    'SELECT * FROM t WHERE a BETWEEN',
    'SELECT * FROM t WHERE a AND b OR c',
])
def test_skip_between_matches_the_recursive_version(text):
    m = (T.Keyword, ('FROM', 'AND', 'OR', 'BETWEEN'), True)
    for tlist in sqlparser.parse(text)[0].get_sublists():
        idx, got, want = -1, [], []
        while True:
            idx, tok = skip_between(tlist, m, idx)
            got.append(idx)
            if tok is None:
                break
        idx = -1
        while True:
            idx, tok = _recursive_reference(tlist, m, idx)
            want.append(idx)
            if tok is None:
                break
        assert got == want


@pytest.mark.parametrize('option', ['reindent', 'reindent_aligned'])
def test_long_between_chain_formats(monkeypatch, option):
    # sqlparse PR #873: the recursive helper hit the recursion limit.
    monkeypatch.setattr(grouping, 'MAX_GROUPING_TOKENS', None)
    text = 'SELECT * FROM t WHERE x ' + ' '.join(
        f'BETWEEN {i} AND {i + 1}' for i in range(1500))
    with pytest.raises(RecursionError):
        where = sqlparser.parse(text)[0].tokens[-1]
        _recursive_reference(where, (T.Keyword, ('AND', 'BETWEEN'), True))
    out = sqlparser.format(text, **{option: True})
    assert out.count('BETWEEN') == 1500
