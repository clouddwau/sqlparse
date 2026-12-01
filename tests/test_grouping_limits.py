"""Grouping limits per entry point and per call, and deep trees."""
import random
import threading

import pytest

import sqlparser
from sqlparser import sql
from sqlparser.engine import grouping
from sqlparser.exceptions import SQLParseError

TOKENS = 'Maximum number of tokens exceeded'
DEPTH = 'Maximum grouping depth exceeded'


def insert_rows(n):
    return 'INSERT INTO t (a, b, c) VALUES ' + ', '.join(
        f"({i}, 'x{i}', NULL)" for i in range(n))


def plus_chain(n):
    return 'SELECT ' + ' + '.join(f'c{i}' for i in range(n)) + ' FROM t'


def nested_parens(n):
    return 'SELECT ' + '(' * n + '1' + ')' * n


def depth(tlist):
    best, stack = 0, [(tlist, 0)]
    while stack:
        node, d = stack.pop()
        best = max(best, d)
        stack.extend((t, d + 1) for t in node.tokens if t.is_group)
    return best


# --- defaults ----------------------------------------------------------------

def test_parse_takes_a_large_insert_that_format_refuses():
    text = insert_rows(1500)  # more than 10,000 tokens in one group
    stmt = sqlparser.parse(text)[0]
    assert str(stmt) == text
    assert stmt.get_type() == 'INSERT'
    with pytest.raises(SQLParseError, match=TOKENS):
        sqlparser.format(text, reindent=True)


def test_parse_takes_a_long_operator_chain_that_format_refuses():
    text = plus_chain(150)  # nests one Operation per term
    stmt = sqlparser.parse(text)[0]
    assert str(stmt) == text
    assert depth(stmt) > grouping.MAX_GROUPING_DEPTH
    with pytest.raises(SQLParseError, match=DEPTH):
        sqlparser.format(text, reindent=True)


def test_parse_still_has_a_depth_limit():
    with pytest.raises(SQLParseError, match=r'depth exceeded \(250\)'):
        sqlparser.parse(nested_parens(300))


def test_deep_tree_round_trips():
    # Just inside the parse depth limit. str() and flatten() don't recurse,
    # so they work at any depth grouping allows.
    for text in (nested_parens(240), plus_chain(240)):
        stmt = sqlparser.parse(text)[0]
        assert str(stmt) == text
        assert ''.join(t.value for t in stmt.flatten()) == text


# --- per call ----------------------------------------------------------------

@pytest.mark.parametrize('call', [
    lambda text, **kw: sqlparser.parse(text, **kw),
    lambda text, **kw: list(sqlparser.parsestream(text, **kw)),
    lambda text, **kw: sqlparser.format(text, reindent=True, **kw),
])
def test_limits_per_call(call):
    with pytest.raises(SQLParseError, match=r'tokens exceeded \(50\)'):
        call(insert_rows(20), max_grouping_tokens=50)
    with pytest.raises(SQLParseError, match=r'depth exceeded \(5\)'):
        call(nested_parens(10), max_grouping_depth=5)
    # None turns a limit off.
    call(insert_rows(1500), max_grouping_tokens=None)
    call(nested_parens(150), max_grouping_depth=None)


def test_module_limits_still_apply_where_documented(monkeypatch):
    # sqlparse 0.6.1 code sets the module constants; format() and the
    # group_* functions still read them, parse() reads PARSE_*.
    monkeypatch.setattr(grouping, 'MAX_GROUPING_TOKENS', None)
    sqlparser.format(insert_rows(1500), reindent=True)
    monkeypatch.setattr(grouping, 'MAX_GROUPING_TOKENS', 50)
    with pytest.raises(SQLParseError, match=TOKENS):
        sqlparser.format(insert_rows(20), reindent=True)
    stmt, = sqlparser.engine.FilterStack().run(insert_rows(20))  # ungrouped
    with pytest.raises(SQLParseError, match=TOKENS):
        grouping.group_parenthesis(stmt)
    monkeypatch.setattr(grouping, 'PARSE_MAX_GROUPING_TOKENS', 50)
    with pytest.raises(SQLParseError, match=TOKENS):
        sqlparser.parse(insert_rows(20))


def test_limits_do_not_outlive_the_call():
    with pytest.raises(SQLParseError):
        sqlparser.parse(insert_rows(20), max_grouping_tokens=50)
    assert grouping._limits.get() is None
    gen = sqlparser.parsestream('SELECT 1; SELECT 2', max_grouping_tokens=50)
    next(gen)
    # Suspended between statements: the caller sees no limits set.
    assert grouping._limits.get() is None
    assert len(list(gen)) == 1


def test_limits_are_per_thread():
    errors, barrier = [], threading.Barrier(8)

    def work(i):
        try:
            barrier.wait()
            for _ in range(20):
                # The same statement fails under the low limit in one
                # thread and parses under the default one in the other.
                if i % 2:
                    with pytest.raises(SQLParseError):
                        sqlparser.parse(insert_rows(60),
                                        max_grouping_tokens=50)
                else:
                    sqlparser.parse(insert_rows(60))
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []


def test_filter_stack_defaults_to_module_limits():
    stack = sqlparser.engine.FilterStack()
    assert stack.max_grouping_depth is grouping.DEFAULT
    assert repr(grouping.DEFAULT) == 'DEFAULT'


# --- TokenList internals the limits rely on ----------------------------------

def _flatten_reference(tlist):
    for token in tlist.tokens:
        if token.is_group:
            yield from _flatten_reference(token)
        else:
            yield token


@pytest.mark.parametrize('text', [
    'SELECT a, b FROM t WHERE (x = 1 OR y IN (1, 2)) AND z',
    'SELECT CASE WHEN a THEN (SELECT 1) ELSE f(g(h(1))) END',
    '',
    '()',
])
def test_flatten_matches_the_recursive_version(text):
    for stmt in sqlparser.parse(text):
        assert list(stmt.flatten()) == list(_flatten_reference(stmt))


def test_token_index_finds_tokens_by_identity_in_any_order():
    stmt = sqlparser.parse('SELECT ' + ', '.join(['x'] * 600))[0]
    tlist = stmt.tokens[-1]  # IdentifierList: many tokens with equal values
    assert isinstance(tlist, sql.IdentifierList)
    tokens = list(tlist.tokens)
    order = list(range(len(tokens)))
    random.Random(1).shuffle(order)
    for i in order + sorted(order) + sorted(order, reverse=True):
        assert tlist.token_index(tokens[i]) == i
        assert tlist.token_index(tokens[i], i) == i
    with pytest.raises(ValueError):
        tlist.token_index(tokens[5], 6)
    with pytest.raises(ValueError):
        tlist.token_index(sql.Token(None, 'x'))
