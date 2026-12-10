Extending :mod:`sqlparser`
=========================

.. module:: sqlparser
   :synopsis: Extending parsing capability of sqlparser.
   :no-index:

The :mod:`sqlparser` module uses a sql grammar that was tuned through usage and numerous
PR to fit a broad range of SQL syntaxes, but it cannot cater to every given case since
some SQL dialects have adopted conflicting meanings of certain keywords. Sqlparse
therefore exposes a mechanism to configure the fundamental keywords and regular
expressions that parse the language as described below.

If you find an adaptation that works for your specific use-case. Please consider
contributing it back to the community by opening a PR on
`GitHub <https://github.com/andialbrecht/sqlparse>`_.

Configuring the Lexer
---------------------

The lexer is a singleton class that breaks down the stream of characters into language
tokens. It does this by using a sequence of regular expressions and keywords that are
listed in the file ``sqlparser.keywords``. Instead of applying these fixed grammar
definitions directly, the lexer is default initialized in its method called
``default_initialization()``. As an api user, you can adapt the Lexer configuration by
applying your own configuration logic. To do so, start out by clearing previous
configurations with ``.clear()``, then apply the SQL list with
``.set_SQL_REGEX(SQL_REGEX)``, and apply keyword lists with ``.add_keywords(KEYWORDS)``.

You can do so by re-using the expressions in ``sqlparser.keywords`` (see example below),
leaving parts out, or by making up your own master list.

The first rule of the default list, marked ``PROCESS_AS_DELIMITED``, reads
dollar-quoted literals (``$tag$...$tag$``) and multiline comments
(``/* ... */``). They are found by a scanner rather than a regular
expression, so the rule's pattern only matches the opener. Keep the rule to
keep those tokens; rules you put before it take precedence over it.

See the expected types of the arguments by inspecting their structure in
``sqlparser.keywords``.

.. important::

   ``.clear()`` removes *all* keyword dictionaries. Any dictionary that is
   not added back afterwards is no longer recognized, so make sure to re-add
   every dictionary you rely on. The full default set is listed in
   ``Lexer.default_initialization()``.

The following example adds support for the expression ``ZORDER BY``, and adds ``BAR`` as
a keyword to the lexer:

..  code-block:: python

    import re

    import sqlparser
    from sqlparser import keywords
    from sqlparser.lexer import Lexer

    # get the lexer singleton object to configure it
    lex = Lexer.get_default_instance()

    # Clear the default configurations.
    # After this call, reg-exps and keyword dictionaries need to be loaded
    # to make the lexer functional again.
    lex.clear()

    my_regex = (r"ZORDER\s+BY\b", sqlparser.tokens.Keyword)

    # slice the default SQL_REGEX to inject the custom object
    lex.set_SQL_REGEX(
        keywords.SQL_REGEX[:39]
        + [my_regex]
        + keywords.SQL_REGEX[39:]
    )

    # add the default keyword dictionaries
    lex.add_keywords(keywords.KEYWORDS_COMMON)
    lex.add_keywords(keywords.KEYWORDS_ORACLE)
    lex.add_keywords(keywords.KEYWORDS_MYSQL)
    lex.add_keywords(keywords.KEYWORDS_PLPGSQL)
    lex.add_keywords(keywords.KEYWORDS_HQL)
    lex.add_keywords(keywords.KEYWORDS_MSACCESS)
    lex.add_keywords(keywords.KEYWORDS_SNOWFLAKE)
    lex.add_keywords(keywords.KEYWORDS_BIGQUERY)
    lex.add_keywords(keywords.KEYWORDS)

    # add a custom keyword dictionary
    lex.add_keywords({'BAR': sqlparser.tokens.Keyword})

    # no configuration is passed here. The lexer is used as a singleton.
    sqlparser.parse("select * from foo zorder by bar;")
