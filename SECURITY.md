# Security Policy

This is the clouddwau fork of sqlparse, published as `clouddw-sqlparser` and
imported as `sqlparser`. Upstream sqlparse ended maintenance at 0.6.1; security
fixes for this fork are made here.

## Supported versions

Only the latest release gets security fixes. There is no major version yet.

| Version | Supported |
|---|---|
| latest release | yes |
| older | no |
| upstream `sqlparse` (any version) | no: report those to upstream, or check whether this fork already fixes it |

## What counts as a vulnerability

sqlparser is often fed SQL that its caller did not write, so these are in scope:

- input that makes `parse`, `split`, `format` or the CLI hang, or use time or
  memory that grows faster than linearly with input size;
- input that makes the library raise anything other than `SQLParseError`
  (crashes, `RecursionError`, `IndexError`, ...);
- input that is split or lexed so that one statement's text ends up inside
  another, or a string or comment ends in the wrong place, when the
  statement boundaries are used for a security decision;
- output formats (`python`, `php`) that let SQL text inject code into the
  generated snippet.

A parser that misreads valid SQL is a bug, not a vulnerability, unless it falls
under one of the cases above.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private reporting instead:
go to the [Security Advisories](https://github.com/clouddwau/sqlparse/security/advisories)
page and click "Report a vulnerability".

Include a minimal input that reproduces it, the version, and what you expected.
If the bug is also in upstream sqlparse 0.6.1, say so; we credit reporters in
the advisory and the CHANGELOG unless you ask us not to.
