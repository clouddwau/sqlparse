:mod:`sqlparser` -- Parse SQL statements
=======================================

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
``bigquery``, ``databricks``, ``fabric-warehouse``, ``oracle``, ``redshift``,
``snowflake``, ``synapse-dedicated``, ``synapse-serverless``, ``teradata``,
``teradata-bteq`` and ``tsql``. A few aliases also work (``mssql``,
``spark``, ...). You can also pass a profile dict in the same shape, with a
``lexical`` key.

The settings come from ETLAtlas dialect profiles bundled with the package.
Anything a profile does not record keeps the default behaviour.
``dialect=None`` (the default) behaves like sqlparse 0.6.1.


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
