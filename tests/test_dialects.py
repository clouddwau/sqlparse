"""Per-dialect lexing driven by the bundled ETLAtlas profiles."""
import threading
import time

import pytest

import sqlparser
from sqlparser import dialects
from sqlparser import tokens as T
from sqlparser.lexer import Lexer, tokenize


def lexed(sql, dialect):
    return [(t, v) for t, v in tokenize(sql, dialect=dialect)
            if t not in T.Whitespace and t is not T.Newline]


def strings(sql, dialect):
    return [v for t, v in tokenize(sql, dialect=dialect)
            if t in T.String.Single]


# --- profiles ----------------------------------------------------------------

def test_available_lists_etlatlas_ids():
    names = dialects.available()
    for name in ('tsql', 'bigquery', 'snowflake', 'oracle', 'databricks',
                 'teradata', 'redshift', 'postgres', 'mysql', 'spark',
                 'trino'):
        assert name in names
    assert dialects.profiles_version()


def test_aliases_and_case():
    assert dialects.get('MSSQL') is dialects.get('tsql')
    assert dialects.get(' SparkSQL ') is dialects.get('spark')
    assert dialects.get('PostgreSQL') is dialects.get('postgres')


def test_spark_is_not_databricks():
    # An alias of databricks until 0.8.0.
    assert dialects.get('spark')['name'] == 'Apache Spark SQL'
    assert dialects.get('spark') is not dialects.get('databricks')


def test_unknown_dialect_raises_value_error():
    with pytest.raises(ValueError, match='unknown dialect'):
        sqlparser.split('select 1', dialect='nope')
    with pytest.raises(TypeError):
        sqlparser.split('select 1', dialect=42)
    with pytest.raises(ValueError):
        sqlparser.split('select 1', dialect={'name': 'x'})


def test_profile_dict_is_accepted():
    prof = {'lexical': {'string_quotes': ["''"], 'string_escapes': ['\\']}}
    assert strings(r"select 'a\'b'", prof) == [r"'a\'b'"]


def test_dialect_lexers_are_cached():
    assert Lexer.for_dialect('tsql') is Lexer.for_dialect('mssql')
    assert Lexer.for_dialect('tsql') is not Lexer.for_dialect('bigquery')
    assert Lexer.for_dialect(None) is Lexer.get_default_instance()


# --- string escapes ----------------------------------------------------------

def test_default_lexer_keeps_upstream_backslash_behaviour():
    # sqlparse 0.6.1 behaviour, kept for dialect=None: a backslash before a
    # quote escapes it, so the two statements below run together.
    sql = "SELECT 'C:\\', 'x';\nDELETE FROM t WHERE a LIKE '%\\';"
    assert len(sqlparser.split(sql)) == 1


@pytest.mark.parametrize('dialect', ['tsql', 'oracle', 'teradata',
                                     'azure-sql', 'synapse-dedicated'])
def test_doubled_quote_dialects_treat_backslash_as_literal(dialect):
    sql = "SELECT 'C:\\', 'x';\nDELETE FROM t WHERE a LIKE '%\\';"
    assert strings(sql, dialect) == ["'C:\\'", "'x'", "'%\\'"]
    assert sqlparser.split(sql, dialect=dialect) == [
        "SELECT 'C:\\', 'x';", "DELETE FROM t WHERE a LIKE '%\\';"]
    assert strings("SELECT 'it''s'", dialect) == ["'it''s'"]


@pytest.mark.parametrize('dialect', ['bigquery', 'databricks'])
def test_backslash_dialects(dialect):
    sql = "SELECT 'a\\\\', '/', 'can\\'t', \"x \\\" y\""
    assert strings(sql, dialect) == [
        "'a\\\\'", "'/'", "'can\\'t'", '"x \\" y"']


def test_snowflake_allows_both_escapes_and_slash_comments():
    toks = lexed("SELECT 'it''s', 'a\\'b' // note\n, $$x$$ FROM t",
                 'snowflake')
    assert (T.String.Single, "'it''s'") in toks
    assert (T.String.Single, "'a\\'b'") in toks
    assert (T.Comment.Single, '// note\n') in toks
    assert (T.Literal, '$$x$$') in toks


def test_bigquery_quotes_prefixes_and_hash_comments():
    sql = ("SELECT r'x\\'y', b'z', '''tri'ple''', \"\"\"d\"\"\" #c\n"
           "FROM `p.d.t`")
    toks = lexed(sql, 'bigquery')
    for s in ("r'x\\'y'", "b'z'", "'''tri'ple'''", '"""d"""'):
        assert (T.String.Single, s) in toks
    assert (T.Comment.Single, '#c\n') in toks
    assert (T.Name, '`p.d.t`') in toks


def test_bigquery_square_brackets_are_not_identifiers():
    toks = lexed('SELECT [1, 2] AS a', 'bigquery')
    assert (T.Punctuation, '[') in toks
    assert (T.Name, '[1, 2]') in lexed('SELECT [1, 2] AS a', 'tsql')


def test_oracle_q_quotes_and_substitution_variables():
    toks = lexed("SELECT q'[it's]', nQ'{x}', q'!a'b!', &&v FROM dual",
                 'oracle')
    for s in ("q'[it's]'", "nQ'{x}'", "q'!a'b!'"):
        assert (T.String.Single, s) in toks
    assert (T.Name.Placeholder, '&&v') in toks


def test_tsql_prefixes_variables_and_identifiers():
    toks = lexed('SELECT N\'x\', @@ROWCOUNT, @v, [col name], "q""x" '
                 'FROM #t JOIN ##g ON 1=1', 'tsql')
    assert (T.String.Single, "N'x'") in toks
    for name in ('@@ROWCOUNT', '@v', '[col name]', '#t', '##g'):
        assert (T.Name, name) in toks
    assert (T.String.Symbol, '"q""x"') in toks


def test_tsql_hash_is_not_a_comment():
    toks = lexed('SELECT a # b', 'tsql')
    assert not any(t in T.Comment for t, _ in toks)


def test_unrecorded_escapes_keep_default_rule():
    # Redshift's escapes are not recorded in ETLAtlas yet.
    assert 'string_escapes' not in dialects.get('redshift')['lexical']
    assert strings("SELECT 'a\\'b'", 'redshift') == ["'a\\'b'"]


def test_extra_keywords():
    toks = lexed('QUALIFY x', 'teradata')
    assert toks[0][0] in T.Keyword


def test_parse_format_and_split_take_dialect():
    stmt = sqlparser.parse("SELECT 'C:\\' AS p FROM t", dialect='tsql')[0]
    assert stmt.get_type() == 'SELECT'
    out = sqlparser.format("select 'C:\\' as p from t", dialect='tsql',
                           keyword_case='upper')
    assert out == "SELECT 'C:\\' AS p FROM t"


# --- PostgreSQL, MySQL, Spark and Trino ---------------------------------------

def test_postgres_plain_and_escape_strings():
    # A backslash is an ordinary character, except in E'...'.
    sql = r"SELECT 'C:\', E'it\'s', e'a''b\\', name'x' FROM t"
    assert strings(sql, 'postgres') == [
        r"'C:\'", r"E'it\'s'", r"e'a''b\\'", "'x'"]


def test_postgres_dollar_quotes_and_identifiers():
    toks = lexed('SELECT $q$n/a; $$ $q$, "a""b" FROM t', 'postgres')
    assert (T.Literal, '$q$n/a; $$ $q$') in toks
    assert (T.String.Symbol, '"a""b"') in toks


def test_mysql_strings_and_identifiers():
    sql = "SELECT `a b`, \"x\\\"y\", 'it''s', 'it\\'s' # note\nFROM t"
    toks = lexed(sql, 'mysql')
    assert (T.Name, '`a b`') in toks
    assert strings(sql, 'mysql') == ['"x\\"y"', "'it''s'", "'it\\'s'"]
    assert (T.Comment.Single, '# note\n') in toks


@pytest.mark.parametrize('sql, comments', [
    ('SELECT a--1', []),
    ('SELECT a --1', []),
    ('SELECT a -- 1', ['-- 1']),
    ('SELECT a --\t1', ['--\t1']),
    ('SELECT a --\nFROM t', ['--\n']),
    ('SELECT a --', ['--']),
])
def test_mysql_dashes_need_a_space(sql, comments):
    def found(dialect):
        return [v for t, v in lexed(sql, dialect) if t in T.Comment]
    assert found('mysql') == comments
    # Elsewhere the two dashes are enough.
    assert len(found('postgres')) == 1


def test_spark_strings():
    sql = r'''SELECT "say \"hi\"", 'it\'s', r'\d+', `a b` FROM t'''
    assert strings(sql, 'spark') == [
        r'"say \"hi\""', r"'it\'s'", r"r'\d+'"]
    assert (T.Name, '`a b`') in lexed(sql, 'spark')


def test_trino_strings():
    sql = r"SELECT U&'\00E9', X'00', 'C:\', 'it''s', " + '"a""b" FROM t'
    assert strings(sql, 'trino') == [
        r"U&'\00E9'", "X'00'", r"'C:\'", "'it''s'"]
    assert (T.String.Symbol, '"a""b"') in lexed(sql, 'trino')


# --- nested comments ---------------------------------------------------------

NESTED = '/* a /* b; */ c; */'


@pytest.mark.parametrize('dialect', ['postgres', 'spark', 'databricks',
                                     'tsql', 'fabric-warehouse'])
def test_comments_nest(dialect):
    assert lexed(f'{NESTED} SELECT 1', dialect)[0] == (
        T.Comment.Multiline, NESTED)
    assert lexed('/*+ x /* y */ z */ SELECT 1', dialect)[0] == (
        T.Comment.Multiline.Hint, '/*+ x /* y */ z */')
    # Stripped whole, like any other comment.
    nested, plain = (
        sqlparser.format(f'SELECT 1 {c} + 2', dialect=dialect,
                         strip_comments=True) for c in (NESTED, '/* a */'))
    assert nested == plain


@pytest.mark.parametrize('dialect', [None, 'mysql', 'trino', 'oracle'])
def test_comments_do_not_nest(dialect):
    assert lexed(f'{NESTED} SELECT 1', dialect)[0] == (
        T.Comment.Multiline, '/* a /* b; */')


def test_unclosed_nested_comment_ends_at_the_first_closer():
    # The text does not follow the rule, so it is read without nesting.
    sql = '/* see /* below */ SELECT 1; /* x */ SELECT 2;'
    assert sqlparser.split(sql, dialect='postgres') == sqlparser.split(sql)


# --- robustness --------------------------------------------------------------

def _seconds(fn):
    start = time.perf_counter()
    fn()
    return time.perf_counter() - start


@pytest.mark.parametrize('dialect,unit', [
    ('bigquery', "'\\"),
    ('snowflake', "'\\"),
    ('tsql', "x'"),
    ('oracle', "q'["),
    ('bigquery', "'''"),
    ('postgres', "E'\\"),
    ('postgres', '/* '),
    ('postgres', "/* '/*' */* "),
    ('spark', '/*/'),
    ('mysql', '--'),
])
def test_unclosed_quotes_lex_in_linear_time(dialect, unit):
    def run(n):
        return _seconds(lambda: list(tokenize(unit * n, dialect=dialect)))
    run(1000)  # warm up
    small, big = run(10000), run(40000)
    # 4x the input; quadratic would be ~16x.
    assert big < small * 8 + 0.05


def test_dialect_lexers_are_thread_safe():
    sql = "SELECT 'a\\'b' FROM t; SELECT 'c' FROM u;" * 50
    expected = sqlparser.split(sql, dialect='bigquery')
    errors = []

    def work():
        for _ in range(20):
            if sqlparser.split(sql, dialect='bigquery') != expected:
                errors.append('mismatch')
    threads = [threading.Thread(target=work) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors


def test_cli_dialect_option(capsys, tmp_path):
    path = tmp_path / 'a.sql'
    path.write_text("select 'C:' || chr(92), 'x';", encoding='utf-8')
    assert sqlparser.cli.main([str(path), '--dialect', 'tsql', '-r']) == 0
    assert capsys.readouterr().out.startswith("select 'C:' || chr(92),\n")
    assert sqlparser.cli.main([str(path), '--dialect', 'nope']) == 1
    assert 'unknown dialect' in capsys.readouterr().err
