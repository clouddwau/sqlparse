"""The ETLAtlas gate script (scripts/etlatlas_gate.py)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    'etlatlas_gate', ROOT / 'scripts' / 'etlatlas_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def unit(ok=True, tp=1, fp=0, fn=0, types=(1, 1), lexical=(1, 1)):
    return {'ok': ok, 'split': {'tp': tp, 'fp': fp, 'fn': fn},
            'types': list(types), 'lexical': list(lexical)}


def test_regressions():
    old = gate.summarize(unit())
    assert gate.regressions(gate.summarize(unit()), old) == []
    assert gate.regressions(gate.summarize(unit(ok=False)), old) == [
        'no longer parses']
    assert gate.regressions(gate.summarize(unit(tp=0, fn=1)), old) == [
        'L1 correct statements 1 -> 0', 'L1 missed statements 0 -> 1']
    assert gate.regressions(gate.summarize(unit(lexical=(0, 1))), old) == [
        'L2 token checks 1 -> 0']
    # improvements never fail
    assert gate.regressions(old, gate.summarize(unit(tp=0, fn=1))) == []


def write(path, units):
    path.write_text(json.dumps({'version': 'x', 'totals': {
        'units': len(units), 'parse_ok': len(units)}, 'units': units}))


def test_main_fails_on_regression_against_upstream(tmp_path):
    write(tmp_path / 'sqlparser.json', {'a': unit(tp=0, fn=1)})
    write(tmp_path / 'sqlparse.json', {'a': unit()})
    base = tmp_path / 'baseline.json'
    assert gate.main([str(tmp_path), '--baseline', str(base)]) == 1
    write(tmp_path / 'sqlparser.json', {'a': unit()})
    assert gate.main([str(tmp_path), '--baseline', str(base), '--update']) == 0
    assert gate.main([str(tmp_path), '--baseline', str(base)]) == 0
