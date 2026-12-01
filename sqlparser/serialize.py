#
# Copyright (C) 2026 the sqlparser (clouddwau) contributors
#
# This module is part of sqlparser, a fork of python-sqlparse, and is
# released under the BSD License: https://opensource.org/licenses/BSD-3-Clause

"""Parse trees as plain dicts and JSON, for other languages and tools.

A leaf token becomes ``{"ttype": "Keyword.DML", "value": "SELECT",
"start": 0, "end": 6}``. A group becomes ``{"class": "Identifier",
"start": ..., "end": ..., "tokens": [...]}``, without a ``value``: its text
is the input from ``start`` to ``end``. A statement also has ``"type"``,
the result of :meth:`sqlparser.sql.Statement.get_type`.

Offsets count code points by default, as Python string indexes do. With
``unit='utf16'`` they count UTF-16 code units, as JavaScript string indexes
do.

:func:`call` is the entry point of the JavaScript package: one JSON string
in, one out.
"""

import json

import sqlparser
from sqlparser import dialects, sql
from sqlparser.exceptions import SQLParseError

__all__ = ['call', 'statements_to_dicts', 'to_dict']


def _length(value, unit):
    if unit == 'utf16':
        return len(value) + sum(1 for c in value if ord(c) > 0xFFFF)
    return len(value)


def to_dict(token, start=0, unit='codepoint'):
    """Return `token` and everything under it as a dict.

    `start` is the offset of the token in the input. Deep trees are
    walked without recursion.
    """
    if unit not in ('codepoint', 'utf16'):
        raise ValueError(f"unit must be 'codepoint' or 'utf16', got {unit!r}")
    pos = start

    def node(tok):
        nonlocal pos
        if tok.is_group:
            d = {'class': type(tok).__name__}
            if isinstance(tok, sql.Statement):
                d['type'] = tok.get_type()
            d.update(start=pos, end=None, tokens=[])  # end: set when left
            return d
        end = pos + _length(tok.value, unit)
        d = {'ttype': str(tok.ttype)[len('Token.'):], 'value': tok.value,
             'start': pos, 'end': end}
        pos = end
        return d

    root = node(token)
    if not token.is_group:
        return root
    # (group, its dict, index of the next child)
    stack = [(token, root, 0)]
    while stack:
        group, d, i = stack.pop()
        if i == len(group.tokens):
            d['end'] = pos
            continue
        stack.append((group, d, i + 1))
        child = group.tokens[i]
        cd = node(child)
        d['tokens'].append(cd)
        if child.is_group:
            stack.append((child, cd, 0))
    return root


def statements_to_dicts(statements, unit='codepoint'):
    """Dicts for consecutive statements, with offsets into their input."""
    out = []
    pos = 0
    for stmt in statements:
        d = to_dict(stmt, pos, unit)
        pos = d['end']
        out.append(d)
    return out


def _kwargs(options, allowed):
    unknown = set(options) - set(allowed)
    if unknown:
        raise ValueError(f'unknown option(s): {", ".join(sorted(unknown))}')
    return {allowed[k]: v for k, v in options.items()}


# JavaScript option names -> Python keyword arguments.
_COMMON = {'dialect': 'dialect', 'maxGroupingDepth': 'max_grouping_depth',
           'maxGroupingTokens': 'max_grouping_tokens'}
_SPLIT = {'dialect': 'dialect', 'stripSemicolon': 'strip_semicolon'}
_FORMAT = dict(_COMMON, **{
    'keywordCase': 'keyword_case', 'identifierCase': 'identifier_case',
    'stripComments': 'strip_comments', 'stripWhitespace': 'strip_whitespace',
    'useSpaceAroundOperators': 'use_space_around_operators',
    'reindent': 'reindent', 'reindentAligned': 'reindent_aligned',
    'indentAfterFirst': 'indent_after_first', 'indentTabs': 'indent_tabs',
    'indentWidth': 'indent_width', 'indentColumns': 'indent_columns',
    'wrapAfter': 'wrap_after', 'commaFirst': 'comma_first',
    'compact': 'compact', 'truncateStrings': 'truncate_strings',
    'truncateChar': 'truncate_char', 'outputFormat': 'output_format',
})


def _run(op, text, options):
    if op == 'split':
        return sqlparser.split(text, **_kwargs(options, _SPLIT))
    if op == 'parse':
        unit = options.pop('offsets', 'utf16')
        stmts = sqlparser.parse(text, **_kwargs(options, _COMMON))
        return statements_to_dicts(stmts, unit)
    if op == 'format':
        return sqlparser.format(text, **_kwargs(options, _FORMAT))
    if op == 'info':
        return {'version': sqlparser.__version__,
                'profilesVersion': dialects.profiles_version(),
                'dialects': dialects.available()}
    raise ValueError(f'unknown operation {op!r}')


def call(request):
    """Run one JSON request and return a JSON response.

    The request is ``{"op": "split" | "parse" | "format" | "info", "sql":
    "...", "options": {...}}``, with JavaScript-style option names. The
    response is ``{"ok": true, "result": ...}``, or ``{"ok": false,
    "error": "SQLParseError" | "ValueError" | ..., "message": "..."}``.
    """
    try:
        req = json.loads(request)
        result = _run(req['op'], req.get('sql', ''),
                      dict(req.get('options') or {}))
    except (SQLParseError, ValueError, TypeError, KeyError) as err:
        return json.dumps({'ok': False, 'error': type(err).__name__,
                           'message': str(err)})
    return json.dumps({'ok': True, 'result': result}, ensure_ascii=False)
