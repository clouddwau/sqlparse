:mod:`sqlparser` -- Parse SQL statements
========================================

.. module:: sqlparser
   :synopsis: Parse SQL statements.

The :mod:`sqlparser` module provides the following functions on module-level.

.. autofunction:: sqlparser.split

.. autofunction:: sqlparser.format

.. autofunction:: sqlparser.parse

In most cases there's no need to set the `encoding` parameter. If
`encoding` is not set, sqlparser assumes that the given SQL statement
is encoded either in utf-8 or latin-1.


.. _dialects:

Dialects
--------

``split``, ``parse``, ``parsestream``, ``format`` and
:func:`sqlparser.lexer.tokenize` take an optional ``dialect`` argument. It
changes how the lexer reads quotes, escapes, comments and variables:

.. code-block:: python

   >>> sqlparser.split("SELECT 'C:\\';\nSELECT 1;", dialect="tsql")
   ["SELECT 'C:\\';", 'SELECT 1;']

Without ``dialect`` the backslash would escape the closing quote and the two
statements would run together, as in sqlparse 0.6.1.

A dialect is an `ETLAtlas <https://github.com/clouddwau/ETLAtlas>`_ dialect
id. :func:`sqlparser.dialects.available` lists them: ``azure-sql``,
``bigquery``, ``databricks``, ``fabric-warehouse``, ``mysql``, ``oracle``,
``postgres``, ``redshift``, ``snowflake``, ``spark``, ``synapse-dedicated``,
``synapse-serverless``, ``teradata``, ``teradata-bteq``, ``trino`` and
``tsql``. A few aliases also work (``mssql``, ``postgresql``, ...);
:ref:`dialect-list` has them all. You can also pass a profile dict in the
same shape, with a ``lexical`` key.

The settings come from ETLAtlas dialect profiles bundled with the package.
Anything a profile does not record keeps the default behaviour.
``dialect=None`` (the default) behaves like sqlparse 0.6.1.

A dialect also changes where statements end:

* **Batch separators.** ``GO`` (T-SQL family) or ``/`` (Oracle) alone on its
  line, optionally followed by a count (``GO 2``) or a comment, ends the
  statement before it and is returned as a statement of its own. Elsewhere
  it is an ordinary token. Without a dialect, sqlparse 0.6.1's rule applies:
  ``GO`` anywhere ends the statement that contains it.
* **Batch statements** run to the next separator, or to the end of the
  input, whatever they contain: T-SQL ``CREATE``/``ALTER``
  ``PROCEDURE``, ``FUNCTION`` and ``TRIGGER``, and Oracle anonymous blocks
  (``DECLARE``/``BEGIN``) and ``CREATE [OR REPLACE]`` procedures, functions,
  packages, triggers and types, as SQL*Plus reads them.
* **Line commands.** In ``teradata-bteq`` a line that starts with ``.`` is
  a dot-command: a statement of its own that ends with its line.
* **Statements without terminators.** T-SQL does not require ``;``. A
  statement also ends before a keyword that starts the next one
  (``SELECT``, ``INSERT``, ``UPDATE``, ``DELETE``, ``MERGE``, ``DECLARE``,
  ``SET``, ``EXEC``, ``IF``, ``BEGIN``, ``CREATE``, ``DROP``, ...), unless
  the keyword continues it: the query of an ``INSERT``, ``UNION ALL
  SELECT``, the statement after ``WITH ... AS (...)``, the body of ``IF``
  and ``ELSE``, ``SET`` in an ``UPDATE``, ``MERGE ... THEN UPDATE``,
  ``ALTER TABLE ... ALTER COLUMN``, ``DROP TABLE IF EXISTS`` and the like.
  A FROM-first query, as in Fabric (``FROM t SELECT a``), is one statement.
  Statements inside ``BEGIN ... END`` stay together.
* **Delimiter commands.** In ``mysql``, ``DELIMITER //`` is a command of the
  mysql client: a statement of its own that ends with its line. After it, a
  statement ends at ``//``, which is returned as a statement of its own, and
  ``;`` ends none, until ``DELIMITER ;``. As in the client, the delimiter
  counts anywhere outside quotes and comments, also inside a word
  (``END$$``).
* **Blocks.** Inside ``BEGIN ... END``, ``IF``, ``LOOP``, ``FOR`` and
  ``WHILE`` open a nested block only where the dialect closes it with
  ``END IF``, ``END LOOP``, ... (not in T-SQL). FastLoad's ``BEGIN LOADING``
  opens none in the Teradata dialects.

Where the profile says that ``/* */`` comments nest (PostgreSQL, Spark,
Databricks, the T-SQL family), a comment ends at the ``*/`` that matches its
``/*``. If there is none, comments end at the first ``*/``, as in the other
dialects.

.. code-block:: python

   >>> sqlparser.split("TRUNCATE TABLE stg\nINSERT INTO stg SELECT * FROM src\nGO\n", dialect="tsql")
   ['TRUNCATE TABLE stg', 'INSERT INTO stg SELECT * FROM src', 'GO']
   >>> sqlparser.split("DELIMITER //\nCREATE PROCEDURE p() BEGIN SELECT 1; END//\nDELIMITER ;\nCALL p();", dialect="mysql")
   ['DELIMITER //', 'CREATE PROCEDURE p() BEGIN SELECT 1; END', '//', 'DELIMITER ;', 'CALL p();']

Separators, line commands, delimiter commands and the delimiters they set
are returned so that no text is lost; skip them by their text if you don't
need them. Whitespace and a comment after
the end of a statement on the same line stay with it, as after a ``;``.

:func:`sqlparser.dialects.split_rules` returns these settings for a
dialect, and :class:`sqlparser.engine.StatementSplitter` takes a dialect
too.


.. _serialize:

Parse Trees as JSON
-------------------

:mod:`sqlparser.serialize` turns parse trees into plain dicts, for JSON and
other languages:

.. code-block:: python

   >>> from sqlparser import serialize
   >>> d = serialize.to_dict(sqlparser.parse('SELECT a AS b FROM t')[0])
   >>> d['class'], d['type'], d['start'], d['end']
   ('Statement', 'SELECT', 0, 20)
   >>> d['tokens'][0]
   {'ttype': 'Keyword.DML', 'value': 'SELECT', 'start': 0, 'end': 6}

A leaf token has ``ttype``, ``value``, ``start`` and ``end``. A group has
``class`` (``Identifier``, ``Where``, ...), ``start``, ``end`` and
``tokens``; its text is the input from ``start`` to ``end``. A statement
also has ``type``. :func:`~sqlparser.serialize.statements_to_dicts` gives
offsets into the whole input for consecutive statements. With
``unit='utf16'`` offsets count UTF-16 code units, as JavaScript does.

.. autofunction:: sqlparser.serialize.to_dict

.. autofunction:: sqlparser.serialize.statements_to_dicts

.. autofunction:: sqlparser.serialize.call


JavaScript and TypeScript
-------------------------

The ``js/`` directory of the repository holds ``@clouddwau/sqlparser``, an
npm package that runs this package in `Pyodide <https://pyodide.org>`_. It
has ``split``, ``parse`` (the dicts above, with UTF-16 offsets) and
``format``, with camelCase option names, and works in Node and browsers.
See `js/README.md <https://github.com/clouddwau/sqlparse/blob/main/js/README.md>`_.
It is not published to npm yet.


.. _formatting:

Formatting of SQL Statements
----------------------------

The :meth:`~sqlparser.format` function accepts the following keyword arguments.

``keyword_case``
  Changes how keywords are formatted. Allowed values are "upper", "lower"
  and "capitalize".

``identifier_case``
  Changes how identifiers are formatted. Allowed values are "upper", "lower",
  and "capitalize".

``strip_comments``
  If ``True`` comments are removed from the statements.

``truncate_strings``
  If ``truncate_strings`` is a positive integer, string literals longer than
  the given value will be truncated.

``truncate_char`` (default: "[...]")
  If long string literals are truncated (see above) this value will be append
  to the truncated string.

``reindent``
  If ``True`` the indentations of the statements are changed.

``reindent_aligned``
  If ``True`` the indentations of the statements are changed, and statements are aligned by keywords.

``use_space_around_operators``
  If ``True`` spaces are used around all operators.

``indent_tabs``
  If ``True`` tabs instead of spaces are used for indentation.

``indent_width``
  The width of the indentation, defaults to 2.

``indent_after_first``
  If ``True`` the indentation is added after the first line of a statement,
  for example after ``SELECT``.

``indent_columns``
  If ``True`` all columns are indented by ``indent_width`` instead of the
  length of the preceding keyword.

``strip_whitespace``
  If ``True`` repeated whitespace is collapsed into single spaces. This is
  implied by ``reindent`` and ``reindent_aligned``.

``wrap_after``
  The column limit (in characters) for wrapping comma-separated lists. If unspecified, it
  puts every item in the list on its own line.

``compact``
  If ``True`` the formatter tries to produce more compact output.

``output_format``
  If given the output is additionally formatted to be used as a variable
  in a programming language. Allowed values are "python" and "php".

``comma_first``
  If ``True`` comma-first notation for column names is used.


Security and Performance Considerations
---------------------------------------

For developers working with very large SQL statements or in security-sensitive
environments, sqlparser includes built-in protections against potential denial
of service (DoS) attacks:

**Grouping Limits**
  The parser includes configurable limits to prevent excessive resource
  consumption when processing very large or deeply nested SQL structures.
  Exceeding one raises :exc:`~sqlparser.exceptions.SQLParseError`.

  ================  =========================  ===========================
  Limit             :func:`parse`,              :func:`format`
                    :func:`parsestream`
  ================  =========================  ===========================
  nesting depth     250                        100
                    (``PARSE_MAX_GROUPING_     (``MAX_GROUPING_DEPTH``)
                    DEPTH``)
  tokens in one     500,000                    10,000
  group             (``PARSE_MAX_GROUPING_     (``MAX_GROUPING_TOKENS``)
                    TOKENS``)
  ================  =========================  ===========================

  Grouping time grows linearly with the number of tokens, so :func:`parse`
  allows large generated statements. :func:`format` keeps the lower limits
  of sqlparse 0.6.1: with ``reindent``, each wrapped list item is aligned
  under the column where it starts, so the output can grow with the square
  of the list's length.

  Set the limits for one call with ``max_grouping_depth`` and
  ``max_grouping_tokens``; ``None`` turns a limit off::

    sqlparser.parse(sql, max_grouping_tokens=2_000_000)
    sqlparser.format(sql, reindent=True, max_grouping_tokens=50_000)

  Or change the defaults, the constants in ``sqlparser.engine.grouping``
  named in the table::

    import sqlparser.engine.grouping

    # Increase limits (use with caution)
    sqlparser.engine.grouping.MAX_GROUPING_DEPTH = 200
    sqlparser.engine.grouping.MAX_GROUPING_TOKENS = 50000

    # Disable limits completely (use with extreme caution)
    sqlparser.engine.grouping.PARSE_MAX_GROUPING_DEPTH = None
    sqlparser.engine.grouping.PARSE_MAX_GROUPING_TOKENS = None

  The per-call arguments apply to that call only, in any thread or task;
  the constants apply to every call that doesn't pass its own.

.. warning::
   Increasing the grouping limits or disabling them completely may make your
   application vulnerable to DoS attacks when processing untrusted SQL input.
   Only modify these values if you are certain about the source and size of
   your SQL statements.
