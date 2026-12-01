# @clouddwau/sqlparser

sqlparser for JavaScript and TypeScript. sqlparser is the clouddwau fork of
[python-sqlparse](https://github.com/andialbrecht/sqlparse): a
non-validating SQL parser that splits, parses and formats SQL, with
dialect-aware statement splitting for T-SQL, Oracle, Teradata BTEQ and other
dialects profiled by [ETLAtlas](https://github.com/clouddwau/ETLAtlas).

This package runs the Python package itself in [Pyodide](https://pyodide.org),
so it gives the same results as the Python package. The wheel ships inside
the package and is unpacked into Pyodide's file system: nothing is fetched
from PyPI. Pyodide loads its runtime from the `pyodide` package in Node, and
from `indexURL` (or the CDN) in a browser.

Not yet published to npm.

## Use

```js
import { loadSqlparser } from '@clouddwau/sqlparser';

const sp = await loadSqlparser(); // a few seconds: load once and reuse

sp.split('TRUNCATE TABLE stg\nINSERT INTO stg SELECT * FROM src\nGO', { dialect: 'tsql' });
// ['TRUNCATE TABLE stg', 'INSERT INTO stg SELECT * FROM src', 'GO']

sp.format('select a from t', { keywordCase: 'upper', reindent: true });
// 'SELECT a\nFROM t'

const [stmt] = sp.parse('SELECT a AS b FROM t');
stmt.type;      // 'SELECT'
stmt.tokens[0]; // { ttype: 'Keyword.DML', value: 'SELECT', start: 0, end: 6 }
```

`parse` returns plain objects. A leaf token has `ttype`, `value`, `start` and
`end`; a group (`Identifier`, `Where`, `Parenthesis`, ...) has `class`,
`start`, `end` and `tokens`, and its text is `sql.slice(start, end)`. A
statement also has `type`. Offsets are UTF-16 code units, as JavaScript
string indexes are; pass `offsets: 'codepoint'` for Python string indexes.

Options use camelCase names for the Python keyword arguments
(`keywordCase` for `keyword_case`). `dialect` takes an ETLAtlas dialect id
from `sp.dialects()`. Input too deeply nested or too long to group throws
`SqlParseError`; set `maxGroupingDepth` and `maxGroupingTokens` to change the
limits. A bad option throws `SqlparserOptionError`.

`loadSqlparser` options:

- `pyodide`: an existing Pyodide instance to install into.
- `indexURL`: where Pyodide's files are, when not next to the `pyodide` package.
- `wheel`: the sqlparser wheel as bytes, a URL or (in Node) a file path, to
  use instead of the bundled `@clouddwau/sqlparser/wheels/sqlparser.whl`.
  In a browser, serve that file and pass its URL if your bundler does not.

## Develop

Needs Node 20 or later and [uv](https://docs.astral.sh/uv/).

```
npm install
npm run build:wheel   # builds the Python wheel into wheels/sqlparser.whl
npm run build         # compiles src/ into dist/
npm test
```

Rebuild the wheel after changing the Python package.
