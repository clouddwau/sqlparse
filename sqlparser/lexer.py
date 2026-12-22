#
# Copyright (C) 2009-2020 the sqlparse authors and contributors
# <see AUTHORS file>
#
# This module is part of python-sqlparse and is released under
# the BSD License: https://opensource.org/licenses/BSD-3-Clause

"""SQL Lexer"""
import re

# This code is based on the SqlLexer in pygments.
# http://pygments.org/
# It's separated from the rest of pygments to increase performance
# and to allow some customizations.
from io import IOBase
from threading import Lock

from sqlparser import keywords, tokens
from sqlparser.utils import consume


class Lexer:
    """The Lexer supports configurable syntax.
    To add support for additional keywords, use the `add_keywords` method."""

    _default_instance = None
    _lock = Lock()
    _dialect_instances = {}
    _dialect_lock = Lock()

    # Whether /* */ comments nest; set from the profile of a dialect.
    nested_comments = False

    # Development notes:
    # - This class is prepared to be able to support additional SQL dialects
    #   in the future by adding additional functions that take the place of
    #   the function default_initialization().
    # - The lexer class uses an explicit singleton behavior with the
    #   instance-getter method get_default_instance(). This mechanism has
    #   the advantage that the call signature of the entry-points to the
    #   sqlparser library are not affected. Also, usage of sqlparser in third
    #   party code does not need to be adapted. On the other hand, the current
    #   implementation does not easily allow for multiple SQL dialects to be
    #   parsed in the same process.
    #   Such behavior can be supported in the future by passing a
    #   suitably initialized lexer object as an additional parameter to the
    #   entry-point functions (such as `parse`). Code will need to be written
    #   to pass down and utilize such an object. The current implementation
    #   is prepared to support this thread safe approach without the
    #   default_instance part needing to change interface.

    @classmethod
    def get_default_instance(cls):
        """Returns the lexer instance used internally
        by the sqlparser core functions."""
        with cls._lock:
            if cls._default_instance is None:
                cls._default_instance = cls()
                cls._default_instance.default_initialization()
        return cls._default_instance

    @classmethod
    def for_dialect(cls, dialect=None):
        """Return the lexer for `dialect`.

        `dialect` is an ETLAtlas dialect id such as ``'tsql'`` or
        ``'bigquery'`` (see :func:`sqlparser.dialects.available`), or a
        profile dict with a ``lexical`` key. ``None`` returns the default
        lexer, which behaves like sqlparse 0.6.1.

        Dialect lexers are built once and cached. Unlike the default
        instance they are not meant to be changed with :meth:`add_keywords`.
        """
        if dialect is None:
            return cls.get_default_instance()
        from sqlparser import dialects
        key = dialects.cache_key(dialect)
        lexer = cls._dialect_instances.get(key)
        if lexer is None:
            lexer = cls()
            lexer.dialect_initialization(dialect)
            with cls._dialect_lock:
                lexer = cls._dialect_instances.setdefault(key, lexer)
        return lexer

    def dialect_initialization(self, dialect):
        """Initialize the lexer for `dialect` (see :meth:`for_dialect`)."""
        from sqlparser import dialects
        self.default_initialization()
        self.set_SQL_REGEX(dialects.sql_regex(dialect))
        self.nested_comments = dialects.nested_comments(dialect)
        self.add_keywords(dialects.extra_keywords(dialect))
        self.dialect = dialects.get(dialect)
        self.split_rules = dialects.split_rules(dialect)
        if self.split_rules.delimiter_command:
            self._delimiter_command = dialects.DelimiterCommand(
                self.split_rules.delimiter_command)

    def default_initialization(self):
        """Initialize the lexer with default dictionaries.
        Useful if you need to revert custom syntax settings."""
        self.clear()
        self.set_SQL_REGEX(keywords.SQL_REGEX)
        self.add_keywords(keywords.KEYWORDS_COMMON)
        self.add_keywords(keywords.KEYWORDS_ORACLE)
        self.add_keywords(keywords.KEYWORDS_MYSQL)
        self.add_keywords(keywords.KEYWORDS_PLPGSQL)
        self.add_keywords(keywords.KEYWORDS_HQL)
        self.add_keywords(keywords.KEYWORDS_MSACCESS)
        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)
        self.add_keywords(keywords.KEYWORDS_BIGQUERY)
        self.add_keywords(keywords.KEYWORDS)

    def clear(self):
        """Clear all syntax configurations.
        Useful if you want to load a reduced set of syntax configurations.
        After this call, regexps and keyword dictionaries need to be loaded
        to make the lexer functional again."""
        self._SQL_REGEX = []
        self._keywords = []
        self._stateful = False
        self.dialect = None
        self.split_rules = None
        self._delimiter_command = None
        self.nested_comments = False

    def set_SQL_REGEX(self, SQL_REGEX):
        """Set the list of regex that will parse the SQL."""
        FLAGS = re.IGNORECASE | re.UNICODE
        self._SQL_REGEX = [
            (re.compile(rx, FLAGS).match if isinstance(rx, str) else rx, tt)
            for rx, tt in SQL_REGEX
        ]
        # Rules with per-call state (sqlparser.dialects.StatefulRule).
        self._stateful = any(hasattr(rx, 'fresh') for rx, _ in SQL_REGEX)

    def add_keywords(self, keywords):
        """Add keyword dictionaries. Keywords are looked up in the same order
        that dictionaries were added."""
        self._keywords.append(keywords)

    def is_keyword(self, value):
        """Checks for a keyword.

        If the given value is in one of the KEYWORDS_* dictionary
        it's considered a keyword. Otherwise, tokens.Name is returned.
        """
        val = value.upper()
        for kwdict in self._keywords:
            if val in kwdict:
                return kwdict[val], value
        else:
            return tokens.Name, value

    def get_tokens(self, text, encoding=None):
        """
        Return an iterable of (tokentype, value) pairs generated from
        `text`. If `unfiltered` is set to `True`, the filtering mechanism
        is bypassed even if filters are defined.

        Also preprocess the text, i.e. expand tabs and strip it if
        wanted and applies registered filters.

        Split ``text`` into (tokentype, text) pairs.

        ``stack`` is the initial stack (default: ``['root']``)
        """
        # A text stream reads as str, a binary one (BytesIO, GzipFile, a
        # file opened with 'rb') as bytes, decoded below.
        if isinstance(text, IOBase):
            text = text.read()

        if isinstance(text, str):
            pass
        elif isinstance(text, bytes):
            if encoding:
                text = text.decode(encoding)
            else:
                try:
                    text = text.decode('utf-8')
                except UnicodeDecodeError:
                    # latin-1 maps every byte to one character. The old
                    # 'unicode-escape' fallback also decoded escape
                    # sequences such as \x27 in the SQL text, which could
                    # turn data into a quote and split one statement in two.
                    text = text.decode('latin-1')
        else:
            raise TypeError(f"Expected text or file-like object, got {type(text)!r}")

        delimited_spans = keywords.find_delimited_spans(
            text, self.nested_comments)
        span_openers = delimited_spans.openers

        rules = self._SQL_REGEX
        if self._stateful:
            rules = [(rx.fresh() if hasattr(rx, 'fresh') else rx, tt)
                     for rx, tt in rules]

        # Set only if the text may contain a command such as DELIMITER //.
        client = (self._delimiter_command.fresh(text)
                  if self._delimiter_command is not None else None)

        iterable = enumerate(text)
        active = rules
        for pos, char in iterable:
            if client is not None:
                found = client.match(pos)
                if found is not None:
                    yield from found
                    consume(iterable, sum(len(v) for _, v in found) - 1)
                    continue
                active = client.rules(pos, rules)

            for rexmatch, action in active:
                m = rexmatch(text, pos)

                if not m:
                    continue
                end = m.end()
                if action is keywords.PROCESS_AS_DELIMITED:
                    # Only positions the lexer actually reaches may open a
                    # dollar-quoted literal or a multiline comment; a
                    # delimiter inside a string literal or behind a "--"
                    # comment is skipped along with its surrounding token
                    # and never resolved. An opener without a closer falls
                    # through to the next rule.
                    if pos not in span_openers:
                        continue
                    resolved = delimited_spans.resolve(pos)
                    if resolved is None:
                        continue
                    end, ttype = resolved
                    if client is not None and client.cuts(ttype, pos, end):
                        continue
                    yield ttype, text[pos:end]
                elif isinstance(action, tokens._TokenType):
                    if client is not None and client.cuts(action, pos, end):
                        continue
                    yield action, m.group()
                elif action is keywords.PROCESS_AS_KEYWORD:
                    if (client is not None
                            and client.cuts(tokens.Keyword, pos, end)):
                        continue
                    yield self.is_keyword(m.group())

                consume(iterable, end - pos - 1)
                break
            else:
                if client is not None:
                    client.cuts(tokens.Error, pos, pos + 1)
                yield tokens.Error, char


def tokenize(sql, encoding=None, dialect=None):
    """Tokenize sql.

    Tokenize *sql* using the :class:`Lexer` for *dialect* and return a
    2-tuple stream of ``(token type, value)`` items.
    """
    return Lexer.for_dialect(dialect).get_tokens(sql, encoding)
