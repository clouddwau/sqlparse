#
# Copyright (C) 2009-2020 the sqlparse authors and contributors
# <see AUTHORS file>
#
# This module is part of python-sqlparse and is released under
# the BSD License: https://opensource.org/licenses/BSD-3-Clause

"""filter"""

from sqlparser.engine import grouping
from sqlparser.engine.statement_splitter import StatementSplitter
from sqlparser.exceptions import SQLParseError
from sqlparser.filters import StripTrailingSemicolonFilter
from sqlparser.lexer import Lexer


class FilterStack:
    """Lexes, splits, groups and filters SQL.

    `dialect` picks the lexer (see :meth:`sqlparser.lexer.Lexer.for_dialect`);
    `lexer` passes one directly. Without either, the default lexer is used.

    `max_grouping_depth` and `max_grouping_tokens` are the grouping limits
    (see :func:`sqlparser.engine.grouping.group`); by default, the
    module-level MAX_GROUPING_DEPTH and MAX_GROUPING_TOKENS.
    """

    def __init__(self, strip_semicolon=False, dialect=None, lexer=None,
                 max_grouping_depth=grouping.DEFAULT,
                 max_grouping_tokens=grouping.DEFAULT):
        if lexer is None:
            lexer = Lexer.for_dialect(dialect)
        self.lexer = lexer
        self.max_grouping_depth = max_grouping_depth
        self.max_grouping_tokens = max_grouping_tokens
        self.preprocess = []
        self.stmtprocess = []
        self.postprocess = []
        self._grouping = False
        if strip_semicolon:
            self.stmtprocess.append(StripTrailingSemicolonFilter())

    def enable_grouping(self):
        self._grouping = True

    def run(self, sql, encoding=None):
        try:
            stream = self.lexer.get_tokens(sql, encoding)
            # Process token stream
            for filter_ in self.preprocess:
                stream = filter_.process(stream)

            stream = StatementSplitter(
                getattr(self.lexer, 'split_rules', None)).process(stream)

            # Output: Stream processed Statements
            for stmt in stream:
                if self._grouping:
                    stmt = grouping.group(stmt, self.max_grouping_depth,
                                          self.max_grouping_tokens)

                for filter_ in self.stmtprocess:
                    filter_.process(stmt)

                for filter_ in self.postprocess:
                    stmt = filter_.process(stmt)

                yield stmt
        except RecursionError as err:
            raise SQLParseError('Maximum recursion depth exceeded') from err
