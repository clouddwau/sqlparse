// Build the Python wheel with uv and copy it to wheels/sqlparser.whl, the
// name the loader looks for.
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const js = dirname(dirname(fileURLToPath(import.meta.url)));
const repo = dirname(js);
const out = mkdtempSync(join(tmpdir(), 'sqlparser-wheel-'));
try {
  execFileSync('uv', ['build', '--wheel', '--out-dir', out], { cwd: repo, stdio: 'inherit' });
  const wheels = readdirSync(out).filter((name) => name.endsWith('.whl'));
  if (wheels.length !== 1) {
    throw new Error(`expected one wheel in ${out}, found ${wheels.length}`);
  }
  mkdirSync(join(js, 'wheels'), { recursive: true });
  copyFileSync(join(out, wheels[0]), join(js, 'wheels', 'sqlparser.whl'));
  console.log(`wheels/sqlparser.whl <- ${wheels[0]}`);
} finally {
  rmSync(out, { recursive: true, force: true });
}
