"""Property-based tests: any input, any dialect, no crash and no lost text.

The inputs mix SQL fragments that exercise the lexer's and the grouping
engine's corners (quotes, escapes, comments, brackets, CASE, operators)
with arbitrary text. Set HYPOTHESIS_PROFILE=fuzz for a long run.
"""
import os

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import sqlparser
from sqlparser import dialects, sql
from sqlparser.exceptions import SQLParseError
from sqlparser.lexer import tokenize

settings.register_profile(
    'default', max_examples=150, deadline=None,
    suppress_health_check=[HealthCheck.too_slow])
settings.register_profile(
    'fuzz', max_examples=20_000, deadline=None,
    suppress_health_check=[HealthCheck.too_slow])
settings.load_profile(os.environ.get('HYPOTHESIS_PROFILE', 'default'))

FRAGMENTS = [
    # keywords and clauses
    'SELECT', 'FROM', 'WHERE', 'AS', 'JOIN', 'LEFT JOIN', 'ON', 'USING',
    'GROUP BY', 'ORDER BY', 'HAVING', 'LIMIT', 'UNION ALL', 'WITH', 'IN',
    'NOT', 'IS', 'NULL', 'AND', 'OR', 'BETWEEN', 'LIKE', 'CASE', 'WHEN',
    'THEN', 'ELSE', 'END', 'INSERT INTO', 'VALUES', 'UPDATE', 'SET',
    'DELETE', 'MERGE', 'CREATE TABLE', 'CREATE OR REPLACE VIEW', 'DROP',
    'BEGIN', 'COMMIT', 'IF', 'FOR', 'LOOP', 'DECLARE', 'GO', 'OVER',
    'PARTITION BY', 'ASC', 'DESC', 'DISTINCT', 'EXISTS', 'CAST', 'COUNT',
    # statement starts and ends (dialect splitting)
    'GO 2', '\nGO\n', '\n/\n', '\n.X ', 'CREATE PROCEDURE', 'PROC',
    'OR ALTER', 'TRUNCATE', 'EXEC', 'DENY', 'RAISERROR', 'RENAME', 'TRAN',
    'TRY', 'CATCH', 'ELSE', 'THEN', 'REFERENCES', 'ROWS', 'FETCH',
    'DELIMITER', '\nDELIMITER //\n', 'DELIMITER $$\n', '\nDELIMITER ;\n',
    "delimiter 'a' ", ';;', '/*!50003 a */', 'BEGIN LOADING',
    # names, numbers, literals
    't', 'a', 'b.c', 'x1', '*', 'a.*', '1', '1.5', '1e3', '.5', '0x1F',
    "'s'", "''", '"q"', '`b`', '[n]', "N'u'", "E'e'", "q'[o]'", "r'r'",
    "'''t'''", '"""t"""', '$$d$$', '$a$d$a$', 'X\'0A\'',
    # pieces of literals and comments
    "'", '"', '`', '[', ']', '\\', "\\'", "''''", '$$', '$a$',
    '--', '-- c\n', '/*', '*/', '/* c */', '#', '# c\n', '//', '/*+ h */',
    # punctuation and operators
    '(', ')', ',', ';', '.', ':', '::', '=', '<', '>', '<=', '<>', '!=',
    '+', '-', '/', '%', '||', '&', '&&', '|', '^', '~', '?', '%s', ':v',
    '@v', '@@v', '#t', '##t', '&v', '${v}', '{', '}', '=>', '->', '->>',
    # whitespace
    ' ', '  ', '\t', '\n', '\r\n', '\r',
]

piece = st.one_of(st.sampled_from(FRAGMENTS), st.text(max_size=3))
sql_text = st.lists(piece, max_size=40).map(' '.join) | st.lists(
    piece, max_size=40).map(''.join)
dialect = st.sampled_from([None, *dialects.available()])


def _walk(tlist):
    stack = [tlist]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(t for t in node.tokens if t.is_group)


def _use_api(stmt):
    """Call the accessors lineage tools use on every group."""
    stmt.get_type()
    for node in _walk(stmt):
        node.token_first()
        node.get_real_name()
        node.get_alias()
        node.get_parent_name()
        if isinstance(node, sql.Identifier):
            node.get_typecast()
            node.get_ordering()
            node.is_wildcard()
            list(node.get_array_indices())
        if isinstance(node, sql.IdentifierList):
            list(node.get_identifiers())
        if isinstance(node, sql.Function):
            list(node.get_parameters())
            node.get_window()
        if isinstance(node, sql.Case):
            node.get_cases()
        if isinstance(node, sql.Comparison):
            node.left, node.right  # noqa: B018


@given(sql_text, dialect)
def test_tokenize_keeps_every_character(text, dialect):
    assert ''.join(v for _, v in tokenize(text, dialect=dialect)) == text


@given(sql_text, dialect)
def test_parse_keeps_every_character(text, dialect):
    try:
        stmts = sqlparser.parse(text, dialect=dialect)
    except SQLParseError:
        return
    # As in sqlparse 0.6.1, a last statement of only whitespace is dropped.
    joined = ''.join(str(s) for s in stmts)
    assert text.startswith(joined)
    assert not text[len(joined):].strip()
    for stmt in stmts:
        assert ''.join(t.value for t in stmt.flatten()) == str(stmt)
        _use_api(stmt)


@given(sql_text, dialect, st.booleans())
def test_split_parts_are_in_order(text, dialect, strip_semicolon):
    rest = text
    for part in sqlparser.split(text, dialect=dialect,
                                strip_semicolon=strip_semicolon):
        if not part:
            # As in sqlparse 0.6.1: a statement that is only ';' is empty
            # once the semicolon is stripped.
            assert strip_semicolon
            continue
        pos = rest.find(part)
        assert pos >= 0, (part, rest)
        rest = rest[pos + len(part):]


format_options = st.fixed_dictionaries({}, optional={
    'keyword_case': st.sampled_from(['upper', 'lower', 'capitalize']),
    'identifier_case': st.sampled_from(['upper', 'lower', 'capitalize']),
    'strip_comments': st.booleans(),
    'strip_whitespace': st.booleans(),
    'use_space_around_operators': st.booleans(),
    'reindent': st.booleans(),
    'reindent_aligned': st.booleans(),
    'indent_after_first': st.booleans(),
    'indent_tabs': st.booleans(),
    'indent_width': st.integers(1, 8),
    'wrap_after': st.integers(0, 40),
    'comma_first': st.booleans(),
    'compact': st.booleans(),
    'indent_columns': st.booleans(),
    'truncate_strings': st.integers(1, 10),
    # right_margin is left out: its filter is an unfinished upstream stub
    # that raises NotImplementedError, and it isn't documented.
    'output_format': st.sampled_from(['sql', 'python', 'php']),
})


@given(sql_text, dialect, format_options)
def test_format_only_raises_parse_errors(text, dialect, options):
    try:
        out = sqlparser.format(text, dialect=dialect, **options)
    except SQLParseError:
        return
    assert isinstance(out, str)


@pytest.mark.parametrize('data', [b'', b'\xff\xfe', bytes(range(256))])
def test_bytes_input(data):
    text = data.decode('latin-1')
    for d in (None, *dialects.available()):
        joined = ''.join(str(s) for s in sqlparser.parse(data, dialect=d))
        assert text.startswith(joined)
        assert not text[len(joined):].strip()
