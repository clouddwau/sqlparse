# sqlparser

A maintained fork of [sqlparse](https://github.com/andialbrecht/sqlparse) 0.6.1,
published as `clouddw-sqlparser` and imported as `sqlparser`, so it installs
next to upstream sqlparse without clashing.

> [!NOTE]
> Upstream sqlparse ended maintenance at 0.6.1
> ([discussion](https://github.com/andialbrecht/sqlparse/discussions/945)).
> This fork fixes known security and robustness bugs, adds per-dialect lexing
> driven by [ETLAtlas](https://github.com/clouddwau/ETLAtlas) profiles, and is
> tested against the ETLAtlas corpus. It is not affiliated with the upstream
> author. See [Changes from sqlparse 0.6.1](#changes-from-sqlparse-061).

A non-validating SQL parser for Python. Split scripts into statements, format
them, and walk their token tree.

sqlparser tokenizes SQL text and groups the parts it recognizes into a tree of
statements, clauses, identifiers and expressions. It accepts any input without
validating it, and makes no assumptions about a particular SQL dialect unless
you name one, so vendor extensions and templated SQL parse too. It is a building block for
formatters, linters, editors and query analysis tools.

Licensed under the
[New BSD license](https://opensource.org/licenses/BSD-3-Clause).

## Install

```bash
pip install clouddw-sqlparser
```

To switch existing sqlparse code, change only the import:

```python
import sqlparser as sqlparse
from sqlparser import sql, tokens  # was: from sqlparse import sql, tokens
```

Because the import names differ, sqlparser installs next to sqlparse, so
packages that depend on sqlparse, such as Django, keep working.

## Usage

Three module-level functions cover most needs: `split()`, `format()` and
`parse()`.

### Split a script into statements

```python
import sqlparser

sqlparser.split("select * from foo; select * from bar;")
# ['select * from foo;', 'select * from bar;']
```

Name a dialect to split scripts the way its tools do, for example T-SQL
statements without semicolons and `GO` batches, or Oracle PL/SQL blocks
ended by `/`:

```python
sqlparser.split("TRUNCATE TABLE stg\nINSERT INTO stg SELECT * FROM src\nGO\n",
                dialect="tsql")
# ['TRUNCATE TABLE stg', 'INSERT INTO stg SELECT * FROM src', 'GO']
```

`sqlparser.dialects.available()` lists the dialect ids. A dialect also sets
how quotes, escapes, comments and variables are read. See
[Dialects](docs/source/api.rst) in the API docs.

### Format a statement

```python
print(sqlparser.format("select id,name from users where active=1",
                      reindent=True, keyword_case="upper"))
```

```sql
SELECT id,
       name
FROM users
WHERE active=1
```

`format()` accepts the same options as the command line, among them
`reindent`, `keyword_case`, `strip_comments` and `indent_width`.

### Parse and inspect a statement

```python
statement = sqlparser.parse("select id, name from users where active = 1")[0]

print(statement.get_type())
for token in statement.tokens:
    if not token.is_whitespace:
        print(f"{token.ttype or type(token).__name__!s:20} {token!s}")
```

```
SELECT
Token.Keyword.DML    select
IdentifierList       id, name
Token.Keyword        from
Identifier           users
Where                where active = 1
```

Tokens with a `ttype` are leaves. The others are groups you can descend into,
which is how nested constructs like subqueries and `CASE` expressions are
represented. See
[Analyzing SQL statements](https://clouddwau.github.io/sqlparse/analyzing.html)
for the traversal API.

## Command line

Installing the package also provides the `sqlparser-format` command. It reads from stdin
when the filename is `-`, writes to stdout by default, and rewrites files in
place with `--in-place`:

```bash
sqlparser-format --reindent --keywords upper query.sql
```

Run `sqlparser-format --help` for all formatting options.

## Pre-commit hook

Format SQL files on commit with [pre-commit](https://pre-commit.com/):

```yaml
repos:
  - repo: https://github.com/clouddwau/sqlparse
    rev: v0.7.0  # use the latest release
    hooks:
      - id: sqlparser-format
        args: [--in-place, --reindent, --keywords, upper]
```

The hook defaults to `--in-place --reindent`. When overriding `args`, keep
`--in-place`, or the hook writes to stdout and leaves your files unchanged.

## JavaScript and TypeScript

[`js/`](js/README.md) holds `@clouddwau/sqlparser`, an npm package that runs
this package in [Pyodide](https://pyodide.org) with typed `split`, `parse`
and `format`, in Node and browsers. It is not published to npm yet.

## Changes from sqlparse 0.6.1

Without a `dialect`, sqlparser behaves like sqlparse 0.6.1 except for the
fixes below. The [CHANGELOG](CHANGELOG) has the details.

- **Name.** Import `sqlparser`, install `clouddw-sqlparser`, run
  `sqlparser-format`. Code written for sqlparse needs only the import
  changed.
- **Security.** Bytes that are not valid UTF-8 are decoded as latin-1, as
  documented: the old fallback decoded escape sequences, so `\x27` inside a
  string could end it early and smuggle in a second statement. Every lexer
  rule is checked for super-linear time on adversarial input, and the parser
  is fuzzed for every dialect.
- **Limits.** `parse()` allows nesting depth 250 and 500,000 tokens in a
  group (was 100 and 10,000), so large generated statements parse; `format()`
  keeps the old limits. `max_grouping_depth` and `max_grouping_tokens` set
  them for one call. Code that changed `grouping.MAX_GROUPING_*` to limit
  `parse()` must now change `PARSE_MAX_GROUPING_*` or pass the arguments.
- **Dialects.** A new `dialect` argument for `split`, `parse`, `format` and
  the command line reads quotes, escapes, comments and variables, and ends
  statements, the way a dialect does, from
  [ETLAtlas](https://github.com/clouddwau/ETLAtlas) profiles. With a dialect,
  `split()` returns `GO`, `/` and BTEQ dot-commands as statements of their
  own, and can return more or fewer statements than sqlparse did. Without
  one, `split()` behaves as before. See
  [#3](https://github.com/clouddwau/sqlparse/issues/3) for why vendor syntax
  needs a dialect, examples of each change, and how to skip separators.
- **Robustness.** `flatten()`, `str()` and `reindent` no longer recurse or
  go quadratic on deep or long input, and `Function.get_window()` returns
  `None` without `OVER`.
- **New.** `sqlparser.serialize` (parse trees as dicts and JSON) and the
  JavaScript package.
- **Tests.** CI benches every change on the ETLAtlas corpus and fails if any
  corpus case gets worse than sqlparse 0.6.1 or the recorded baseline.

## Links

| | |
|---|---|
| Documentation | <https://clouddwau.github.io/sqlparse/> |
| Migrating from sqlparse | <https://clouddwau.github.io/sqlparse/migrating.html> |
| Dialects | <https://clouddwau.github.io/sqlparse/dialects.html> |
| Release notes | [CHANGELOG](CHANGELOG) |
| Issues | <https://github.com/clouddwau/sqlparse/issues> |
| Upstream | <https://github.com/andialbrecht/sqlparse> |
| Online demo (upstream sqlparse) | <https://sqlformat.org/> |

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) to get
started.

A pull request that comes
with tests for the behavior it changes is usually the quickest to review.

For security issues, please follow [SECURITY.md](SECURITY.md) rather than
opening a public issue.

## License

Like sqlparse, sqlparser is licensed under the New BSD license; see [LICENSE](LICENSE) for the
full text. Parts of the code are based on [Pygments](https://pygments.org/),
written by Georg Brandl and others.
