sqlparser
=========

.. NOTE: This section duplicates the introduction from ../../README.md.
   It used to be included from README.rst directly. The README is Markdown
   now, so the text is kept in sync manually until the docs are migrated to
   Markdown as well.

A non-validating SQL parser for Python. Split scripts into statements, format
them, and walk their token tree.

sqlparser tokenizes SQL text and groups the parts it recognizes into a tree of
statements, clauses, identifiers and expressions. It accepts any input without
validating it, and makes no assumptions about a particular SQL dialect, so
vendor extensions and templated SQL parse too. It is a building block for
formatters, linters, editors and query analysis tools.

sqlparser is the `clouddwau <https://github.com/clouddwau>`_ fork of
`sqlparse <https://github.com/andialbrecht/sqlparse>`_ 0.6.1. It adds
security fixes, :ref:`dialect-aware <dialects>` lexing and splitting driven
by `ETLAtlas <https://github.com/clouddwau/ETLAtlas>`_ profiles, and a
JavaScript build. Without a dialect it behaves like sqlparse 0.6.1, apart
from the fixes listed in :ref:`migrating`.

.. code-block:: bash

   $ pip install clouddw-sqlparser

Requires Python 3.10+. Licensed under the
`New BSD license <https://opensource.org/licenses/BSD-3-Clause>`_.

Contents
--------

.. toctree::
   :maxdepth: 2

   intro
   migrating
   api
   dialects
   analyzing
   ui
   extending
   changes
   license
   indices


Resources
---------

Project page
   https://github.com/clouddwau/sqlparse

Package
   https://pypi.org/project/clouddw-sqlparser/

Bug tracker
   https://github.com/clouddwau/sqlparse/issues

Documentation
   https://clouddwau.github.io/sqlparse/

ETLAtlas, the dialect corpus and benchmark
   https://github.com/clouddwau/ETLAtlas

Upstream sqlparse
   https://github.com/andialbrecht/sqlparse
