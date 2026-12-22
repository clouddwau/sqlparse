"""Statement splitting with dialect profiles: batch separators, batch
statements, line commands and statements without terminators."""
import pytest

import sqlparser
from sqlparser import dialects, tokens as T
from sqlparser.engine.statement_splitter import StatementSplitter
from sqlparser.lexer import tokenize


def split(sql, dialect):
    return sqlparser.split(sql, dialect=dialect)


def assert_split(sql, dialect, expected):
    assert split(sql, dialect) == expected
    # No text is lost or moved; as in sqlparse 0.6.1, a last statement of
    # only whitespace is dropped.
    joined = ''.join(str(s) for s in sqlparser.parse(sql, dialect=dialect))
    assert sql.startswith(joined)
    assert not sql[len(joined):].strip()


# --- rules from the profiles ---------------------------------------------

def test_split_rules_of_tsql():
    rules = dialects.split_rules('tsql')
    assert rules.separator == 'GO'
    assert rules.no_terminator is True
    assert rules.line_commands == ()
    assert rules.nested_blocks == frozenset()
    assert (frozenset({'CREATE', 'ALTER'}), frozenset({'OR'}),
            frozenset({'ALTER'}),
            frozenset({'PROC', 'PROCEDURE', 'FUNCTION', 'TRIGGER'})) \
        in rules.batch_statements


def test_split_rules_follow_extends():
    assert dialects.split_rules('synapse-dedicated') == \
        dialects.split_rules('tsql')


def test_split_rules_of_oracle_bteq_and_bigquery():
    oracle = dialects.split_rules('oracle')
    assert oracle.separator == '/'
    assert oracle.no_terminator is False
    assert {'IF', 'LOOP'} <= oracle.nested_blocks
    bteq = dialects.split_rules('bteq')
    assert bteq.line_commands == ('.',)
    assert bteq.separator is None
    bq = dialects.split_rules('bigquery')
    assert bq.batch_statements == ()
    assert {'IF', 'WHILE', 'LOOP', 'REPEAT', 'FOR'} <= bq.nested_blocks


def test_split_rules_of_mysql_and_teradata():
    assert dialects.split_rules('mysql').delimiter_command == 'DELIMITER'
    assert dialects.split_rules('mysql').non_block_begins == frozenset()
    for d in ('teradata', 'bteq'):
        assert dialects.split_rules(d).delimiter_command is None
        assert dialects.split_rules(d).non_block_begins == {'BEGIN LOADING'}


def test_split_rules_of_a_profile_dict():
    rules = dialects.split_rules({'lexical': {
        'terminator': {'char': ';', 'required': False},
        'batch_separator': 'go',
        'batch_statements': ['MAKE [OR REPLACE] THING|WIDGET'],
        'line_commands': ['!'],
    }})
    assert rules.separator == 'GO'
    assert rules.no_terminator is True
    assert rules.line_commands == ('!',)
    assert rules.nested_blocks is None  # no block_delimiters recorded
    assert len(rules.batch_statements) == 2
    # Nothing recorded: split as sqlparse 0.6.1 does, without the GO rule.
    empty = dialects.split_rules({'lexical': {}})
    assert empty == dialects.SplitRules(None, False, (), (), None)


def test_word_sequences():
    seqs = dialects._word_sequences('create [or replace] proc|procedure')
    assert seqs == [
        (frozenset({'CREATE'}), frozenset({'PROC', 'PROCEDURE'})),
        (frozenset({'CREATE'}), frozenset({'OR'}), frozenset({'REPLACE'}),
         frozenset({'PROC', 'PROCEDURE'})),
    ]


def test_splitter_takes_an_id_a_dict_or_rules():
    sql = 'SELECT 1\nGO\nSELECT 2'
    for d in ('tsql', dialects.get('tsql'), dialects.split_rules('tsql')):
        stmts = list(StatementSplitter(d).process(tokenize(sql, dialect='tsql')))
        assert [str(s).strip() for s in stmts] == ['SELECT 1', 'GO', 'SELECT 2']


# --- without a dialect, as sqlparse 0.6.1 --------------------------------

def test_no_dialect_keeps_the_06_go_rule():
    # GO ends the statement it is in, wherever it is, and stays in it.
    assert split('SELECT 1\nGO\nSELECT 2', None) == ['SELECT 1\nGO', 'SELECT 2']
    assert split('SELECT 1 GO SELECT 2', None) == ['SELECT 1 GO', 'SELECT 2']
    assert split('TRUNCATE TABLE t\nINSERT INTO t VALUES (1)', None) == [
        'TRUNCATE TABLE t\nINSERT INTO t VALUES (1)']


# --- batch separators ----------------------------------------------------

@pytest.mark.parametrize('sep', ['GO', 'go', 'GO 2', '  GO  ', 'GO -- run'])
def test_go_alone_on_its_line_is_a_statement(sep):
    sql = f'SELECT 1\n{sep}\nSELECT 2\n'
    assert_split(sql, 'tsql', ['SELECT 1', sep.strip(), 'SELECT 2'])


def test_go_not_alone_on_its_line_is_not_a_separator():
    assert split('SELECT 1 GO\nSELECT 2', 'tsql') == ['SELECT 1 GO', 'SELECT 2']
    assert split("SELECT 'x\nGO\n'", 'tsql') == ["SELECT 'x\nGO\n'"]


def test_go_ends_a_batch_with_open_blocks():
    sql = 'BEGIN\n  SELECT 1\nGO\nSELECT 2'
    assert_split(sql, 'tsql', ['BEGIN\n  SELECT 1', 'GO', 'SELECT 2'])


def test_leading_comment_and_go_at_the_start():
    assert_split('-- header\nGO\nSELECT 1', 'tsql',
                 ['-- header\nGO', 'SELECT 1'])
    assert_split('\n\nGO\nGO\n', 'tsql', ['GO', 'GO'])


def test_go_is_not_a_separator_where_the_profile_has_none():
    assert split('SELECT 1\nGO\nSELECT 2', 'bigquery') == [
        'SELECT 1\nGO\nSELECT 2']


def test_oracle_slash():
    sql = 'SELECT 1 FROM dual\n/\nSELECT 2 FROM dual;\n/\n'
    assert_split(sql, 'oracle',
                 ['SELECT 1 FROM dual', '/', 'SELECT 2 FROM dual;', '/'])


def test_oracle_slash_as_division_is_not_a_separator():
    sql = 'SELECT a\n / b FROM t;\nSELECT a /\nb FROM t;'
    assert_split(sql, 'oracle', ['SELECT a\n / b FROM t;',
                                 'SELECT a /\nb FROM t;'])


# --- batch statements ----------------------------------------------------

def test_oracle_anonymous_block_runs_to_the_slash():
    sql = ('DECLARE\n  n NUMBER;\nBEGIN\n  SELECT 1 INTO n FROM dual;\n'
           '  IF n > 0 THEN\n    DELETE FROM t;\n  END IF;\nEND;\n/\n'
           'SELECT 2 FROM dual;')
    assert_split(sql, 'oracle', [
        'DECLARE\n  n NUMBER;\nBEGIN\n  SELECT 1 INTO n FROM dual;\n'
        '  IF n > 0 THEN\n    DELETE FROM t;\n  END IF;\nEND;',
        '/', 'SELECT 2 FROM dual;'])


def test_oracle_stored_units_run_to_the_slash():
    body = ('CREATE OR REPLACE EDITIONABLE PACKAGE BODY pkg AS\n'
            '  v NUMBER;\n  PROCEDURE p IS\n  BEGIN\n    NULL;\n  END p;\n'
            'END pkg;')
    assert_split(f'{body}\n/\nSELECT 1 FROM dual;', 'oracle',
                 [body, '/', 'SELECT 1 FROM dual;'])
    proc = 'CREATE PROCEDURE p IS\n  v NUMBER;\nBEGIN\n  NULL;\nEND;'
    assert_split(f'{proc}\n/\n', 'oracle', [proc, '/'])


def test_oracle_block_without_slash_runs_to_the_end():
    sql = 'BEGIN\n  NULL;\nEND;\nSELECT 1 FROM dual;'
    assert split(sql, 'oracle') == [sql]


def test_oracle_view_is_not_a_batch_statement():
    sql = 'CREATE OR REPLACE VIEW v AS SELECT 1 x FROM dual;\nSELECT 2 FROM dual;'
    assert split(sql, 'oracle') == [
        'CREATE OR REPLACE VIEW v AS SELECT 1 x FROM dual;',
        'SELECT 2 FROM dual;']


@pytest.mark.parametrize('head', [
    'CREATE PROCEDURE', 'CREATE PROC', 'ALTER PROCEDURE',
    'CREATE OR ALTER PROCEDURE', 'CREATE FUNCTION', 'CREATE TRIGGER'])
def test_tsql_routine_runs_to_go(head):
    body = (f'{head} dbo.p AS\nSET NOCOUNT ON;\nDECLARE @x int = 1\n'
            'SELECT @x;\nIF @x > 0\n  RETURN')
    assert_split(f'{body}\nGO\nEXEC dbo.p\n', 'tsql', [body, 'GO', 'EXEC dbo.p'])


# --- line commands -------------------------------------------------------

def test_bteq_dot_commands():
    sql = ('.LOGON tdp/user,pass;\n.SET WIDTH 200\n'
           'SELECT a\nFROM t;\n  .IF ERRORCODE <> 0 THEN .QUIT 8 -- stop\n'
           'SEL 1;\n.QUIT 0')
    assert_split(sql, 'teradata-bteq', [
        '.LOGON tdp/user,pass;', '.SET WIDTH 200', 'SELECT a\nFROM t;',
        '.IF ERRORCODE <> 0 THEN .QUIT 8 -- stop', 'SEL 1;', '.QUIT 0'])


def test_dot_inside_a_request_is_not_a_command():
    sql = 'SELECT t\n.a FROM t;'
    assert split(sql, 'teradata-bteq') == [sql]


# --- statements without terminators (T-SQL) ------------------------------

@pytest.mark.parametrize('sql, expected', [
    # Each starts a statement.
    ('TRUNCATE TABLE t\nINSERT INTO t (a)\nSELECT a FROM s\nWHERE a > 0',
     ['TRUNCATE TABLE t', 'INSERT INTO t (a)\nSELECT a FROM s\nWHERE a > 0']),
    ("DECLARE @a int = 1\nDECLARE @s nvarchar(max) =\n  N'x' + N'y'\n"
     "EXEC sp_executesql @s",
     ['DECLARE @a int = 1', "DECLARE @s nvarchar(max) =\n  N'x' + N'y'",
      'EXEC sp_executesql @s']),
    ('SET NOCOUNT ON\nDELETE FROM t\nUPDATE t SET a = 1\nSET @x = 2',
     ['SET NOCOUNT ON', 'DELETE FROM t', 'UPDATE t SET a = 1', 'SET @x = 2']),
    ('USE db\nPRINT 1\nRAISERROR (1, 16, 1)\nTHROW 50000, 1, 1\nRETURN',
     ['USE db', 'PRINT 1', 'RAISERROR (1, 16, 1)', 'THROW 50000, 1, 1',
      'RETURN']),
    ('BEGIN TRAN\nUPDATE t SET a = 1\nCOMMIT TRAN\nSELECT 1',
     ['BEGIN TRAN', 'UPDATE t SET a = 1', 'COMMIT TRAN', 'SELECT 1']),
    ('ALTER TABLE t ADD c int\nALTER TABLE t ALTER COLUMN c bigint\n'
     'ALTER TABLE t DROP COLUMN c\nDROP TABLE IF EXISTS t\nSELECT 1',
     ['ALTER TABLE t ADD c int', 'ALTER TABLE t ALTER COLUMN c bigint',
      'ALTER TABLE t DROP COLUMN c', 'DROP TABLE IF EXISTS t', 'SELECT 1']),
    ('INSERT INTO t VALUES (1)\nINSERT INTO t DEFAULT VALUES\nSELECT 1',
     ['INSERT INTO t VALUES (1)', 'INSERT INTO t DEFAULT VALUES',
      'SELECT 1']),
    ('DENY SELECT ON t TO u\nGRANT SELECT, INSERT ON t TO u '
     'WITH GRANT OPTION\nREVOKE INSERT ON t FROM u\nSELECT 1',
     ['DENY SELECT ON t TO u',
      'GRANT SELECT, INSERT ON t TO u WITH GRANT OPTION',
      'REVOKE INSERT ON t FROM u', 'SELECT 1']),
    ('OPEN c\nFETCH NEXT FROM c INTO @a\nCLOSE c\nDEALLOCATE c',
     ['OPEN c', 'FETCH NEXT FROM c INTO @a', 'CLOSE c', 'DEALLOCATE c']),
    ('RENAME OBJECT a TO b\nRENAME OBJECT c TO d',
     ['RENAME OBJECT a TO b', 'RENAME OBJECT c TO d']),
])
def test_tsql_statements_without_terminators(sql, expected):
    assert_split(sql, 'tsql', expected)


@pytest.mark.parametrize('sql', [
    'INSERT INTO t (a) SELECT a FROM s UNION ALL SELECT b FROM s2',
    'INSERT INTO t EXEC dbo.p',
    'WITH c AS (SELECT 1 a), d AS (SELECT 2 a)\nSELECT * FROM c',
    'WITH c AS (SELECT 1 a)\nINSERT INTO t SELECT a FROM c',
    'CREATE VIEW v AS\nWITH c AS (SELECT 1 a)\nSELECT a FROM c',
    'CREATE TABLE t WITH (DISTRIBUTION = HASH(a))\nAS\nSELECT a FROM s',
    'UPDATE t SET a = 1 FROM t JOIN s ON s.a = t.a WHERE s.b IN (SELECT 1)',
    ('MERGE t USING s ON s.a = t.a\nWHEN MATCHED THEN UPDATE SET b = s.b\n'
     'WHEN NOT MATCHED THEN INSERT (a) VALUES (s.a)\n'
     'WHEN NOT MATCHED BY SOURCE THEN DELETE'),
    'IF @x = 1\n  SELECT 1\nELSE IF @x = 2\n  DELETE FROM t\nELSE\n  PRINT 3',
    'IF @x IS NULL\n  INSERT INTO t SELECT 1',
    'WHILE @i < 10\nBEGIN\n  SET @i = @i + 1\n  DELETE FROM t\nEND',
    'IF @x = 1\nBEGIN\n  SELECT 1\nEND\nELSE\nBEGIN\n  SELECT 2\nEND',
    ('BEGIN TRY\n  INSERT INTO t VALUES (1)\nEND TRY\nBEGIN CATCH\n'
     '  IF @@TRANCOUNT > 0 ROLLBACK\n  THROW\nEND CATCH'),
    'DECLARE c CURSOR FOR SELECT a FROM t FOR UPDATE OF a',
    'SELECT a FROM t ORDER BY a OFFSET 0 ROWS FETCH NEXT 5 ROWS ONLY',
    'SELECT * FROM a INNER MERGE JOIN b ON a.x = b.x',
    ('ALTER TABLE t ADD CONSTRAINT f FOREIGN KEY (a) REFERENCES r (a)\n'
     '  ON DELETE SET NULL ON UPDATE CASCADE'),
    'ALTER DATABASE d SET SINGLE_USER WITH ROLLBACK IMMEDIATE',
    'BULK INSERT t FROM \'f.csv\' WITH (FIRSTROW = 2)',
    'CREATE OR ALTER VIEW v AS SELECT 1 a',
    'SELECT\n  kill,\n  save\nFROM t',
])
def test_tsql_statement_that_continues(sql):
    assert_split(sql, 'tsql', [sql])


def test_name_starters_only_at_line_start():
    # DENY lexes as a name.
    assert split('SELECT 1\nDENY SELECT ON t TO u', 'tsql') == [
        'SELECT 1', 'DENY SELECT ON t TO u']
    assert split('SELECT 1 deny', 'tsql') == ['SELECT 1 deny']


def test_trailing_comments_stay_with_the_statement_before():
    sql = 'TRUNCATE TABLE t -- empty it\n/* load */\nINSERT INTO t VALUES (1)'
    stmts = [str(s) for s in sqlparser.parse(sql, dialect='tsql')]
    assert stmts == ['TRUNCATE TABLE t -- empty it\n',
                     '/* load */\nINSERT INTO t VALUES (1)']


def test_tsql_if_does_not_open_a_block_inside_begin():
    # T-SQL has no END IF: the END closes the BEGIN.
    sql = 'BEGIN\n  IF @x = 1\n    SELECT 1;\nEND\nSELECT 2'
    assert_split(sql, 'tsql', ['BEGIN\n  IF @x = 1\n    SELECT 1;\nEND',
                               'SELECT 2'])


def test_scripting_blocks_with_end_if():
    sql = ('BEGIN\n  IF x THEN\n    SELECT 1;\n  END IF;\n  SELECT 2;\nEND;\n'
           'SELECT 3;')
    for d in ('snowflake', 'bigquery', 'databricks', None):
        assert split(sql, d) == [
            'BEGIN\n  IF x THEN\n    SELECT 1;\n  END IF;\n  SELECT 2;\nEND;',
            'SELECT 3;'], d


def test_semicolons_still_split_in_tsql():
    assert_split('SELECT 1; SELECT 2;', 'tsql', ['SELECT 1;', 'SELECT 2;'])
    assert_split('BEGIN TRAN;\nINSERT INTO t VALUES (1);\nCOMMIT;', 'tsql',
                 ['BEGIN TRAN;', 'INSERT INTO t VALUES (1);', 'COMMIT;'])


def test_dialects_with_terminators_do_not_split_on_keywords():
    sql = 'SELECT 1\nSELECT 2'
    for d in ('bigquery', 'snowflake', 'oracle', 'teradata', 'databricks'):
        assert split(sql, d) == [sql], d


def test_get_type_of_split_statements():
    sql = 'TRUNCATE TABLE t\nINSERT INTO t SELECT 1\nGO\nDROP TABLE t'
    types = [s.get_type() for s in sqlparser.parse(sql, dialect='tsql')]
    assert types == ['TRUNCATE', 'INSERT', 'UNKNOWN', 'DROP']


# --- FROM-first queries (Fabric) -----------------------------------------

@pytest.mark.parametrize('sql', [
    "FROM t AS o\nSELECT o.a\nWHERE o.b = 'x'",
    'INSERT INTO d\nFROM t JOIN s ON s.a = t.a\nSELECT t.a\nGROUP BY ALL',
    'CREATE VIEW v AS\nFROM t\nSELECT a',
    'FROM t\nSELECT a\nUNION ALL\nFROM s\nSELECT b',
    'IF @x = 1\n  FROM t\n  SELECT a\nELSE\n  FROM s\n  SELECT b',
    'WITH c AS (FROM t SELECT a)\nFROM c\nSELECT a',
    'FROM (SELECT a FROM t) AS q\nSELECT a',
])
def test_from_first_query_is_one_statement(sql):
    assert_split(sql, 'fabric-warehouse', [sql])


def test_from_first_takes_one_select():
    sql = 'FROM t\nSELECT a\nSELECT b\nDELETE FROM t\nSELECT c FROM t\nSELECT d'
    assert_split(sql, 'fabric-warehouse', [
        'FROM t\nSELECT a', 'SELECT b', 'DELETE FROM t', 'SELECT c FROM t',
        'SELECT d'])


@pytest.mark.parametrize('dialect', ['fabric-warehouse', 'bigquery',
                                     'databricks'])
@pytest.mark.parametrize('sql,expected', [
    ('FROM t SELECT a', 'SELECT'),
    ('/* c */ from t\nselect a', 'SELECT'),
    ('FROM t WHERE a IN (SELECT 1) SELECT a', 'SELECT'),
    ('FROM t |> WHERE a > 1 |> LIMIT 5', 'SELECT'),
    ('WITH x AS (SELECT 1) FROM x |> WHERE a > 1', 'SELECT'),
    ('WITH x AS (SELECT 1) FROM x SELECT a', 'SELECT'),
])
def test_type_of_a_from_first_query(sql, expected, dialect):
    stmt, = sqlparser.parse(sql, dialect=dialect)
    assert stmt.get_type() == expected


@pytest.mark.parametrize('sql', [
    'FROM t INSERT OVERWRITE TABLE u SELECT a WHERE a > 1',
    'FROM (SELECT a FROM t) x INSERT INTO u SELECT a',
    'FROM t WHERE a IN (SELECT 1) INSERT INTO u SELECT a',
])
def test_type_of_a_from_first_insert(sql):
    stmt, = sqlparser.parse(sql, dialect='databricks')
    assert stmt.get_type() == 'INSERT'
    # The same without grouping.
    stmt, = StatementSplitter('databricks').process(
        tokenize(sql, dialect='databricks'))
    assert stmt.get_type() == 'INSERT'


def test_type_of_a_from_first_query_without_a_dialect():
    # As in sqlparse 0.6.1.
    for sql in ('FROM t SELECT a', 'FROM t |> WHERE a > 1',
                'WITH x AS (SELECT 1) FROM x |> WHERE a > 1'):
        assert sqlparser.parse(sql)[0].get_type() == 'UNKNOWN'


# --- PostgreSQL, MySQL, Spark and Trino ----------------------------------

@pytest.mark.parametrize('stmt', [
    'DO $$\nBEGIN\n  UPDATE t SET a = 1;\nEND;\n$$;',
    ('CREATE OR REPLACE FUNCTION f() RETURNS trigger AS $body$\nBEGIN\n'
     '  NEW.a := 1; RETURN NEW;\nEND;\n$body$ LANGUAGE plpgsql;'),
    ('CREATE FUNCTION f() RETURNS int LANGUAGE sql\nBEGIN ATOMIC\n'
     '  SELECT CASE WHEN true THEN 1 END;\n  SELECT 2;\nEND;'),
    'BEGIN;', 'COMMIT;',
    'SELECT 1 /* a /* b; */ c; */;',
])
def test_postgres_statements_end_at_their_semicolon(stmt):
    assert_split(f'{stmt}\nSELECT 1;', 'postgres', [stmt, 'SELECT 1;'])


@pytest.mark.parametrize('body', [
    'REPEAT\n    SET i = i + 1;\n  UNTIL i > 5 END REPEAT;',
    'WHILE i > 0 DO\n    SET i = i - 1;\n  END WHILE;',
    'l: LOOP\n    LEAVE l;\n  END LOOP l;',
    'IF i IS NULL THEN\n    SET i = 1;\n  END IF;',
    "SELECT REPEAT('a', 3), CASE WHEN i THEN 1 END;",
])
def test_mysql_routine_with_blocks(body):
    proc = f'CREATE PROCEDURE p()\nBEGIN\n  {body}\n  SELECT 1;\nEND;'
    assert_split(f'{proc}\nSELECT 2;', 'mysql', [proc, 'SELECT 2;'])


@pytest.mark.parametrize('dialect', ['bigquery', 'snowflake', 'databricks',
                                     'mysql', 'teradata'])
def test_end_repeat_does_not_close_the_block_around_it(dialect):
    block = ('BEGIN\n  REPEAT\n    SET x = x + 1;\n  UNTIL x > 3\n'
             '  END REPEAT;\n  SELECT 1;\nEND;')
    assert_split(f'{block}\nSELECT 2;', dialect, [block, 'SELECT 2;'])


PROC = ('CREATE PROCEDURE p()\nBEGIN\n  DELETE FROM a;\n'
        '  INSERT INTO a VALUES (1);\nEND')


@pytest.mark.parametrize('delimiter', ['//', '$$', '|', ';;', 'go'])
def test_mysql_delimiter_command(delimiter):
    assert_split(
        f'DELIMITER {delimiter}\n{PROC} {delimiter}\n'
        f'{PROC}\n{delimiter}\nDELIMITER ;\nCALL p(); CALL p();', 'mysql',
        [f'DELIMITER {delimiter}', PROC, delimiter, PROC, delimiter,
         'DELIMITER ;', 'CALL p();', 'CALL p();'])


def test_mysql_delimiter_may_be_glued_to_the_statement():
    assert_split(f'DELIMITER $$\n{PROC}$$\nSELECT a$$ SELECT b$$', 'mysql', [
        'DELIMITER $$', PROC, '$$', 'SELECT a', '$$', 'SELECT b', '$$'])


@pytest.mark.parametrize('delimiter, sql, expected', [
    ('ab', 'xabyabab1ab', ['x', 'ab', 'y', 'ab', 'ab', '1', 'ab']),
    ('==', '<==<==>', ['<', '==', '<', '==', '>']),
    ('go', 'x\'a go\'go"go"go', ["x'a go'", 'go', '"go"', 'go']),
    ('//', "SELECT AT TIME ZONE 'a//b'//",
     ["SELECT AT TIME ZONE 'a//b'", '//']),
])
def test_mysql_many_delimiters_in_one_token(delimiter, sql, expected):
    parts = sqlparser.split(f'DELIMITER {delimiter}\n{sql}', dialect='mysql')
    assert parts == [f'DELIMITER {delimiter}', *expected]


def test_mysql_token_before_a_delimiter_is_read_without_it():
    sql = 'DELIMITER go\nSELECT 1go2go'
    toks = [(t.ttype, t.value)
            for s in sqlparser.parse(sql, dialect='mysql')
            for t in s.flatten() if not t.is_whitespace]
    assert toks[-4:] == [
        (T.Number.Integer, '1'), (T.Punctuation, 'go'),
        (T.Number.Integer, '2'), (T.Punctuation, 'go')]


def test_mysql_semicolon_does_not_split_until_the_delimiter_is_reset():
    # Without a BEGIN block, and with one that is never closed.
    assert_split('DELIMITER //\nSELECT 1; SELECT 2;\n//\nBEGIN; IF\n//\n'
                 'DELIMITER ;\nSELECT 3; SELECT 4', 'mysql', [
                     'DELIMITER //', 'SELECT 1; SELECT 2;', '//', 'BEGIN; IF',
                     '//', 'DELIMITER ;', 'SELECT 3;', 'SELECT 4'])


def test_mysql_delimiter_command_ends_an_unfinished_statement():
    assert_split(f'USE db\nDELIMITER //\n{PROC}\nDELIMITER ;\nSELECT 1',
                 'mysql', ['USE db', 'DELIMITER //', PROC, 'DELIMITER ;',
                           'SELECT 1'])


def test_mysqldump_trigger():
    trigger = ('/*!50003 CREATE TRIGGER t BEFORE INSERT ON a FOR EACH ROW '
               'BEGIN SET @x = 1; END */')
    assert_split(f'/*!50003 SET x = 1 */ ;\nDELIMITER ;;\n{trigger};;\n'
                 'DELIMITER ;\nSELECT 1;', 'mysql', [
                     '/*!50003 SET x = 1 */ ;', 'DELIMITER ;;', trigger, ';;',
                     'DELIMITER ;', 'SELECT 1;'])


def test_mysql_comments_around_delimiter_commands():
    assert_split(f"-- r\nDELIMITER // -- it's; //\n{PROC} // -- x\n"
                 f'/* c */ DELIMITER $$\n-- p\n{PROC}$$', 'mysql', [
                     "-- r\nDELIMITER // -- it's; //", PROC, '// -- x',
                     '/* c */ DELIMITER $$', f'-- p\n{PROC}', '$$'])


def test_delimiter_command_state_ends_with_the_text():
    split('DELIMITER //\nSELECT 1', 'mysql')
    assert_split('SELECT 1; SELECT 2//', 'mysql', ['SELECT 1;', 'SELECT 2//'])


def test_strip_semicolon_keeps_the_argument_of_delimiter():
    sql = 'DELIMITER //\nSELECT 1; //\nDELIMITER ;\nSELECT 2;'
    assert sqlparser.split(sql, dialect='mysql', strip_semicolon=True) == [
        'DELIMITER //', 'SELECT 1', '//', 'DELIMITER ;', 'SELECT 2']


@pytest.mark.parametrize('options', [
    {}, {'strip_whitespace': True}, {'strip_comments': True},
    {'reindent': True}, {'reindent_aligned': True}, {'keyword_case': 'lower'},
])
def test_format_keeps_delimiter_commands_on_their_own_line(options):
    sql = (f'SELECT 1; DELIMITER //\n{PROC} //\nDELIMITER ;\n'
           'CALL p();CALL p();')
    out = sqlparser.format(sql, dialect='mysql', **options)
    assert len(split(out, 'mysql')) == len(split(sql, 'mysql')) == 7
    lines = out.splitlines()
    assert lines.count('DELIMITER //') == lines.count('DELIMITER ;') == 1
    assert sqlparser.format(out, dialect='mysql', **options) == out


def test_format_keeps_a_semicolon_apart_from_the_delimiter():
    sql = 'DELIMITER ;;\nCALL p();\n;;\nDELIMITER ;'
    out = sqlparser.format(sql, dialect='mysql', strip_whitespace=True)
    assert out == 'DELIMITER ;;\nCALL p(); ;;\nDELIMITER ;'


def test_format_without_options_keeps_delimiter_scripts():
    sql = f'SELECT 1;\nDELIMITER //\n{PROC} //\nDELIMITER ;\nCALL p();'
    assert sqlparser.format(sql, dialect='mysql') == sql


@pytest.mark.parametrize('dialect', ['teradata', 'teradata-bteq'])
def test_fastload_begin_loading_opens_no_block(dialect):
    stmts = ['SESSIONS 4;', 'BEGIN LOADING d.t\n  ERRORFILES d.e1, d.e2;',
             'DEFINE a (VARCHAR(10)) FILE = f;',
             'INSERT INTO d.t VALUES (:a);', 'END  LOADING;', 'LOGOFF;']
    assert_split('\n'.join(stmts), dialect, stmts)
    proc = 'REPLACE PROCEDURE p()\nBEGIN\n  DELETE FROM t;\nEND;'
    assert_split(f'{proc}\nSEL 1;', dialect, [proc, 'SEL 1;'])


def test_begin_loading_is_a_block_elsewhere():
    sql = 'BEGIN loading; SELECT 1; END;'
    assert split(sql, 'bigquery') == [sql]


def test_trino_function_with_a_block():
    func = ('CREATE FUNCTION f(x bigint) RETURNS bigint\nBEGIN\n'
            '  DECLARE y bigint DEFAULT 1;\n  IF x > 1 THEN\n'
            '    RETURN y;\n  END IF;\n  RETURN x;\nEND;')
    assert_split(f'{func}\nSELECT 1;', 'trino', [func, 'SELECT 1;'])


def test_spark_script():
    script = ('BEGIN\n  DECLARE x INT DEFAULT 0;\n  WHILE x < 3 DO\n'
              '    SET x = x + 1;\n  END WHILE;\nEND;')
    assert_split(f'{script}\nSELECT 1;', 'spark', [script, 'SELECT 1;'])
