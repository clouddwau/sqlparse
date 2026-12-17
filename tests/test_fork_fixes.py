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


# --- statement splitting -----------------------------------------------------

@pytest.mark.parametrize('dialect', [None, 'bigquery'])
@pytest.mark.parametrize('prefix', ['', 'CREATE PROCEDURE p() '])
@pytest.mark.parametrize('gap', [' ', '  ', '\t', '\n', ' \r\n '])
@pytest.mark.parametrize('opening, closing', [
    ('IF a THEN', 'IF'),
    ('FOR r IN (SELECT 1) DO', 'FOR'),
    ('WHILE a DO', 'WHILE'),
    ('LOOP', 'LOOP'),
    ('CASE WHEN a THEN', 'CASE'),
])
def test_split_closing_keyword_with_extra_whitespace(dialect, prefix, gap,
                                                     opening, closing):
    # sqlparse PR #936: "END  IF" lexes as one keyword with both spaces in
    # it, so it did not close the IF and the rest of the script became part
    # of the block.
    block = (f'{prefix}BEGIN\n'
             f'  {opening}\n'
             "    SELECT 'END  IF';\n"
             f'  END{gap}{closing};\n'
             'END;')
    text = block + '\nSELECT 2;\nSELECT 3;'
    assert sqlparser.split(text, dialect=dialect) == [
        block, 'SELECT 2;', 'SELECT 3;']


@pytest.mark.parametrize('dialect', [None, 'oracle', 'snowflake'])
@pytest.mark.parametrize('operator', ['||', '+', '-', '*', '/'])
@pytest.mark.parametrize('comment', ['--note; more', '-- note; more'])
def test_split_comment_right_after_operator(dialect, operator, comment):
    # sqlparse PR #916: the operator regex took the "--" too, so the
    # comment's text was lexed as SQL and its ";" ended the statement.
    first = f"SELECT 'a' {operator}{comment}\n'b';"
    assert sqlparser.split(first + '\nSELECT 2;', dialect=dialect) == [
        first, 'SELECT 2;']


@pytest.mark.parametrize('text, operator, ctype', [
    ('select 1 ||--note\r\n2', '||', T.Comment.Single),
    ('select 1 ||-- note\n2', '||', T.Comment.Single),
    ('select 1 +-- note\n2', '+', T.Comment.Single),
    ('select 1 +# note\r2', '+', T.Comment.Single),
    ('select 1 +/* note */2', '+', T.Comment.Multiline),
    ('select 1 #--note\n2', '#', T.Comment.Single),
    ('select 1+--+ hint\n2', '+', T.Comment.Single.Hint),
    ('select 1+# + hint\n2', '+', T.Comment.Single.Hint),
    ('select 1+/*+ hint */2', '+', T.Comment.Multiline.Hint),
])
def test_comment_right_after_operator_tokens(text, operator, ctype):
    toks = [(t.ttype, t.value) for t in sqlparser.parse(text)[0].flatten()]
    assert (T.Operator, operator) in toks
    assert any(tt is ctype for tt, _ in toks)


@pytest.mark.parametrize('text, operator', [
    ('select a ||| b', '|||'),
    ('select a +- 1', '+-'),
    ('select a #- b', '#-'),
    ('select a / * b', '/'),  # not a comment: a space between / and *
    # An unclosed "/*" is not a comment; "+" stops before it, and the "/"
    # is an operator of its own (0.6.1 lexed "+/").
    ('select 1 +/* never closed', '/'),
])
def test_operators_without_comments_unchanged(text, operator):
    toks = [(t.ttype, t.value) for t in sqlparser.parse(text)[0].flatten()]
    assert (T.Operator, operator) in toks


@pytest.mark.parametrize('dialect', [None, 'redshift'])
@pytest.mark.parametrize('begin', [
    'BEGIN READ WRITE;',
    'BEGIN READ ONLY;',
    'BEGIN ISOLATION LEVEL SERIALIZABLE;',
    'BEGIN ISOLATION LEVEL SERIALIZABLE READ ONLY;',
    'begin\n  read write;',
])
def test_split_begin_with_transaction_mode(dialect, begin):
    # sqlparse PR #844: BEGIN followed by a transaction mode opened a block,
    # so the statements after it were swallowed.
    text = f'{begin}\nDELETE FROM t WHERE a = 1;\nINSERT INTO t SELECT 1;\nEND;'
    assert sqlparser.split(text, dialect=dialect) == [
        begin, 'DELETE FROM t WHERE a = 1;', 'INSERT INTO t SELECT 1;',
        'END;']


@pytest.mark.parametrize('dialect', [None, 'bigquery', 'snowflake'])
def test_split_begin_block_still_a_block(dialect):
    block = 'BEGIN\n  SELECT 1;\n  SELECT 2;\nEND;'
    assert sqlparser.split(block + '\nSELECT 3;', dialect=dialect) == [
        block, 'SELECT 3;']


# --- statements split without ";" keep a separator ---------------------------

@pytest.mark.parametrize('option', ['reindent_aligned', 'strip_whitespace',
                                    'reindent'])
@pytest.mark.parametrize('dialect', ['tsql', 'synapse-dedicated',
                                     'azure-sql'])
@pytest.mark.parametrize('sql_text', ['select 1 select 2',
                                      'select 1\nselect 2',
                                      'select 1   \n\n  select 2'])
def test_format_dialect_keeps_unterminated_statements_apart(
        option, dialect, sql_text):
    out = sqlparser.format(sql_text, dialect=dialect, **{option: True})
    assert out.split() == ['select', '1', 'select', '2']


def test_format_tsql_reindent_aligned_issue():
    assert sqlparser.format('select 1 select 2', reindent_aligned=True,
                            dialect='tsql') == 'select 1 select 2'


def test_format_dialect_line_comment_ends_with_newline():
    out = sqlparser.format('select 1 -- c\nselect 2', strip_whitespace=True,
                           dialect='tsql')
    assert out == 'select 1 -- c\nselect 2'


def test_format_dialect_no_extra_separator_after_semicolon():
    out = sqlparser.format('select 1; select 2', reindent_aligned=True,
                           dialect='tsql')
    assert out == 'select 1;select 2'


def test_format_without_dialect_unchanged():
    f = sqlparser.format
    assert f('select 1 select 2', reindent_aligned=True) == 'select 1 select 2'
    assert f('select 1; select 2', reindent_aligned=True) == 'select 1;select 2'
    assert f('select 1 select 2', reindent=True) == 'select 1\nselect 2'
