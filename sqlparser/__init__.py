#
# Copyright (C) 2009-2020 the sqlparse authors and contributors
# <see AUTHORS file>
#
# This module is part of python-sqlparse and is released under
# the BSD License: https://opensource.org/licenses/BSD-3-Clause

"""Parse SQL statements."""

# Setup namespace
from collections.abc import Generator
from typing import IO, Any

from sqlparser import cli, dialects, engine, filters, formatter, sql, tokens
from sqlparser.engine import grouping
from sqlparser.engine.grouping import DEFAULT

__version__ = "0.9.0"
__all__ = ["cli", "dialects", "engine", "filters", "formatter", "sql", "tokens"]

Dialect = str | dict | None


def parse(
    sql: str, encoding: str | None = None, dialect: Dialect = None, *,
    max_grouping_depth: Any = DEFAULT, max_grouping_tokens: Any = DEFAULT
) -> tuple[sql.Statement, ...]:
    """Parse sql and return a list of statements.

    :param sql: A string containing one or more SQL statements.
    :param encoding: The encoding of the statement (optional).
    :param dialect: An ETLAtlas dialect id such as ``"tsql"``, or a profile
        dict (optional). See :func:`sqlparser.dialects.available`.
    :param max_grouping_depth: How deeply groups may nest (default:
        ``grouping.PARSE_MAX_GROUPING_DEPTH``, 250). None for no limit.
    :param max_grouping_tokens: How many tokens one group may hold (default:
        ``grouping.PARSE_MAX_GROUPING_TOKENS``, 500,000). None for no limit.
    :returns: A tuple of :class:`~sqlparser.sql.Statement` instances.
    :raises SQLParseError: if a limit is exceeded.
    """
    return tuple(parsestream(sql, encoding, dialect,
                             max_grouping_depth=max_grouping_depth,
                             max_grouping_tokens=max_grouping_tokens))


def parsestream(
    stream: str | bytes | IO[str] | IO[bytes], encoding: str | None = None,
    dialect: Dialect = None, *,
    max_grouping_depth: Any = DEFAULT, max_grouping_tokens: Any = DEFAULT
) -> Generator[sql.Statement, None, None]:
    """Parses sql statements from file-like object.

    :param stream: SQL text, or a text or binary file-like object. Bytes are
        decoded as for :func:`parse`.
    :param encoding: The encoding of the stream contents (optional).
    :param dialect: The SQL dialect (optional), as for :func:`parse`.
    :param max_grouping_depth: As for :func:`parse`.
    :param max_grouping_tokens: As for :func:`parse`.
    :returns: A generator of :class:`~sqlparser.sql.Statement` instances.
    """
    if max_grouping_depth is DEFAULT:
        max_grouping_depth = grouping.PARSE_MAX_GROUPING_DEPTH
    if max_grouping_tokens is DEFAULT:
        max_grouping_tokens = grouping.PARSE_MAX_GROUPING_TOKENS
    stack = engine.FilterStack(dialect=dialect,
                               max_grouping_depth=max_grouping_depth,
                               max_grouping_tokens=max_grouping_tokens)
    stack.enable_grouping()
    return stack.run(stream, encoding)


def format(
    sql: str, encoding: str | None = None, dialect: Dialect = None, *,
    max_grouping_depth: Any = DEFAULT, max_grouping_tokens: Any = DEFAULT,
    **options: Any
) -> str:
    """Format *sql* according to *options*.

    Available options are documented in :ref:`formatting`.

    In addition to the formatting options this function accepts the
    keyword "encoding" which determines the encoding of the statement, and
    "dialect", as for :func:`parse`.

    The grouping limits default to sqlparse 0.6.1's
    ``grouping.MAX_GROUPING_DEPTH`` (100) and
    ``grouping.MAX_GROUPING_TOKENS`` (10,000), lower than :func:`parse`'s:
    with ``reindent``, the output can grow with the square of a list's
    length. Pass *max_grouping_depth* / *max_grouping_tokens* to change them.

    :returns: The formatted SQL statement as string.
    """
    stack = engine.FilterStack(dialect=dialect,
                               max_grouping_depth=max_grouping_depth,
                               max_grouping_tokens=max_grouping_tokens)
    options = formatter.validate_options(options)
    stack = formatter.build_filter_stack(stack, options)
    if dialect is None:
        stack.postprocess.append(filters.SerializerUnicode())
        return "".join(stack.run(sql, encoding))
    # Dialect splitting can end a statement without ";" (T-SQL batches run
    # together), and the formatters strip the whitespace that separated it
    # from the next one. Keep the statements apart again.
    seps: list[str] = []
    stack.postprocess.append(filters.StatementSeparator(seps))
    stack.postprocess.append(filters.SerializerUnicode())
    parts = list(stack.run(sql, encoding))
    out = []
    for i, part in enumerate(parts):
        out.append(part)
        if i + 1 < len(parts) and seps[i] and part and parts[i + 1]:
            after = parts[i + 1]
            between = (part[len(part.rstrip()):]
                       + after[:len(after) - len(after.lstrip())])
            if not between or (seps[i] == '\n' and '\n' not in between):
                out.append(seps[i])
    return "".join(out)


def split(
    sql: str, encoding: str | None = None, strip_semicolon: bool = False,
    dialect: Dialect = None
) -> list[str]:
    """Split *sql* into single statements.

    :param sql: A string containing one or more SQL statements.
    :param encoding: The encoding of the statement (optional).
    :param strip_semicolon: If True, remove trailing semicolons
        (default: False).
    :param dialect: The SQL dialect (optional), as for :func:`parse`.
    :returns: A list of strings.
    """
    stack = engine.FilterStack(strip_semicolon=strip_semicolon, dialect=dialect)
    return [str(stmt).strip() for stmt in stack.run(sql, encoding)]
