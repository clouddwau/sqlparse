// Tests of the built package (dist/) with the bundled wheel (wheels/).
// Run `npm run build:wheel && npm run build` first.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { before, describe, test } from 'node:test';
import { fileURLToPath } from 'node:url';

import { loadSqlparser, SqlParseError, SqlparserOptionError } from '../dist/index.js';

let sp;

before(async () => {
  sp = await loadSqlparser();
});

function* leaves(node) {
  const stack = [node];
  while (stack.length) {
    const n = stack.pop();
    if (n.tokens) stack.push(...[...n.tokens].reverse());
    else yield n;
  }
}

describe('info', () => {
  test('version and dialects', () => {
    assert.match(sp.version, /^\d+\.\d+\.\d+/);
    assert.ok(sp.profilesVersion);
    assert.ok(sp.dialects().includes('tsql'));
    assert.ok(sp.dialects().includes('oracle'));
  });
});

describe('split', () => {
  test('without a dialect, as sqlparse 0.6.1', () => {
    assert.deepEqual(sp.split('select 1; select 2;'), ['select 1;', 'select 2;']);
    assert.deepEqual(sp.split('select 1; select 2;', { stripSemicolon: true }),
      ['select 1', 'select 2']);
  });

  test('T-SQL batches and statements without semicolons', () => {
    const sql = 'TRUNCATE TABLE stg\nINSERT INTO stg SELECT * FROM src\nGO\n';
    assert.deepEqual(sp.split(sql, { dialect: 'tsql' }),
      ['TRUNCATE TABLE stg', 'INSERT INTO stg SELECT * FROM src', 'GO']);
  });

  test('an Oracle block ends at the slash', () => {
    const sql = 'BEGIN\n  x := 1;\n  y := 2;\nEND;\n/\nSELECT 1 FROM dual;';
    assert.deepEqual(sp.split(sql, { dialect: 'oracle' }),
      ['BEGIN\n  x := 1;\n  y := 2;\nEND;', '/', 'SELECT 1 FROM dual;']);
  });
});

describe('parse', () => {
  test('statement trees with offsets into the input', () => {
    const sql = 'SELECT a AS b FROM t; UPDATE t SET a = 1';
    const stmts = sp.parse(sql);
    assert.deepEqual(stmts.map((s) => s.type), ['SELECT', 'UPDATE']);
    assert.equal(stmts[0].class, 'Statement');
    assert.equal(stmts[1].start, stmts[0].end);
    assert.equal(stmts[1].end, sql.length);
    const ident = stmts[0].tokens.find((t) => t.class === 'Identifier');
    assert.equal(sql.slice(ident.start, ident.end), 'a AS b');
    for (const stmt of stmts) {
      for (const leaf of leaves(stmt)) {
        assert.equal(sql.slice(leaf.start, leaf.end), leaf.value);
      }
    }
    assert.deepEqual(stmts[0].tokens[0],
      { ttype: 'Keyword.DML', value: 'SELECT', start: 0, end: 6 });
  });

  test('offsets are UTF-16 code units', () => {
    const sql = "SELECT '\u{1F600}' AS e, 'é' AS f";
    const [stmt] = sp.parse(sql);
    assert.equal(stmt.end, sql.length);
    for (const leaf of leaves(stmt)) {
      assert.equal(sql.slice(leaf.start, leaf.end), leaf.value);
    }
    const [cp] = sp.parse(sql, { offsets: 'codepoint' });
    assert.equal(cp.end, [...sql].length);
  });

  test('input beyond the grouping limits throws SqlParseError', () => {
    const sql = 'SELECT ' + Array(50).fill('a').join('+');
    assert.throws(() => sp.parse(sql, { maxGroupingTokens: 10 }), SqlParseError);
  });

  test('bad options throw SqlparserOptionError', () => {
    assert.throws(() => sp.split('x', { dialect: 'nope' }), (err) => {
      assert.ok(err instanceof SqlparserOptionError);
      assert.equal(err.pythonError, 'ValueError');
      return true;
    });
    assert.throws(() => sp.split('x', { reindent: true }), /unknown option\(s\): reindent/);
  });
});

describe('format', () => {
  test('as sqlparser.format', () => {
    assert.equal(sp.format('select a from t', { keywordCase: 'upper', reindent: true }),
      'SELECT a\nFROM t');
    assert.equal(sp.format('select 1 -- c', { stripComments: true }), 'select 1');
  });
});

describe('loading', () => {
  test('from wheel bytes into an existing Pyodide', async () => {
    const wheel = await readFile(new URL('../wheels/sqlparser.whl', import.meta.url));
    const again = await loadSqlparser({ pyodide: sp.pyodide, wheel });
    assert.equal(again.version, sp.version);
    assert.deepEqual(again.split('select 1; select 2'), ['select 1;', 'select 2']);
  });

  test('from a wheel file path', async () => {
    const path = fileURLToPath(new URL('../wheels/sqlparser.whl', import.meta.url));
    const again = await loadSqlparser({ pyodide: sp.pyodide, wheel: path });
    assert.equal(again.version, sp.version);
  });
});
