"""Tests for sqlparser.serialize (parse trees as dicts and JSON)."""
import json

import pytest

import sqlparser
from sqlparser import serialize


def leaves(d):
    stack = [d]
    while stack:
        node = stack.pop()
        if 'tokens' in node:
            stack.extend(reversed(node['tokens']))
        else:
            yield node


def test_to_dict_of_a_statement():
    sql = 'SELECT a AS b FROM t'
    d = serialize.to_dict(sqlparser.parse(sql)[0])
    assert d['class'] == 'Statement'
    assert d['type'] == 'SELECT'
    assert (d['start'], d['end']) == (0, len(sql))
    assert d['tokens'][0] == {'ttype': 'Keyword.DML', 'value': 'SELECT',
                              'start': 0, 'end': 6}
    ident = d['tokens'][2]
    assert ident['class'] == 'Identifier'
    assert 'value' not in ident and 'type' not in ident
    assert sql[ident['start']:ident['end']] == 'a AS b'
    for leaf in leaves(d):
        assert sql[leaf['start']:leaf['end']] == leaf['value']


def test_to_dict_of_a_leaf():
    tok = sqlparser.parse('x')[0].tokens[0].tokens[0]
    assert serialize.to_dict(tok, start=5) == {
        'ttype': 'Name', 'value': 'x', 'start': 5, 'end': 6}


def test_offsets_run_across_statements():
    sql = 'SELECT 1; -- one\nUPDATE t SET a = 2;'
    ds = serialize.statements_to_dicts(sqlparser.parse(sql))
    assert [d['type'] for d in ds] == ['SELECT', 'UPDATE']
    assert ds[1]['start'] == ds[0]['end']
    assert ds[-1]['end'] == len(sql)
    for d in ds:
        for leaf in leaves(d):
            assert sql[leaf['start']:leaf['end']] == leaf['value']


def test_utf16_offsets():
    sql = "SELECT '\U0001F600' AS e, 'é' AS f"
    d = serialize.to_dict(sqlparser.parse(sql)[0], unit='utf16')
    assert d['end'] == len(sql) + 1  # one character outside the BMP
    last = list(leaves(d))[-1]
    assert (last['start'], last['end']) == (len(sql), len(sql) + 1)
    with pytest.raises(ValueError):
        serialize.to_dict(sqlparser.parse(sql)[0], unit='bytes')


def test_deep_tree_without_recursion():
    sql = 'SELECT ' + '(' * 240 + '1' + ')' * 240
    d = serialize.to_dict(sqlparser.parse(sql)[0])
    deepest, stack = 0, [(d, 0)]
    while stack:
        node, depth = stack.pop()
        deepest = max(deepest, depth)
        stack.extend((c, depth + 1) for c in node.get('tokens', ()))
    assert deepest > 240
    assert d['end'] == len(sql)


def call(op, sql='', **options):
    return json.loads(serialize.call(json.dumps(
        {'op': op, 'sql': sql, 'options': options})))


def test_call_split_parse_format_info():
    assert call('split', 'SELECT 1\nGO\nSELECT 2', dialect='tsql') == {
        'ok': True, 'result': ['SELECT 1', 'GO', 'SELECT 2']}
    assert call('split', 'SELECT 1;', stripSemicolon=True)['result'] == [
        'SELECT 1']
    parsed = call('parse', "SELECT '\U0001F600'")['result']
    assert parsed[0]['end'] == len("SELECT '\U0001F600'") + 1  # utf16
    parsed = call('parse', "SELECT '\U0001F600'", offsets='codepoint')
    assert parsed['result'][0]['end'] == len("SELECT '\U0001F600'")
    assert call('format', 'select a from t', keywordCase='upper',
                reindent=True)['result'] == 'SELECT a\nFROM t'
    info = call('info')['result']
    assert info['version'] == sqlparser.__version__
    assert 'tsql' in info['dialects']


def test_call_errors():
    out = call('parse', 'SELECT ' + '+'.join('a' * 50), maxGroupingTokens=10)
    assert out == {'ok': False, 'error': 'SQLParseError',
                   'message': 'Maximum number of tokens exceeded (10).'}
    assert call('split', 'x', dialect='nope')['error'] == 'ValueError'
    assert call('split', 'x', reindent=True)['message'] == \
        'unknown option(s): reindent'
    assert call('frobnicate')['error'] == 'ValueError'
    assert json.loads(serialize.call('{}'))['error'] == 'KeyError'
