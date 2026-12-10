User Interfaces
===============

``sqlparser-format``
  The ``sqlparser-format`` command line script is installed with the
  package. It reads from stdin when the filename is ``-``, writes to stdout
  by default, and rewrites files in place with ``--in-place``. Run
  :command:`sqlparser-format --help` to list the options.

  .. code-block:: bash

     $ sqlparser-format --reindent --keywords upper query.sql
     $ sqlparser-format --dialect tsql --reindent - < proc.sql

  sqlparse installs the same tool as ``sqlformat``; both can be installed
  side by side.

Pre-commit Hook
^^^^^^^^^^^^^^^

``sqlparser`` can be integrated with `pre-commit <https://pre-commit.com/>`_
to automatically format SQL files before committing them to version control.

To use it, add the following to your ``.pre-commit-config.yaml``:

.. code-block:: yaml

   repos:
     - repo: https://github.com/clouddwau/sqlparse
       rev: v0.8.0  # Replace with the version you want to use
       hooks:
         - id: sqlparser-format

The hook will format your SQL files with basic indentation (``--reindent``) by default.

To customize formatting options, override the ``args`` parameter:

.. code-block:: yaml

   repos:
     - repo: https://github.com/clouddwau/sqlparse
       rev: v0.8.0
       hooks:
         - id: sqlparser-format
           args: [--in-place, --reindent, --keywords, upper, --identifiers, lower]

.. important::

   When overriding ``args``, you **must include** ``--in-place``, otherwise
   :command:`sqlparser-format` writes to stdout and the hook leaves your
   files unchanged.

Common formatting options include:

* ``--in-place``: Required - modify files in-place (always include this)
* ``--reindent`` or ``-r``: Reindent statements
* ``--keywords upper`` or ``-k upper``: Convert keywords to uppercase
* ``--identifiers lower`` or ``-i lower``: Convert identifiers to lowercase
* ``--indent_width 4``: Set indentation width to 4 spaces
* ``--strip-comments``: Remove comments from SQL
* ``--dialect tsql``: Read the input as a :ref:`dialect <dialects>`

Run ``sqlparser-format --help`` for a complete list of formatting options.

After adding the configuration, install the pre-commit hooks:

.. code-block:: bash

   pre-commit install

The hook will now run automatically before each commit. You can also run
it manually on all files:

.. code-block:: bash

   pre-commit run sqlparser-format --all-files
