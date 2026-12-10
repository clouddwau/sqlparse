"""Writes the dialect table of dialects.rst from the bundled profiles.

The table is generated at build time from ``sqlparser.dialects`` so it
can't go stale when the profiles are re-exported from ETLAtlas.
"""
from pathlib import Path

from sqlparser import dialects


def _cell(values):
    return ', '.join(f'``{v}``' for v in values) if values else '--'


def _quotes(pairs):
    # '[]' -> [ ], "''" -> ' '
    return [f'{p[0]} {p[1:]}' if len(p) > 1 else p for p in pairs]


def table():
    aliases = {}
    for alias, target in dialects.ALIASES.items():
        aliases.setdefault(target, []).append(alias)
    rows = []
    for name in dialects.available():
        profile = dialects.get(name)
        lex = profile['lexical']
        rules = dialects.split_rules(name)
        sep = lex.get('batch_separator')
        term = lex.get('terminator') or {}
        rows.append([
            f'``{name}``',
            profile['name'],
            _cell(sorted(aliases.get(name, []))),
            _cell(_quotes(lex.get('string_quotes', []))),
            _cell(_quotes(lex.get('identifier_quotes', []))),
            _cell(lex.get('string_escapes', [])),
            _cell([sep] if sep else []),
            'yes' if term.get('required') else 'no',
            'yes' if rules.batch_statements else 'no',
        ])
    head = ['Id', 'Name', 'Aliases', 'Strings', 'Identifiers',
            'String escapes', 'Batch separator', '``;`` required',
            'Batch statements']
    out = ['.. list-table::', '   :header-rows: 1', '']
    for row in [head, *rows]:
        out.append('   * - ' + row[0])
        out.extend('     - ' + cell for cell in row[1:])
    return '\n'.join(out) + '\n'


def write(app):
    target = Path(app.srcdir) / '_generated' / 'dialect_table.rst'
    target.parent.mkdir(exist_ok=True)
    text = (f'Profiles: ETLAtlas export {dialects.profiles_version()}.\n\n'
            + table())
    if not target.exists() or target.read_text(encoding='utf-8') != text:
        target.write_text(text, encoding='utf-8')


def setup(app):
    app.connect('builder-inited', write)
    return {'parallel_read_safe': True}
