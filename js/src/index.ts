/**
 * sqlparser for JavaScript and TypeScript.
 *
 * This runs the Python package (the clouddwau fork of python-sqlparse) in
 * Pyodide, so results match the Python package exactly. The wheel ships with
 * this package and is unpacked into Pyodide's file system: nothing is
 * downloaded from PyPI.
 */
import { loadPyodide, type PyodideInterface } from 'pyodide';

/** A token that is not a group, e.g. a keyword or a name. */
export interface Leaf {
  /** The token type without the `Token.` prefix, e.g. `Keyword.DML`. */
  ttype: string;
  value: string;
  /** Offsets into the input, in UTF-16 code units like JavaScript strings. */
  start: number;
  end: number;
}

/** A group of tokens, e.g. an `Identifier` or a `Parenthesis`. */
export interface Group {
  /** The Python class name, e.g. `Identifier`, `Where`, `Function`. */
  class: string;
  /** Offsets into the input. The group's text is `sql.slice(start, end)`. */
  start: number;
  end: number;
  tokens: Node[];
}

export type Node = Leaf | Group;

/** A parsed statement. */
export interface Statement extends Group {
  class: 'Statement';
  /** The statement type, e.g. `SELECT`, `INSERT`, `CREATE`, or `UNKNOWN`. */
  type: string;
}

export interface DialectOptions {
  /**
   * An ETLAtlas dialect id, e.g. `tsql`, `oracle` or `snowflake` (see
   * `dialects()`). Without one, sqlparser behaves like sqlparse 0.6.1.
   */
  dialect?: string;
}

export interface SplitOptions extends DialectOptions {
  /** Remove the trailing semicolon from each statement. */
  stripSemicolon?: boolean;
}

export interface ParseOptions extends DialectOptions {
  /** Maximum nesting depth while grouping. Deeper input throws SqlParseError. */
  maxGroupingDepth?: number;
  /** Maximum number of tokens in one group. Longer groups throw SqlParseError. */
  maxGroupingTokens?: number;
  /** Units of `start` and `end`. Default `utf16`, as JavaScript string indexes. */
  offsets?: 'utf16' | 'codepoint';
}

export interface FormatOptions extends DialectOptions {
  maxGroupingDepth?: number;
  maxGroupingTokens?: number;
  keywordCase?: 'upper' | 'lower' | 'capitalize';
  identifierCase?: 'upper' | 'lower' | 'capitalize';
  stripComments?: boolean;
  stripWhitespace?: boolean;
  useSpaceAroundOperators?: boolean;
  reindent?: boolean;
  reindentAligned?: boolean;
  indentAfterFirst?: boolean;
  indentTabs?: boolean;
  indentWidth?: number;
  indentColumns?: boolean;
  wrapAfter?: number;
  commaFirst?: boolean;
  compact?: boolean;
  truncateStrings?: number;
  truncateChar?: string;
  outputFormat?: 'sql' | 'python' | 'php';
}

/**
 * Raised when input is too deeply nested or too long to group within the
 * limits (Python's `sqlparser.exceptions.SQLParseError`).
 */
export class SqlParseError extends Error {
  override name = 'SqlParseError';
}

/** Raised for a bad option or argument, e.g. an unknown dialect. */
export class SqlparserOptionError extends Error {
  override name = 'SqlparserOptionError';
  /** The Python exception type, e.g. `ValueError`. */
  readonly pythonError: string;

  constructor(pythonError: string, message: string) {
    super(message);
    this.pythonError = pythonError;
  }
}

export interface Sqlparser {
  /** Split a script into statements, keeping all of their text. */
  split(sql: string, options?: SplitOptions): string[];
  /** Parse a script into statement trees. */
  parse(sql: string, options?: ParseOptions): Statement[];
  /** Format a script, as `sqlparser.format` does in Python. */
  format(sql: string, options?: FormatOptions): string;
  /** The ids of the dialects that can be passed as `dialect`. */
  dialects(): string[];
  /** The version of the Python package, e.g. `0.7.0.dev0`. */
  readonly version: string;
  /** The version of the ETLAtlas dialect profiles bundled with it. */
  readonly profilesVersion: string;
  /** The Pyodide instance sqlparser runs in. */
  readonly pyodide: PyodideInterface;
}

export interface LoadOptions {
  /** An existing Pyodide instance to install sqlparser into. */
  pyodide?: PyodideInterface;
  /** Where Pyodide's own files are, if not next to the `pyodide` package. */
  indexURL?: string;
  /**
   * The sqlparser wheel, as bytes or a URL. By default the wheel that ships
   * with this package (`@clouddwau/sqlparser/wheels/sqlparser.whl`).
   */
  wheel?: ArrayBuffer | Uint8Array | URL | string;
}

interface Info {
  version: string;
  profilesVersion: string;
  dialects: string[];
}

type Response =
  | { ok: true; result: unknown }
  | { ok: false; error: string; message: string };

const isNode = typeof process !== 'undefined' && process.versions?.node !== undefined;

async function wheelBytes(wheel: LoadOptions['wheel']): Promise<Uint8Array> {
  // A plain view: Pyodide rejects subclasses such as Node's Buffer.
  if (wheel instanceof Uint8Array) {
    return new Uint8Array(wheel.buffer, wheel.byteOffset, wheel.byteLength);
  }
  if (wheel instanceof ArrayBuffer) return new Uint8Array(wheel);
  if (isNode && typeof wheel === 'string' && !/^[a-z][a-z0-9+.-]*:\/\//i.test(wheel)) {
    // A file path, relative to the working directory.
    const { readFile } = await import('node:fs/promises');
    return new Uint8Array(await readFile(wheel));
  }
  const url = wheel === undefined
    ? new URL('../wheels/sqlparser.whl', import.meta.url)
    : new URL(wheel, globalThis.location?.href);
  if (url.protocol === 'file:') {
    const { readFile } = await import('node:fs/promises');
    const { fileURLToPath } = await import('node:url');
    return new Uint8Array(await readFile(fileURLToPath(url)));
  }
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`could not fetch the sqlparser wheel from ${url}: ${response.status}`);
  }
  return new Uint8Array(await response.arrayBuffer());
}

/**
 * Load Pyodide and sqlparser. This takes a few seconds, so load once and
 * reuse the result.
 */
export async function loadSqlparser(options: LoadOptions = {}): Promise<Sqlparser> {
  const [pyodide, bytes] = await Promise.all([
    options.pyodide ?? loadPyodide(options.indexURL ? { indexURL: options.indexURL } : {}),
    wheelBytes(options.wheel),
  ]);
  const sitePackages = pyodide.runPython(
    'import sysconfig; sysconfig.get_paths()["purelib"]') as string;
  pyodide.unpackArchive(bytes, 'wheel', { extractDir: sitePackages });
  const pyCall = pyodide.pyimport('sqlparser.serialize').call as (request: string) => string;

  function call(op: string, sql: string, opts: object = {}): unknown {
    const response = JSON.parse(pyCall(JSON.stringify({ op, sql, options: opts }))) as Response;
    if (response.ok) return response.result;
    if (response.error === 'SQLParseError') throw new SqlParseError(response.message);
    throw new SqlparserOptionError(response.error, response.message);
  }

  const info = call('info', '') as Info;
  return {
    split: (sql, opts) => call('split', sql, opts) as string[],
    parse: (sql, opts) => call('parse', sql, opts) as Statement[],
    format: (sql, opts) => call('format', sql, opts) as string,
    dialects: () => [...info.dialects],
    version: info.version,
    profilesVersion: info.profilesVersion,
    pyodide,
  };
}
