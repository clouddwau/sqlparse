"""Gate sqlparser changes on the ETLAtlas corpus.

Reads `etlatlas bench` results (sqlparser.json, and sqlparse.json for
sqlparse 0.6.1) from RESULTS and fails if, for any corpus unit, sqlparser
does worse than

* the committed baseline (tests/etlatlas/baseline.json), or
* sqlparse 0.6.1 on the same unit.

"Worse" is per layer: the unit stops parsing, finds fewer correct statement
spans or more wrong ones (L1), gets fewer statement types right (L1), or
fewer token checks right (L2). Improvements never fail the gate; record them
with --update.

It also lists the units sqlparser does not get fully right: the parsing gaps
to work on next.

    python scripts/etlatlas_gate.py RESULTS [--baseline FILE] [--update]
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / 'tests' / 'etlatlas' / 'baseline.json'


def summarize(unit):
    split = unit.get('split') or {}
    return {
        'ok': bool(unit.get('ok')),
        'split': [split.get('tp', 0), split.get('fp', 0), split.get('fn', 0)],
        'types': list(unit.get('types') or [0, 0]),
        'lexical': list(unit.get('lexical') or [0, 0]),
    }


def regressions(new, old):
    """Ways in which summary `new` is worse than summary `old`."""
    out = []
    if old['ok'] and not new['ok']:
        out.append('no longer parses')
    (tp, fp, fn), (otp, ofp, ofn) = new['split'], old['split']
    if tp < otp:
        out.append(f'L1 correct statements {otp} -> {tp}')
    if fp > ofp:
        out.append(f'L1 wrong statements {ofp} -> {fp}')
    if fn > ofn:
        out.append(f'L1 missed statements {ofn} -> {fn}')
    if new['types'][0] < old['types'][0]:
        out.append(f'L1 statement types {old["types"][0]} -> {new["types"][0]}')
    if new['lexical'][0] < old['lexical'][0]:
        out.append(f'L2 token checks {old["lexical"][0]} -> {new["lexical"][0]}')
    return out


def gaps(s):
    out = []
    if not s['ok']:
        out.append('fails to parse')
    tp, fp, fn = s['split']
    if fp or fn:
        out.append(f'split {tp} right, {fp} wrong, {fn} missed')
    if s['types'][0] < s['types'][1]:
        out.append(f'types {s["types"][0]}/{s["types"][1]}')
    if s['lexical'][0] < s['lexical'][1]:
        out.append(f'tokens {s["lexical"][0]}/{s["lexical"][1]}')
    return out


def load_units(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    return data, {k: summarize(u) for k, u in data['units'].items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('results', type=Path)
    ap.add_argument('--baseline', type=Path, default=BASELINE)
    ap.add_argument('--update', action='store_true',
                    help='write the current sqlparser results as the baseline')
    a = ap.parse_args(argv)

    fork_run, fork = load_units(a.results / 'sqlparser.json')
    upstream = {}
    if (a.results / 'sqlparse.json').exists():
        _, upstream = load_units(a.results / 'sqlparse.json')
    base = {}
    if a.baseline.exists():
        base = json.loads(a.baseline.read_text(encoding='utf-8'))['units']

    lines, failed = [], []
    for key in sorted(fork):
        for label, ref in (('baseline', base), ('sqlparse 0.6.1', upstream)):
            if key in ref:
                for r in regressions(fork[key], ref[key]):
                    failed.append(f'{key}: {r} (vs {label})')
    for key in sorted(set(base) - set(fork)):
        lines.append(f'note: baseline unit {key} is no longer in the corpus')
    for key in sorted(set(fork) - set(base)):
        lines.append(f'note: new unit {key} (not in the baseline)')

    t = fork_run['totals']
    report = [
        f'## ETLAtlas gate: sqlparser {fork_run["version"]}', '',
        f'{t["units"]} units, {t["parse_ok"]} parsed, split F1 '
        f'{t.get("split", {}).get("f1", "-")}, type accuracy '
        f'{t.get("type_accuracy", "-")}, token accuracy '
        f'{t.get("lexical_accuracy", "-")}.', '']
    if failed:
        report += ['### Regressions', ''] + [f'- {f}' for f in failed] + ['']
    open_gaps = [(k, gaps(s)) for k, s in sorted(fork.items()) if gaps(s)]
    report += [f'### Gaps ({len(open_gaps)} units)', '']
    report += [f'- `{k}`: {", ".join(g)}' for k, g in open_gaps]
    text = '\n'.join(report + [''] + lines) + '\n'
    print(text)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write(text)

    if a.update:
        a.baseline.parent.mkdir(parents=True, exist_ok=True)
        a.baseline.write_text(json.dumps({
            'sqlparser': fork_run['version'],
            'units': fork,
        }, indent=1, sort_keys=True) + '\n', encoding='utf-8')
        print(f'wrote {a.baseline}')
        return 0
    if failed:
        print(f'FAILED: {len(failed)} regression(s)', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
