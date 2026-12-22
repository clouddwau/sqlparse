#
# Copyright (C) 2009-2020 the sqlparse authors and contributors
# <see AUTHORS file>
#
# This module is part of python-sqlparse and is released under
# the BSD License: https://opensource.org/licenses/BSD-3-Clause

from sqlparser import sql
from sqlparser import tokens as T
from sqlparser.dialects import DelimiterCommand

# Tokens that stay with a statement after its end: spaces and a comment on
# the same line. Compared by equality, so a newline starts the next
# statement (as in sqlparse 0.6.1).
EOS_TTYPE = T.Whitespace, T.Comment.Single

# For dialects whose statements need no terminator (T-SQL): keywords that
# start a statement. A statement already under way ends before one of them,
# unless it continues there (see StatementSplitter._continues).
STARTERS = frozenset((
    'SELECT', 'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'TRUNCATE', 'CREATE',
    'ALTER', 'DROP', 'DECLARE', 'SET', 'EXEC', 'EXECUTE', 'IF', 'WHILE',
    'BEGIN', 'RETURN', 'PRINT', 'RAISERROR', 'THROW', 'USE', 'GRANT',
    'REVOKE', 'DENY', 'RENAME', 'COPY', 'COMMIT', 'ROLLBACK', 'SAVE', 'OPEN',
    'FETCH', 'CLOSE', 'DEALLOCATE', 'BREAK', 'CONTINUE', 'GOTO', 'WAITFOR',
    'BACKUP', 'RESTORE', 'CHECKPOINT', 'DBCC', 'KILL', 'BULK',
))

# A starter right after one of these is part of the statement.
CONTINUE_AFTER = frozenset((
    'SELECT', 'DISTINCT', 'ALL', 'TOP', 'FROM', 'WHERE', 'JOIN', 'AND', 'OR',
    'NOT', 'IN', 'IS', 'LIKE', 'BETWEEN', 'CASE', 'WHEN', 'INTO', 'SET',
    'TABLE', 'UNION', 'UNION ALL', 'EXCEPT', 'INTERSECT', 'MINUS',
    'WITH', 'FOR', 'OF', 'TO', 'BY', 'HAVING', 'INSTEAD', 'AFTER', 'BEFORE',
    'GRANT', 'REVOKE', 'DENY', 'BULK', 'EXISTS', 'ANY', 'SOME', 'OVER',
    'USING', 'OUTPUT', 'RETURNS',
))

# A starter right after one of these begins a statement nested in this one:
# IF ... THEN/ELSE UPDATE, MERGE ... THEN INSERT, CREATE VIEW ... AS SELECT.
BODY_AFTER = frozenset(('THEN', 'ELSE', 'AS'))

# A FROM right after one of these, or at the start of a statement, begins a
# query written FROM-first: FROM t SELECT a (Fabric). Its SELECT is part of it.
FROM_FIRST_AFTER = BODY_AFTER | {'UNION', 'UNION ALL', 'EXCEPT', 'INTERSECT'}

# The statement after WITH ... AS (...).
CTE_MAIN = frozenset(('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'MERGE'))


def _first_word(value):
    words = value.split(None, 1)
    return words[0].upper() if words else ''


def _significant(ttype):
    return not (ttype in T.Whitespace or ttype in T.Comment)


def _lookahead(stream):
    """Yield (ttype, value, nxt, eol) for each token of `stream`.

    For a significant token (not whitespace or a comment), `nxt` is the next
    significant (ttype, value), or None at the end of the stream, and `eol`
    is True if a line ends before it. Other tokens get (None, False).
    """
    held = None
    trail = []
    for ttype, value in stream:
        if not _significant(ttype):
            if held is None:
                yield ttype, value, None, False
            else:
                trail.append((ttype, value))
            continue
        if held is not None:
            eol = any('\n' in v or '\r' in v for _, v in trail)
            yield held[0], held[1], (ttype, value), eol
            for tt, v in trail:
                yield tt, v, None, False
            trail = []
        held = (ttype, value)
    if held is not None:
        yield held[0], held[1], None, True
        for tt, v in trail:
            yield tt, v, None, False


class StatementSplitter:
    """Filter that split stream at individual statements

    Without a dialect it splits as sqlparse 0.6.1 does, apart from the bug
    fixes listed in the CHANGELOG. With one (an
    ETLAtlas dialect id, a profile dict or
    :class:`sqlparser.dialects.SplitRules`), it follows the profile:

    * the batch separator (``GO``, ``/``) ends a statement when it is alone
      on its line, and is a statement of its own;
    * a batch statement (a T-SQL procedure, a PL/SQL block) runs to the
      separator, whatever it contains;
    * a line command (a BTEQ dot-command) is a statement of its own that
      ends with its line;
    * a delimiter command (MySQL's ``DELIMITER //``) is a statement of its own
      too; until the next one, only the delimiter it sets ends a statement,
      and it is one of its own, like a batch separator;
    * where statements need no terminator, a statement also ends before a
      keyword that starts the next one;
    * IF, LOOP, FOR and WHILE open a block inside BEGIN ... END only if the
      profile records an END IF, END LOOP, ... for them;
    * some BEGINs open no block (Teradata's ``BEGIN LOADING``).
    """

    def __init__(self, dialect=None):
        if dialect is not None:
            from sqlparser import dialects
            if not isinstance(dialect, dialects.SplitRules):
                dialect = dialects.split_rules(dialect)
        self._rules = dialect
        self._line_blank = True
        self._delimiter = None  # set by a delimiter command; None: ";"
        self._reset()

    def _reset(self):
        """Set the filter attributes to its default values"""
        self._block_stack = []
        self._parenthesis_level = 0
        self._unconfirmed_start = None
        self._is_create = False
        self._seen_begin = False

        self.consume_ws = False
        self.tokens = []
        self.level = 0

        # Dialect splitting only.
        self._content = False  # a significant token seen
        self._head = []  # leading words, while a batch statement may start so
        self._head_open = bool(self._rules and self._rules.batch_statements)
        self._batch = False  # a batch statement: runs to the separator
        self._line_cmd = False
        # The innermost statement (an IF's body, a CTE's SELECT, ...): its
        # first word, and what it has seen at the top level so far.
        self._verb = None
        self._body = False  # an IF or WHILE that waits for its statement
        self._cte = False  # a WITH that waits for its statement
        self._from_first = False  # a FROM that waits for its SELECT
        self._seen = set()
        self._prev = self._prev2 = (None, None)  # (ttype, upper value)

    def _opens_block(self, unified):
        nested = self._rules.nested_blocks
        return unified in nested or (
            unified in ('FOR', 'WHILE') and 'LOOP' in nested)

    def _handle_nested_block(self, unified):
        """Check for nested loop or control structures inside a block"""
        if (self._rules is not None
                and self._rules.nested_blocks is not None
                and unified in ('FOR', 'WHILE', 'LOOP', 'IF')
                and not self._opens_block(unified)):
            return None
        if unified == 'FOR':
            self._unconfirmed_start = 'FOR'
            return 0
        if unified == 'WHILE':
            self._unconfirmed_start = 'WHILE'
            return 0
        if unified in ('LOOP', 'DO'):
            if self._unconfirmed_start in ('FOR', 'WHILE'):
                self._block_stack.append(self._unconfirmed_start)
                self._unconfirmed_start = None
                return 1
            if unified == 'LOOP':
                self._block_stack.append('LOOP')
                return 1
        if unified in ('IF', 'CASE'):
            self._block_stack.append(unified)
            return 1
        return None

    def _handle_closing_keyword(self, unified):
        """Handle closing keywords for blocks"""
        if unified == 'END IF':
            if self._block_stack and self._block_stack[-1] == 'IF':
                self._block_stack.pop()
                return -1
        elif unified == 'END FOR':
            if self._block_stack and self._block_stack[-1] == 'FOR':
                self._block_stack.pop()
                return -1
        elif unified == 'END WHILE':
            if self._block_stack and self._block_stack[-1] == 'WHILE':
                self._block_stack.pop()
                return -1
        elif unified == 'END LOOP':
            if (self._block_stack and
                    self._block_stack[-1] in ('LOOP', 'FOR', 'WHILE')):
                self._block_stack.pop()
                return -1
        elif unified == 'END CASE':
            if self._block_stack and self._block_stack[-1] == 'CASE':
                self._block_stack.pop()
                return -1
        elif unified == 'END':
            if self._block_stack:
                self._block_stack.pop()
            return -1
        return 0

    def _change_splitlevel(self, ttype, value):
        """Get the new split level (increase, decrease or remain equal)"""

        # Semicolon resets unconfirmed loop starters
        # and handles standalone BEGIN;
        if ttype is T.Punctuation and value == ';':
            self._unconfirmed_start = None
            if self._seen_begin:
                self._seen_begin = False
                if self._block_stack and self._block_stack[-1] == 'BEGIN':
                    self._block_stack.pop()
                    return -1
            return 0

        # parenthesis increase/decrease a level
        if ttype is T.Punctuation and value == '(':
            self._parenthesis_level += 1
            return 1
        elif ttype is T.Punctuation and value == ')':
            self._parenthesis_level = max(0, self._parenthesis_level - 1)
            return -1
        elif ttype not in T.Keyword:  # if normal token return
            return 0

        # Everything after here is ttype = T.Keyword. The lexer keeps the
        # whitespace inside multi-word keywords ("END  IF", "END\nLOOP").
        unified = ' '.join(value.upper().split())

        # DDL Create though can contain more words such as "or replace"
        if ttype is T.Keyword.DDL and unified.startswith('CREATE'):
            self._is_create = True
            return 0

        # Handle DECLARE block start (only for CREATE statements)
        if unified == 'DECLARE' and self._is_create and not self._block_stack:
            self._block_stack.append('DECLARE')
            return 1

        # Handle BEGIN block start
        if unified == 'BEGIN':
            self._seen_begin = True
            # Transition DECLARE to BEGIN if present
            if self._block_stack and self._block_stack[-1] == 'DECLARE':
                self._block_stack.pop()
                self._block_stack.append('BEGIN')
                return 0
            else:
                self._block_stack.append('BEGIN')
                return 1

        # Issue826: If we see a transaction keyword after BEGIN,
        # it's a transaction statement, not a block. READ and ISOLATION
        # start a transaction mode (BEGIN READ WRITE, BEGIN ISOLATION
        # LEVEL ..., Redshift and PostgreSQL; sqlparse PR #844).
        if self._seen_begin and \
                (ttype is T.Keyword or ttype is T.Name) and \
                unified in ('TRANSACTION', 'WORK', 'TRAN',
                            'DISTRIBUTED', 'DEFERRED',
                            'IMMEDIATE', 'EXCLUSIVE',
                            'READ', 'ISOLATION'):
            self._seen_begin = False
            if self._block_stack and self._block_stack[-1] == 'BEGIN':
                self._block_stack.pop()
                return -1
            return 0

        # Inside a block, check for nested loop or control structures
        if 'BEGIN' in self._block_stack:
            res = self._handle_nested_block(unified)
            if res is not None:
                return res

        # Handle closing keywords
        return self._handle_closing_keyword(unified)

    def process(self, stream):
        """Process the stream"""
        if self._rules is not None:
            yield from self._process_dialect(stream)
            return

        EOS_TTYPE = T.Whitespace, T.Comment.Single

        # Run over all stream tokens
        for ttype, value in stream:
            # Yield token if we finished a statement and there's no whitespaces
            # It will count newline token as a non whitespace. In this context
            # whitespace ignores newlines.
            # why don't multi line comments also count?
            if self.consume_ws and ttype not in EOS_TTYPE:
                yield sql.Statement(self.tokens)

                # Reset filter and prepare to process next statement
                self._reset()

            # Change current split level (increase, decrease or remain equal)
            self.level += self._change_splitlevel(ttype, value)

            # Append the token to the current statement
            self.tokens.append(sql.Token(ttype, value))

            # Check if we get the end of a statement
            # Issue762: Allow GO (or "GO 2") as statement splitter.
            # When implementing a language toggle, it's not only to add
            # keywords it's also to change some rules, like this splitting
            # rule.
            # Issue809: Ignore semicolons inside BEGIN...END blocks, but handle
            # standalone BEGIN; as a transaction statement
            if ttype is T.Punctuation and value == ';':
                self._seen_begin = False
                # Split on semicolon if not inside a BEGIN...END block
                if self.level <= 0 and 'BEGIN' not in self._block_stack:
                    self.consume_ws = True
            elif ttype is T.Keyword and value.split()[0] == 'GO':
                self.consume_ws = True
            elif (ttype not in (T.Whitespace, T.Newline, T.Comment.Single,
                                T.Comment.Multiline)
                  and not (ttype is T.Keyword and value.upper() == 'BEGIN')):
                # Reset _seen_begin if we see a non-whitespace, non-comment
                # token but not for BEGIN itself (which just set the flag)
                self._seen_begin = False

        # Yield pending statement (if any)
        if self.tokens and not all(t.is_whitespace for t in self.tokens):
            yield sql.Statement(self.tokens)

    # --- dialect splitting ---------------------------------------------------

    @staticmethod
    def _statement(tokens):
        stmt = sql.Statement(tokens)
        stmt.dialect_types = True
        return stmt

    def _process_dialect(self, stream):
        rules = self._rules
        for ttype, value, nxt, eol in _lookahead(stream):
            if self._line_cmd and ttype in T.Newline:
                # The newline starts the next statement, as after a ';'.
                self._line_cmd = False
                self.consume_ws = True
            if self.consume_ws and ttype not in EOS_TTYPE:
                yield self._statement(self.tokens)
                self._reset()

            significant = _significant(ttype)
            if self._line_cmd:
                self.tokens.append(sql.Token(ttype, value))
                if ttype in T.Comment.Single:  # it ends with the line
                    self._line_cmd = False
                    self.consume_ws = True
            elif (ttype is T.Command and rules.delimiter_command
                  and value.upper() == rules.delimiter_command):
                if self._content:
                    yield self._statement(self.tokens)
                    self._reset()
                self.tokens.append(sql.Token(ttype, value))
                self._content = True
                self._line_cmd = True
                if nxt is not None and nxt[0] is T.Command:
                    self._delimiter = DelimiterCommand.delimiter(nxt[1])
            elif self._delimiter is not None:
                if ttype is T.Punctuation and value == self._delimiter:
                    if self._content:
                        yield self._statement(self.tokens)
                        self._reset()
                    self.consume_ws = True
                self.tokens.append(sql.Token(ttype, value))
                if significant or value.startswith('/*!'):
                    self._content = True  # the server runs a /*! comment
            elif (significant and rules.separator and self._line_blank
                  and eol and _first_word(value) == rules.separator):
                # Whitespace and comments before it join the separator.
                if self._content:
                    yield self._statement(self.tokens)
                    self._reset()
                self.tokens.append(sql.Token(ttype, value))
                self._content = True
                self.consume_ws = True
            elif (significant and rules.line_commands and self._line_blank
                  and not self._content
                  and value.startswith(rules.line_commands)):
                self.tokens.append(sql.Token(ttype, value))
                self._content = True
                self._line_cmd = True
            elif self._batch:
                self.tokens.append(sql.Token(ttype, value))
            else:
                yield from self._split_token(ttype, value, nxt, significant)

            if ttype in T.Newline or (ttype in T.Comment.Single
                                      and value.endswith(('\n', '\r'))):
                self._line_blank = True
            elif ttype not in T.Whitespace:
                self._line_blank = False

        if self.tokens and not all(t.is_whitespace for t in self.tokens):
            yield self._statement(self.tokens)

    def _head_match(self, value):
        """The statement's leading words with `value`'s added, and whether
        they make a batch statement ('full') or may yet ('prefix'), or None.
        """
        words = self._head + value.upper().split()
        n = len(words)
        found = None
        for seq in self._rules.batch_statements:
            if n <= len(seq) and all(w in alts for w, alts in zip(words, seq[:n], strict=True)):
                if n == len(seq):
                    return words, 'full'
                found = words, 'prefix'
        return found

    def _split_token(self, ttype, value, nxt, significant):
        """Add a token outside separators, line and batch statements."""
        kind = None
        if significant:
            word = _first_word(value)
            head = self._head_match(value) if self._head_open else None
            if head is None:
                self._head_open = False
                if (self._rules.no_terminator and self._content
                        and self.level <= 0 and not self._block_stack
                        and self._parenthesis_level == 0
                        and self._is_starter(ttype, word)):
                    kind = self._continues(ttype, word, nxt)
                    if kind is None:
                        yield from self._cut()
                        head = (self._head_match(value) if self._head_open
                                else None)
                        self._head_open = head is not None
            if head is not None:
                self._head, state = head
                if state == 'full':
                    self._head_open = False
                    self._batch = True
                    self.tokens.append(sql.Token(ttype, value))
                    self._content = True
                    return
            if self._rules.no_terminator:
                self._track(ttype, value, word, kind)
            self._content = True

        # As sqlparse 0.6.1, without its GO rule.
        level_ttype = ttype
        if (self._seen_begin and ttype in T.Name
                and value.upper() in ('TRAN', 'TRANSACTION', 'WORK')):
            # BEGIN TRAN: T-SQL lexes TRAN as a name, and 0.6.1 only looks
            # for keywords after BEGIN.
            level_ttype = T.Keyword
        if not (self._ends_repeat(ttype, value, nxt)
                or self._opens_nothing(ttype, value, nxt)):
            self.level += self._change_splitlevel(level_ttype, value)
        self.tokens.append(sql.Token(ttype, value))
        if ttype is T.Punctuation and value == ';':
            self._seen_begin = False
            if self.level <= 0 and 'BEGIN' not in self._block_stack:
                self.consume_ws = True
        elif (ttype not in (T.Whitespace, T.Newline, T.Comment.Single,
                            T.Comment.Multiline)
              and not (ttype is T.Keyword and value.upper() == 'BEGIN')):
            self._seen_begin = False

    def _ends_repeat(self, ttype, value, nxt):
        """True for the END of END REPEAT, which lexes as two keywords.
        REPEAT opens no block here (it is also a function), so its END must
        not close the one around it."""
        nested = self._rules.nested_blocks
        return (ttype in T.Keyword and value.upper() == 'END'
                and nxt is not None and nxt[1].upper() == 'REPEAT'
                and nested is not None and 'REPEAT' in nested
                and self._block_stack[-1:] != ['CASE'])

    def _opens_nothing(self, ttype, value, nxt):
        """True for a BEGIN that is a statement of its own (BEGIN LOADING)."""
        plain = self._rules.non_block_begins
        return (bool(plain) and ttype in T.Keyword and nxt is not None
                and f'{value} {nxt[1]}'.upper() in plain)

    def _cut(self):
        """Yield the statement so far and start the next with what follows
        its last significant token, less the spaces and comment that end
        its line."""
        tokens = self.tokens
        i = len(tokens)
        while i and not _significant(tokens[i - 1].ttype):
            i -= 1
        while i < len(tokens) and tokens[i].ttype in EOS_TTYPE:
            i += 1
        yield self._statement(tokens[:i])
        self._reset()
        self.tokens = tokens[i:]

    def _is_starter(self, ttype, word):
        if word not in STARTERS:
            return False
        # Some lex as names (DENY, KILL, ...): only at the start of a line.
        return ttype in T.Keyword or (ttype in T.Name and self._line_blank)

    def _continues(self, ttype, word, nxt):
        """How a starter continues the statement: 'body' if it begins a
        nested statement, 'source' for an INSERT's query, 'part' otherwise;
        None if it starts the next statement."""
        ptype, prev = self._prev
        if ptype in T.Punctuation and prev not in (')', ';'):
            return 'part'
        if ptype in T.Operator:
            return 'part'
        last = prev.rsplit(' ', 1)[-1]  # UNION ALL, GROUP BY, LEFT JOIN
        if last in BODY_AFTER:
            return 'body'
        if last in CONTINUE_AFTER:
            return 'part'
        if self._from_first and word == 'SELECT':
            return 'part'
        verb, seen = self._verb, self._seen
        after = _first_word(nxt[1]) if nxt else ''
        if self._body:
            return 'body'
        if self._cte and word in CTE_MAIN:
            return 'body'
        if (verb == 'INSERT' and 'SOURCE' not in seen
                and word in ('SELECT', 'EXEC', 'EXECUTE')):
            return 'source'
        if word == 'SET' and (
                (verb in ('UPDATE', 'ALTER') and 'SET' not in seen)
                or prev in ('DELETE', 'UPDATE')):  # ON DELETE SET NULL
            return 'part'
        if verb in ('GRANT', 'REVOKE', 'DENY') and 'TO' not in seen:
            return 'part'
        if (word in ('DELETE', 'UPDATE') and prev == 'ON'
                and 'REFERENCES' in seen):
            return 'part'
        if (verb == 'ALTER' and word in ('ALTER', 'DROP')
                and after in ('COLUMN', 'CONSTRAINT', 'PERIOD')):
            return 'part'
        if (word == 'IF' and verb in ('CREATE', 'ALTER', 'DROP')
                and ptype in T.Keyword and after in ('EXISTS', 'NOT')):
            return 'part'
        if word == 'BEGIN' and prev == 'TRY' and self._prev2[1] == 'END':
            return 'part'  # BEGIN CATCH
        if word == 'FETCH' and prev in ('ROW', 'ROWS'):
            return 'part'  # OFFSET ... ROWS FETCH NEXT
        if word == 'MERGE' and after == 'JOIN':
            return 'part'  # a join hint
        return None

    def _track(self, ttype, value, word, kind):
        """Note what a significant token tells about the statement."""
        if not self._content or kind == 'body':
            self._verb = word
            self._body = word in ('IF', 'WHILE')
            self._cte = word == 'WITH'
            self._seen = set()
        elif kind == 'source':
            self._seen.add('SOURCE')
        top = self._parenthesis_level == 0 and not self._block_stack
        if top:
            if word == 'SELECT':
                self._from_first = False
            elif word == 'FROM' and (not self._content
                                     or self._prev[1] in FROM_FIRST_AFTER):
                self._from_first = True
            if word == 'VALUES':
                self._seen.add('SOURCE')
            elif word == 'SET':
                self._seen.add('SET')
            elif word in ('TO', 'FROM'):
                self._seen.add('TO')
            elif word == 'REFERENCES':
                self._seen.add('REFERENCES')
            elif word == 'WITH' and self._prev[1] == 'AS':
                self._cte = True
        self._prev2 = self._prev
        self._prev = (ttype, ' '.join(value.upper().split()))
