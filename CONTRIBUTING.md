# Contributing to sqlparser

Thanks for your interest in contributing to sqlparser, the clouddwau fork of
sqlparse. All contributors are expected to follow the
[code of conduct](CODE_OF_CONDUCT.md).

- **Questions and bugs:** [open an issue](https://github.com/clouddwau/sqlparse/issues/new/choose).
- **Security problems:** report them privately, as [SECURITY.md](SECURITY.md) describes.
- **Development setup:** `uv run --group dev pytest tests/` runs the tests; [AGENTS.md](AGENTS.md)
  lists the other commands (lint, benchmarks, regex audit, fuzzing, docs, the ETLAtlas gate).

## Rules for changes

- Without a `dialect`, sqlparser keeps sqlparse 0.6.1 behaviour, except for fixes to output that was
  invalid, lost statements or changed data. Each such fix gets a CHANGELOG entry.
- Every behaviour change needs a test and a CHANGELOG entry under "Development Version".
- **Corpus first.** Dialect behaviour is defined by [ETLAtlas](https://github.com/clouddwau/ETLAtlas):
  its profiles (copied into `sqlparser/dialects/etlatlas-profiles.json`, never edited by hand) and its corpus
  cases, whose expected results come from vendor documentation or engine runs. A dialect behaviour that
  ETLAtlas doesn't cover gets an ETLAtlas case first. Pull requests here never change ETLAtlas
  expectations.
- CI benches every change on the ETLAtlas corpus and fails if any case gets worse than the recorded
  baseline or sqlparse 0.6.1.
- Porting an open upstream sqlparse pull request is welcome: reimplement it here with our own tests, and
  link the upstream PR.
