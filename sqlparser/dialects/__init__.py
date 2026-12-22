#
# Copyright (C) 2026 the sqlparser (clouddwau) contributors
#
# This module is part of sqlparser, a fork of python-sqlparse, and is
# released under the BSD License: https://opensource.org/licenses/BSD-3-Clause

"""Per-dialect lexer settings.

The settings come from ETLAtlas dialect profiles
(https://github.com/clouddwau/ETLAtlas), exported with
``etlatlas export --target profiles`` and copied to ``etlatlas-profiles.json``
in this package. Do not edit that file by hand.

A dialect is named by its ETLAtlas id (``tsql``, ``bigquery``, ...), or given
as a profile dict with a ``lexical`` key, in the same shape as an entry of the
profiles file.
"""

import json
import re
from functools import lru_cache
from importlib import resources
from typing import NamedTuple

from sqlparser import keywords, tokens

PROFILES_FILE = 'etlatlas-profiles.json'

#: Other common names for the ETLAtlas dialect ids.
ALIASES = {
    'mssql': 'tsql',
    'sqlserver': 'tsql',
    'azuresql': 'azure-sql',
    'fabric': 'fabric-warehouse',
    'synapse': 'synapse-dedicated',
    'postgresql': 'postgres',
    'sparksql': 'spark',
    'bteq': 'teradata-bteq',
}


@lru_cache(maxsize=1)
def _profiles():
    path = resources.files(__name__).joinpath(PROFILES_FILE)
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def profiles_version():
    """Version of the ETLAtlas profiles bundled with this package."""
    return _profiles()['version']


def available():
    """Sorted list of the dialect ids this package knows."""
    return sorted(_profiles()['dialects'])


def get(dialect):
    """Return the profile dict for `dialect`, an id, an alias or a dict.

    Raises ValueError for an unknown name.
    """
    if isinstance(dialect, dict):
        if not isinstance(dialect.get('lexical'), dict):
            raise ValueError("a dialect dict needs a 'lexical' dict")
        return dialect
    if not isinstance(dialect, str):
        raise TypeError(
            f'dialect must be a str or dict, got {type(dialect).__name__}')
    name = dialect.strip().lower()
    name = ALIASES.get(name, name)
    try:
        return _profiles()['dialects'][name]
    except KeyError:
        raise ValueError(
            f'unknown dialect {dialect!r}; known: {", ".join(available())}')


def cache_key(dialect):
    """A hashable key that identifies the lexer settings of `dialect`."""
    prof = get(dialect)
    return json.dumps(prof['lexical'], sort_keys=True)


# --- lexer rules -------------------------------------------------------------

class StatefulRule:
    """A lexer rule that keeps state for the length of one ``get_tokens``
    call. ``fresh()`` returns a ``match(text, pos)`` callable that behaves
    like a compiled regex's ``match`` method.
    """

    def fresh(self):
        raise NotImplementedError


class QuotedString(StatefulRule):
    """A quoted literal with a dialect's escape rules.

    `doubled` allows a doubled quote inside (``'it''s'``), `backslash` allows a
    backslash to escape the next character (``'it\\'s'``). The pattern is
    unambiguous, so a match never backtracks more than linearly.

    Once a literal fails to close, no later literal in the same text can close
    either: every later quote is escaped in the failed scan, and a scan
    starting there lines up with it again one character later. So after the
    first failure the rule stops scanning, which keeps input with thousands of
    unclosed quotes linear instead of quadratic.

    With `need_prefix` the literal only matches with one of its `prefixes`
    (PostgreSQL's ``E'...'``, whose escapes differ from a plain ``'...'``).
    """

    def __init__(self, quote, ttype, doubled=False, backslash=False,
                 prefixes=(), triple=False, need_prefix=False):
        self.quote = quote * 3 if triple else quote
        self.ttype = ttype
        q = re.escape(quote)
        if triple:
            # '''...''' ends at the first unescaped triple quote.
            body = ('(?:[^\\\\]|\\\\[\\s\\S])*?' if backslash
                    else '[\\s\\S]*?')
            core = f'{q}{{3}}{body}{q}{{3}}'
        else:
            alts = []
            if doubled:
                alts.append(q + q)
            if backslash:
                alts.append('\\\\[\\s\\S]')
            alts.append('[^' + q + ('\\\\' if backslash else '') + ']')
            core = f'{q}(?:{"|".join(alts)})*{q}'
        prefix = ''
        if prefixes:
            choice = '|'.join(re.escape(p) for p in
                              sorted(prefixes, key=len, reverse=True))
            prefix = f'(?:(?<![\\w$])(?i:{choice}))'
            if not need_prefix:
                prefix += '?'
        self.pattern = prefix + core
        self._rx = re.compile(self.pattern)
        # Where a failed match means an unclosed literal. A plain quote is
        # not one for a rule that needs its prefix.
        self._opener = re.compile(
            (prefix if need_prefix else '') + re.escape(self.quote))

    def fresh(self):
        rx_match = self._rx.match
        opener_match = self._opener.match
        dead = False

        def match(text, pos):
            nonlocal dead
            if dead:
                return None
            m = rx_match(text, pos)
            if m is None and opener_match(text, pos):
                dead = True
            return m
        return match


# Oracle alternative quoting: q'[...]', q'{...}', q'(...)', q'<...>' or q'!...!'
_QQUOTE_START = re.compile(r"(?<![\w$])[Nn]?[Qq]'(.)", re.DOTALL)
_QQUOTE_CLOSE = {'[': ']', '{': '}', '(': ')', '<': '>'}


class QQuote(StatefulRule):
    """Oracle ``q'<delim>...<delim>'`` literals.

    A failed scan for one delimiter means no later literal with that
    delimiter can close either, so it is remembered per delimiter.
    """

    ttype = tokens.String.Single

    def __init__(self):
        self._rx = {}

    def _close_rx(self, delim):
        rx = self._rx.get(delim)
        if rx is None:
            close = re.escape(_QQUOTE_CLOSE.get(delim, delim))
            rx = self._rx[delim] = re.compile(
                r"(?<![\w$])[Nn]?[Qq]'" + re.escape(delim)
                + r'[\s\S]*?' + close + "'")
        return rx

    def fresh(self):
        dead = set()

        def match(text, pos):
            start = _QQUOTE_START.match(text, pos)
            if start is None:
                return None
            delim = start.group(1)
            if delim in dead or delim.isspace():
                return None
            m = self._close_rx(delim).match(text, pos)
            if m is None:
                dead.add(delim)
            return m
        return match


class DelimiterCommand:
    """A client command that sets the statement terminator (``DELIMITER //``
    in the mysql client).

    It follows add_line() and com_delimiter() in MySQL's client/mysql.cc: the
    argument is one word, which may be quoted and has no backslash, and the
    delimiter ends a statement wherever its characters are found outside
    quotes and comments, also in the middle of a word (``END$$``).
    """

    #: The client keeps this many characters of a longer delimiter.
    MAX_LENGTH = 15

    def __init__(self, word):
        self._word = re.compile(re.escape(word), re.IGNORECASE)
        self._command = re.compile(
            rf"({re.escape(word)})([ \t]+)"
            r"""('[^'\\\s]+'|"[^"\\\s]+"|`[^`\\\s]+`|[^\s\\'"`][^\s\\]*)"""
            r'(?=\s|$)', re.IGNORECASE)

    def fresh(self, text):
        """The state of one ``get_tokens`` call, or None if `text` does not
        contain the word."""
        if self._word.search(text) is None:
            return None
        return _DelimiterState(self._command, text)

    @classmethod
    def delimiter(cls, argument):
        """The delimiter that `argument` sets, or None for ``;``."""
        if argument[0] in '\'"`':
            argument = argument[1:-1]
        argument = argument[:cls.MAX_LENGTH]
        return None if argument == ';' else argument


# Arguments no SQL statement can continue with after a name: a command that
# follows a statement without its ";" (USE db) is told from SQL by them.
_NOT_SQL = re.compile(r'([/$;@%!~^])\1+[ \t]*(?=[\r\n]|\Z)')


class _DelimiterState:
    """Finds the delimiter commands of one text, and the delimiters they set.

    Where a token starts, the lexer calls :meth:`match`, then tries
    :meth:`rules`, and asks :meth:`cuts` about each token that a rule finds.
    """

    def __init__(self, command, text):
        self._command = command
        self._text = text
        self._delimiter = None  # None: ";"
        self._blank = True  # only space and comments since the last terminator
        self._line_start = True
        self._in_command = False  # in the rest of the command's line
        # The next delimiter, known in a token that has one: up to _cut_end
        # the text is not searched or matched beyond it again, so that a word
        # with thousands of delimiters takes linear time.
        self._cut = -1
        self._cut_end = 0
        self._limited = None

    def match(self, pos):
        """The (ttype, value) pairs of the delimiter or the command at `pos`,
        or None if there is neither."""
        if self._in_command:
            return None
        text, delimiter = self._text, self._delimiter
        if delimiter is not None and text.startswith(delimiter, pos):
            self._blank = True
            self._line_start = False
            return [(tokens.Punctuation, delimiter)]
        if not (self._blank or self._line_start):
            return None
        m = self._command.match(text, pos)
        if m is None or not (self._blank or delimiter is not None
                             or _NOT_SQL.match(text, m.start(3))):
            return None
        word, space, argument = m.groups()
        self._delimiter = DelimiterCommand.delimiter(argument)
        self._blank = self._in_command = True
        self._cut, self._cut_end = -1, 0
        return [(tokens.Command, word),
                *((tokens.Whitespace, c) for c in space),
                (tokens.Command, argument)]

    def rules(self, pos, rules):
        """The lexer's `rules` for the token at `pos`. If :meth:`cuts` is true
        of the token that one finds, all rules follow again, now matching
        only the text before the delimiter."""
        if not self._delimiter_ahead(pos):
            for rule in rules:
                yield rule
                if self._cut > pos:
                    break
            else:
                return
        if self._limited is None:
            self._limited = [(rx if _may_contain_delimiter(rx, action)
                              else self._up_to_cut(rx), action)
                             for rx, action in rules]
        yield from self._limited

    def _delimiter_ahead(self, pos):
        """Whether the token that was cut last goes on at `pos` and has
        another delimiter."""
        if pos >= self._cut_end:
            return False
        if pos > self._cut:
            self._cut = self._find(pos, self._cut_end)
            if self._cut == -1:
                self._cut_end = 0
        return self._cut != -1

    def _find(self, start, end):
        """The first delimiter that starts in ``text[start:end]``, or -1."""
        delimiter = self._delimiter
        return self._text.find(delimiter, start, end + len(delimiter) - 1)

    def _up_to_cut(self, match):
        return lambda text, pos: match(text, pos, self._cut)

    def cuts(self, ttype, pos, end):
        """Whether a delimiter cuts the token ``text[pos:end]``."""
        text, delimiter = self._text, self._delimiter
        if ttype in tokens.Whitespace or ttype in tokens.Comment:
            if ttype in tokens.Newline or ttype in tokens.Comment.Single:
                self._line_start = True
                self._in_command = False
            elif text.startswith('/*!', pos):  # the server runs its content
                self._blank = False
            return False
        if self._in_command:
            return False
        if (delimiter is not None and not _is_quoted(ttype)
                and text[pos] != '`'):
            cut = self._find(pos + 1, end)
            if cut != -1:
                self._cut, self._cut_end = cut, end
                return True
        self._line_start = False
        self._blank = (delimiter is None and end - pos == 1
                       and text[pos] == ';')
        return False


def _is_quoted(ttype):
    # tokens.Literal itself is a dollar-quoted string.
    return ttype in tokens.String or ttype is tokens.Literal


def _may_contain_delimiter(match, action):
    """Whether the tokens of a lexer rule go on past a delimiter: quoted text
    and comments. `match` is a compiled regex's method or, for rules with
    state (quoted strings) a function."""
    pattern = getattr(getattr(match, '__self__', None), 'pattern', None)
    if pattern is None or pattern.startswith('`'):
        return True
    if not isinstance(action, tokens._TokenType):
        return action is keywords.PROCESS_AS_DELIMITED
    return (_is_quoted(action) or action in tokens.Comment
            or action in tokens.Whitespace)


# MySQL reads "--" as a comment only before whitespace, a control character or
# the end of the text; "a--1" is a minus minus 1. ETLAtlas records it as "-- ".
_DASHES_THEN_SPACE = r'--(?=[\s\x00-\x1f]|$)'
_LINE_END = r'.*?(\r\n|\r|\n|$)'
_DEFAULT_SINGLE = r"'(''|\\'|[^'])*'"
_DEFAULT_DOUBLE = (r'"(""|\\"|[^"])*"', r'(""|".*?[^\\]")')
_DEFAULT_HINT = r'(--|# )\+' + _LINE_END
_DEFAULT_COMMENT = r'(--|# )' + _LINE_END
_DEFAULT_BRACKETS = r'(?<![\w\])])(\[[^\]\[]+\])'
_DEFAULT_TSQL_VARS = r'(@|##|#)[A-ZÀ-Ü]\w+'


def sql_regex(dialect):
    """Return the lexer rules for `dialect`: the default ``SQL_REGEX`` with
    the quoting, escape and comment rules the profile records.

    Anything the profile leaves out keeps the default rule.
    """
    lex = get(dialect)['lexical']
    string_quotes = lex.get('string_quotes')
    escapes = lex.get('string_escapes')
    ident_quotes = lex.get('identifier_quotes')
    comments = lex.get('comments')
    variables = lex.get('variables') or []
    prefixes = tuple(p for p in lex.get('string_prefixes') or ()
                     if re.fullmatch(r'[A-Za-z&]+', p))

    def esc(quote_escapes):
        return {'doubled': "''" in quote_escapes,
                'backslash': '\\' in quote_escapes}

    string_rules = []
    if string_quotes is not None:
        quotes = set(string_quotes)
        e = esc(escapes or [])
        if "'''" in quotes:
            string_rules.append(QuotedString(
                "'", tokens.String.Single, prefixes=prefixes, triple=True,
                backslash=e['backslash']))
        if '"""' in quotes:
            string_rules.append(QuotedString(
                '"', tokens.String.Single, prefixes=prefixes, triple=True,
                backslash=e['backslash']))
        if any(q.lower().startswith("q'") for q in quotes):
            string_rules.append(QQuote())
        if (escapes is not None and '\\' not in escapes
                and 'E' in (p.upper() for p in prefixes)):
            # E'...' takes backslash escapes where '...' does not.
            string_rules.append(QuotedString(
                "'", tokens.String.Single, doubled=True, backslash=True,
                prefixes=('E',), need_prefix=True))
        if escapes is not None:
            # Without recorded escapes the default single-quote rule stays.
            string_rules.append(QuotedString(
                "'", tokens.String.Single, prefixes=prefixes, **e))
        if '""' in quotes and escapes is not None:
            # Double quotes delimit strings (BigQuery, Databricks).
            string_rules.append(QuotedString(
                '"', tokens.String.Single, prefixes=prefixes, **e))
        elif ident_quotes is not None and '""' in ident_quotes:
            # Double quotes delimit identifiers, escaped by doubling.
            string_rules.append(QuotedString(
                '"', tokens.String.Symbol, doubled=True))

    def comment_rules():
        markers = [c for c in comments if c in ('--', '-- ', '#', '//')]
        if not markers:
            return []
        rules = []
        if '--' in markers:
            rules.append((r'--\+' + _LINE_END, tokens.Comment.Single.Hint))
        alts = '|'.join(_DASHES_THEN_SPACE if m == '-- ' else re.escape(m)
                        for m in markers)
        rules.append((f'(?:{alts})' + _LINE_END, tokens.Comment.Single))
        return rules

    out = []
    for rx, tt in keywords.SQL_REGEX:
        if rx == _DEFAULT_HINT and comments is not None:
            out.extend(comment_rules())
            continue
        if rx == _DEFAULT_COMMENT and comments is not None:
            continue
        if rx == _DEFAULT_SINGLE and string_rules:
            out.extend((r, r.ttype) for r in string_rules)
            if escapes is None:
                out.append((rx, tt))
            continue
        if rx in _DEFAULT_DOUBLE and string_rules and (
                ('""' in string_quotes and escapes is not None)
                or (ident_quotes is not None and '""' in ident_quotes)):
            continue
        if rx == _DEFAULT_BRACKETS and ident_quotes is not None \
                and '[]' not in ident_quotes:
            continue
        if rx == _DEFAULT_TSQL_VARS:
            # The default rule needs two characters after the sigil, so
            # @v and #t lexed as an operator and a name.
            if '@@' in variables:
                out.append((r'@@[A-ZÀ-Ü_]\w*', tokens.Name))
            if '@' in variables:
                out.append((r'@[A-ZÀ-Ü_]\w*', tokens.Name))
            if '#' in (lex.get('temp_table_prefixes') or []):
                out.append((r'##?[A-ZÀ-Ü_]\w*', tokens.Name))
            if '&' in variables or '&&' in variables:
                out.append((r'(?<![\w)\]])&&?[A-ZÀ-Ü_]\w*',
                            tokens.Name.Placeholder))
        out.append((rx, tt))
    return out


def nested_comments(dialect):
    """True if the profile says that ``/* */`` comments nest."""
    return bool(get(dialect)['lexical'].get('nested_comments'))


def extra_keywords(dialect):
    """The profile's extra keywords as a keyword dict (single words only)."""
    words = get(dialect)['lexical'].get('extra_keywords') or []
    return {w.upper(): tokens.Keyword for w in words if ' ' not in w}


# --- statement splitting -----------------------------------------------------

class SplitRules(NamedTuple):
    """How a dialect's statements end (see :func:`split_rules`)."""

    #: The batch separator in upper case (``'GO'``, ``'/'``), or None.
    separator: str | None
    #: True if statements may be separated by whitespace alone.
    no_terminator: bool
    #: Statements that run to the separator: for each, every sequence of
    #: leading words it can start with, a word given as its alternatives.
    batch_statements: tuple
    #: Prefixes of one-line client commands, such as ``'.'`` in BTEQ.
    line_commands: tuple
    #: Words X whose blocks close with END X (IF, LOOP, ...), or None if the
    #: profile doesn't record its blocks.
    nested_blocks: frozenset | None
    #: The client command that sets the terminator (``'DELIMITER'``), or None.
    delimiter_command: str | None = None
    #: Pairs of leading words whose BEGIN opens no block (``'BEGIN LOADING'``).
    non_block_begins: frozenset = frozenset()


def _word_sequences(pattern):
    """'CREATE [OR REPLACE] PROC|PROCEDURE' -> each sequence of word sets it
    allows: with and without each part in brackets."""
    seqs = [()]
    for part in re.findall(r'\[[^\]]*\]|[^\s\[\]]+', pattern.upper()):
        if part.startswith('['):
            words = tuple(frozenset(w.split('|')) for w in part[1:-1].split())
            seqs = [s + extra for s in seqs for extra in ((), words)]
        else:
            seqs = [s + (frozenset(part.split('|')),) for s in seqs]
    return seqs


@lru_cache(maxsize=64)
def _split_rules(key):
    lex = json.loads(key)
    terminator = lex.get('terminator') or {}
    separator = lex.get('batch_separator')
    blocks = lex.get('block_delimiters')
    nested = None
    if blocks is not None:
        nested = set()
        for block in blocks:
            parts = [p.strip().upper() for p in block.split('/')]
            if len(parts) == 2 and parts[1] == f'END {parts[0]}':
                nested.add(parts[0])
        nested = frozenset(nested)
    return SplitRules(
        separator=separator.upper() if separator else None,
        no_terminator=terminator.get('required') is False,
        batch_statements=tuple(
            seq for p in lex.get('batch_statements') or ()
            for seq in _word_sequences(p)),
        line_commands=tuple(lex.get('line_commands') or ()),
        nested_blocks=nested,
        delimiter_command=(lex.get('delimiter_command') or '').upper() or None,
        non_block_begins=frozenset(
            ' '.join(p.upper().split())
            for p in lex.get('non_block_begins') or ()),
    )


def split_rules(dialect):
    """Return the :class:`SplitRules` of `dialect`, from its profile's
    ``terminator``, ``batch_separator``, ``batch_statements``,
    ``line_commands``, ``block_delimiters``, ``delimiter_command`` and
    ``non_block_begins``.
    """
    return _split_rules(cache_key(dialect))
