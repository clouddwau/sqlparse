.. _dialect-list:

Dialects
========

Each dialect is an `ETLAtlas <https://github.com/clouddwau/ETLAtlas>`_
dialect profile, bundled with the package in
``sqlparser/dialects/etlatlas-profiles.json``. Pass its id, or one of its
aliases, as ``dialect=``; :ref:`dialects` explains what a dialect changes.

.. include:: _generated/dialect_table.rst

The table is generated from :func:`sqlparser.dialects.available` and the
profiles when these docs are built.

* **Strings** and **Identifiers** are the opening and closing quotes.
* **String escapes** are the ways to put a quote inside a string: ``''`` is
  a doubled quote, ``\`` a backslash.
* **Batch separator** is the line (``GO``, ``/``) that ends a batch.
* **``;`` required** says whether statements must end with ``;``. Where it
  is not, a statement also ends before a keyword that starts the next one.
* **Batch statements** says whether some statements, such as T-SQL
  procedures, run to the next separator whatever they contain.

Inspecting a dialect
--------------------

.. code-block:: python

   >>> from sqlparser import dialects
   >>> dialects.available()
   ['azure-sql', 'bigquery', 'databricks', ...]
   >>> dialects.get('mssql')['name']
   'Transact-SQL (Microsoft SQL Server)'
   >>> dialects.split_rules('tsql').separator
   'GO'

.. autofunction:: sqlparser.dialects.available

.. autofunction:: sqlparser.dialects.get

.. autofunction:: sqlparser.dialects.profiles_version

.. autofunction:: sqlparser.dialects.split_rules

Custom profiles
---------------

``dialect=`` also takes a dict in the shape of one profile, with a
``lexical`` key. Start from a bundled one:

.. code-block:: python

   >>> import copy
   >>> profile = copy.deepcopy(dialects.get('tsql'))
   >>> profile['lexical']['batch_separator'] = None
   >>> sqlparser.split('SELECT 1\nGO\nSELECT 2', dialect=profile)

Anything a profile does not record keeps the default behaviour.

Adding or changing a dialect
----------------------------

Dialect facts, such as separators, quotes and block forms, live in ETLAtlas,
not in this package: each comes with corpus cases that test it. To add a
dialect or correct one, open a `dialect request
<https://github.com/clouddwau/sqlparse/issues/new?template=dialect_request.yml>`_
here, or an issue or case on ETLAtlas. When the profiles are re-exported
from ETLAtlas, the new ``etlatlas-profiles.json`` is copied into the
package; it is never edited by hand.
