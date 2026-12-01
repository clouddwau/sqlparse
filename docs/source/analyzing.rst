.. _analyze:

Analyzing the Parsed Statement
==============================

When the :meth:`~sqlparser.parse` function is called the returned value
is a tree-ish representation of the analyzed statements. The returned
objects can be used by applications to retrieve further information about
the parsed SQL.


Base Classes
------------

All returned objects inherit from these base classes.
The :class:`~sqlparser.sql.Token` class represents a single token and
:class:`~sqlparser.sql.TokenList` class is a group of tokens.
The latter provides methods for inspecting its child tokens.

.. autoclass:: sqlparser.sql.Token
   :members:

.. autoclass:: sqlparser.sql.TokenList
   :members:


SQL Representing Classes
------------------------

The following classes represent distinct parts of a SQL statement.

.. autoclass:: sqlparser.sql.Statement
   :members:

.. autoclass:: sqlparser.sql.Comment
   :members:

.. autoclass:: sqlparser.sql.Identifier
   :members:

.. autoclass:: sqlparser.sql.IdentifierList
   :members:

.. autoclass:: sqlparser.sql.Where
   :members:

.. autoclass:: sqlparser.sql.Case
   :members:

.. autoclass:: sqlparser.sql.Parenthesis
   :members:

.. autoclass:: sqlparser.sql.If
   :members:

.. autoclass:: sqlparser.sql.For
   :members:

.. autoclass:: sqlparser.sql.Assignment
   :members:

.. autoclass:: sqlparser.sql.Comparison
   :members:

