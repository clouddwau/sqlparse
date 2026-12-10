.. _migrating:

Migrating from sqlparse
=======================

sqlparser starts from sqlparse 0.6.1. Both can be installed side by side.

Names
-----

.. list-table::
   :header-rows: 1

   * -
     - sqlparse
     - sqlparser
   * - Install
     - ``pip install sqlparse``
     - ``pip install clouddw-sqlparser``
   * - Import
     - ``import sqlparse``
     - ``import sqlparser``
   * - Command line
     - ``sqlformat``
     - ``sqlparser-format``
   * - pre-commit hook id
     - ``sqlformat``
     - ``sqlparser-format``

Code written for sqlparse needs only the import changed:

.. code-block:: python

   import sqlparser as sqlparse  # or rename the uses

The module layout (``sql``, ``tokens``, ``keywords``, ``lexer``,
``engine``, ``filters``) and the class names are the same.

What changes without a dialect
------------------------------

With ``dialect=None``, the default, sqlparser behaves like sqlparse 0.6.1
except for these fixes. :doc:`changes` has the details of each.

* **Bytes input.** Bytes that are not valid UTF-8 are decoded as latin-1, as
  the documentation always said. The old fallback decoded escape sequences,
  so ``\x27`` inside a string literal could end it early and turn the rest
  into a second statement.
* **Grouping limits.** :func:`sqlparser.parse` and
  :func:`sqlparser.parsestream` allow nesting depth 250 and 500,000 tokens
  in one group (sqlparse: 100 and 10,000), so large generated statements
  parse instead of raising ``SQLParseError``. :func:`sqlparser.format` keeps
  the old limits. ``max_grouping_depth`` and ``max_grouping_tokens`` set
  them for one call.

  Code that changed ``grouping.MAX_GROUPING_DEPTH`` or
  ``grouping.MAX_GROUPING_TOKENS`` to limit ``parse()`` must change
  ``grouping.PARSE_MAX_GROUPING_DEPTH`` and
  ``grouping.PARSE_MAX_GROUPING_TOKENS`` instead, or pass the arguments.
* **Robustness.** ``flatten()``, ``str()`` and ``reindent`` no longer
  recurse or take quadratic time on deep or long input.
  ``Function.get_window()`` returns ``None`` when there is no ``OVER``.
* **Splitting fixes** taken from open sqlparse pull requests, where the old
  output lost or merged statements. Each is listed in :doc:`changes`.

What a dialect adds
-------------------

The ``dialect`` argument of :func:`~sqlparser.split`,
:func:`~sqlparser.parse`, :func:`~sqlparser.format`, ``parsestream`` and
``sqlparser-format --dialect`` is new. With a dialect, quotes, escapes,
comments, variables and statement ends follow that dialect, and
:func:`~sqlparser.split` can return a different number of statements than
sqlparse did: for example, T-SQL ``GO`` lines are returned as statements of
their own. See :ref:`dialects` and :ref:`dialect-list`.

New modules
-----------

* :mod:`sqlparser.dialects`: the bundled ETLAtlas profiles.
* :mod:`sqlparser.serialize`: parse trees as dicts and JSON
  (:ref:`serialize`).
* ``@clouddwau/sqlparser``: the same parser in JavaScript, through Pyodide.

Reporting differences
---------------------

If sqlparser gives different output from sqlparse 0.6.1 without a dialect,
and the change isn't listed in :doc:`changes`, please `open an issue
<https://github.com/clouddwau/sqlparse/issues/new/choose>`_.
