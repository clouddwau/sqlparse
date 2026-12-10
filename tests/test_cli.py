import subprocess
import sys

import pytest

import sqlparser


def test_cli_main_empty():
    with pytest.raises(SystemExit):
        sqlparser.cli.main([])


def test_parser_empty():
    with pytest.raises(SystemExit):
        parser = sqlparser.cli.create_parser()
        parser.parse_args([])


def test_main_help():
    # Call with the --help option as a basic sanity check.
    with pytest.raises(SystemExit) as exinfo:
        sqlparser.cli.main(["--help", ])
    assert exinfo.value.code == 0


def test_valid_args(filepath):
    # test doesn't abort
    path = filepath('function.sql')
    assert sqlparser.cli.main([path, '-r']) is not None


def test_invalid_choice(filepath):
    path = filepath('function.sql')
    with pytest.raises(SystemExit):
        sqlparser.cli.main([path, '-l', 'Spanish'])


def test_invalid_args(filepath, capsys):
    path = filepath('function.sql')
    sqlparser.cli.main([path, '-r', '--indent_width', '0'])
    _, err = capsys.readouterr()
    assert err == ("[ERROR] Invalid options: indent_width requires "
                   "a positive integer\n")


def test_invalid_infile(filepath, capsys):
    path = filepath('missing.sql')
    sqlparser.cli.main([path, '-r'])
    _, err = capsys.readouterr()
    assert err[:22] == "[ERROR] Failed to read"


def test_invalid_outfile(filepath, capsys):
    path = filepath('function.sql')
    outpath = filepath('/missing/function.sql')
    sqlparser.cli.main([path, '-r', '-o', outpath])
    _, err = capsys.readouterr()
    assert err[:22] == "[ERROR] Failed to open"


def test_stdout(filepath, load_file, capsys):
    path = filepath('begintag.sql')
    expected = load_file('begintag.sql')
    sqlparser.cli.main([path])
    out, _ = capsys.readouterr()
    assert out == expected


def test_script():
    # Call with the --help option as a basic sanity check.
    cmd = [sys.executable, '-m', 'sqlparser.cli', '--help']
    assert subprocess.call(cmd) == 0


@pytest.mark.parametrize('fpath, encoding', (
    ('encoding_utf8.sql', 'utf-8'),
    ('encoding_gbk.sql', 'gbk'),
))
def test_encoding_stdout(fpath, encoding, filepath, load_file, capfd):
    path = filepath(fpath)
    expected = load_file(fpath, encoding)
    sqlparser.cli.main([path, '--encoding', encoding])
    out, _ = capfd.readouterr()
    assert out == expected


@pytest.mark.parametrize('fpath, encoding', (
    ('encoding_utf8.sql', 'utf-8'),
    ('encoding_gbk.sql', 'gbk'),
))
def test_encoding_output_file(fpath, encoding, filepath, load_file, tmpdir):
    in_path = filepath(fpath)
    expected = load_file(fpath, encoding)
    out_path = tmpdir.dirname + '/encoding_out.sql'
    sqlparser.cli.main([in_path, '--encoding', encoding, '-o', out_path])
    out = load_file(out_path, encoding)
    assert out == expected


@pytest.mark.parametrize('fpath, encoding', (
    ('encoding_utf8.sql', 'utf-8'),
    ('encoding_gbk.sql', 'gbk'),
))
def test_encoding_stdin(fpath, encoding, filepath, load_file, capfd):
    path = filepath(fpath)
    expected = load_file(fpath, encoding)
    old_stdin = sys.stdin
    with open(path) as f:
        sys.stdin = f
        sqlparser.cli.main(['-', '--encoding', encoding])
    sys.stdin = old_stdin
    out, _ = capfd.readouterr()
    assert out == expected


def test_encoding(filepath, capsys):
    path = filepath('test_cp1251.sql')
    expected = 'insert into foo values (1); -- Песня про надежду\n'
    sqlparser.cli.main([path, '--encoding=cp1251'])
    out, _ = capsys.readouterr()
    assert out == expected


def test_cli_multiple_files_with_inplace(tmpdir):
    """Test CLI with multiple files and --in-place flag."""
    # Create test files
    file1 = tmpdir.join("test1.sql")
    file1.write("select   *   from   foo")
    file2 = tmpdir.join("test2.sql")
    file2.write("select   *   from   bar")

    # Run sqlformat with --in-place
    result = sqlparser.cli.main([str(file1), str(file2), '--in-place', '--reindent'])

    assert result == 0
    # Files should be modified in-place
    assert "select" in file1.read()
    assert "select" in file2.read()


def test_cli_multiple_files_without_inplace_fails(tmpdir, capsys):
    """Test that multiple files require --in-place flag."""
    file1 = tmpdir.join("test1.sql")
    file1.write("select * from foo")
    file2 = tmpdir.join("test2.sql")
    file2.write("select * from bar")

    result = sqlparser.cli.main([str(file1), str(file2)])

    assert result != 0  # Should fail
    _, err = capsys.readouterr()
    assert "Multiple files require --in-place flag" in err


def test_cli_inplace_with_stdin_fails(capsys):
    """Test that --in-place flag cannot be used with stdin."""
    result = sqlparser.cli.main(['-', '--in-place'])
    assert result != 0  # Should fail
    _, err = capsys.readouterr()
    assert "Cannot use --in-place with stdin" in err


def test_cli_outfile_with_multiple_files_fails(tmpdir, capsys):
    """Test that -o cannot be used with multiple files."""
    file1 = tmpdir.join("test1.sql")
    file1.write("select * from foo")
    file2 = tmpdir.join("test2.sql")
    file2.write("select * from bar")
    out = tmpdir.join("out.sql")

    result = sqlparser.cli.main([str(file1), str(file2), '-o', str(out)])
    assert result != 0  # Should fail
    _, err = capsys.readouterr()
    assert "Cannot use -o/--outfile with multiple files" in err


def test_cli_single_file_inplace(tmpdir):
    """Test --in-place flag with a single file."""
    test_file = tmpdir.join("test.sql")
    test_file.write("select   *   from   foo")

    result = sqlparser.cli.main([str(test_file), '--in-place', '--keywords', 'upper'])

    assert result == 0
    content = test_file.read()
    assert "SELECT" in content


def test_cli_error_handling_continues(tmpdir, capsys):
    """Test that errors in one file don't stop processing of others."""
    file1 = tmpdir.join("test1.sql")
    file1.write("select * from foo")
    # file2 doesn't exist - it will cause an error
    file3 = tmpdir.join("test3.sql")
    file3.write("select * from baz")

    result = sqlparser.cli.main([str(file1), str(tmpdir.join("nonexistent.sql")),
                               str(file3), '--in-place'])

    # Should return error code but still process valid files
    assert result != 0
    assert "select * from foo" in file1.read()
    assert "select * from baz" in file3.read()
    _, err = capsys.readouterr()
    assert "Failed to read" in err


# A statement that exceeds MAX_GROUPING_TOKENS, so formatting with --reindent
# raises SQLParseError.
TOO_MANY_TOKENS_SQL = 'select ' + 'a, ' * 6000 + 'a from t'


def test_cli_inplace_keeps_file_on_format_error(tmpdir, capsys):
    test_file = tmpdir.join("test.sql")
    test_file.write(TOO_MANY_TOKENS_SQL)

    result = sqlparser.cli.main([str(test_file), '--in-place', '--reindent'])

    assert result == 1
    assert test_file.read() == TOO_MANY_TOKENS_SQL
    _, err = capsys.readouterr()
    assert err.startswith("[ERROR] Failed to format")


def test_cli_outfile_keeps_file_on_format_error(tmpdir, capsys):
    in_file = tmpdir.join("in.sql")
    in_file.write(TOO_MANY_TOKENS_SQL)
    out_file = tmpdir.join("out.sql")
    out_file.write("select 1")

    result = sqlparser.cli.main([str(in_file), '-o', str(out_file), '--reindent'])

    assert result == 1
    assert out_file.read() == "select 1"
    _, err = capsys.readouterr()
    assert err.startswith("[ERROR] Failed to format")


# --- ported from upstream sqlparse PRs 904, 900 and 870 ---------------------

@pytest.mark.parametrize('option', ['comma_first', 'compact'])
@pytest.mark.parametrize('value, expected', [
    ('true', True), ('True', True), ('1', True),
    ('false', False), ('FALSE', False), ('0', False),
])
def test_bool_options_read_true_and_false(option, value, expected):
    args = sqlparser.cli.create_parser().parse_args(
        ['-', '--' + option, value])
    assert args.__dict__[option] is expected


@pytest.mark.parametrize('option', ['comma_first', 'compact'])
def test_bool_options_default_to_false(option):
    args = sqlparser.cli.create_parser().parse_args(['-'])
    assert args.__dict__[option] is False


@pytest.mark.parametrize('value', ['yes', '2', ''])
def test_bool_options_reject_other_values(value, capsys):
    with pytest.raises(SystemExit) as exinfo:
        sqlparser.cli.main(['-', '--compact', value])
    assert exinfo.value.code == 2
    err = capsys.readouterr().err
    assert '--compact' in err and 'expected true, false, 1 or 0' in err


def test_comma_first_false_leaves_commas_last(tmpdir, capsys):
    # type=bool read "False" as true.
    path = tmpdir.join('q.sql')
    path.write('select a, b from foo')
    assert sqlparser.cli.main(
        [str(path), '-r', '--comma_first', 'False']) == 0
    assert capsys.readouterr().out == 'select a,\n       b\nfrom foo'
    assert sqlparser.cli.main(
        [str(path), '-r', '--comma_first', 'True']) == 0
    assert capsys.readouterr().out == 'select a\n     , b\nfrom foo'


@pytest.mark.parametrize('ending', ['', '\n', '\n\n'])
def test_stdout_keeps_a_final_newline(tmpdir, capsys, ending):
    path = tmpdir.join('q.sql')
    path.write('select 1;' + ending)
    assert sqlparser.cli.main([str(path), '-k', 'upper']) == 0
    assert capsys.readouterr().out == 'SELECT 1;' + ('\n' if ending else '')


def test_in_place_keeps_a_final_newline(tmpdir):
    path = tmpdir.join('q.sql')
    path.write('select 1;\n')
    assert sqlparser.cli.main([str(path), '-k', 'upper', '--in-place']) == 0
    assert path.read() == 'SELECT 1;\n'


def test_argument_errors_point_at_help(capsys):
    with pytest.raises(SystemExit) as exinfo:
        sqlparser.cli.main([])
    assert exinfo.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith('usage: sqlparser-format ')
    assert "Try 'sqlparser-format --help' for more information." in err
