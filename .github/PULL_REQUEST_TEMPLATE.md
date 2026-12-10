## What this changes

<!-- One or two sentences. Link the issue, and the upstream sqlparse PR if this ports one. -->

## Checklist

- [ ] `uv run --group dev pytest tests/` and `uv run --group dev ruff check sqlparser/` pass.
- [ ] Every behaviour change has a test and a CHANGELOG entry under "Development Version".
- [ ] Without a dialect, output is unchanged from sqlparse 0.6.1, or the CHANGELOG says why it changes.
- [ ] Code that loops over tokens or text: `make benchmark` and `make regex-audit` pass, with a new vector if needed.

**Corpus first** (see CONTRIBUTING.md):
- [ ] A dialect behaviour this changes is covered by an ETLAtlas corpus case, or there is an ETLAtlas issue for one: <!-- link -->
- [ ] Dialect facts (separators, quotes, block forms) come from the ETLAtlas profiles, not code here, and
      `sqlparser/dialects/etlatlas-profiles.json` is an unedited `etlatlas export --target profiles`.
- [ ] The ETLAtlas gate passes: no corpus case is worse than the baseline or sqlparse 0.6.1.
- [ ] Ports of upstream PRs are reimplemented here, with our own tests.
