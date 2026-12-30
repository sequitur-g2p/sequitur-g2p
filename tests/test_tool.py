"Tests of the options that all command line tools share."

import optparse
import pstats
import subprocess
import sys

import pytest

from sequitur_g2p import tool


def runTool(main, *args):
    "exit status of a tool with the given main function"
    optparser = optparse.OptionParser()
    tool.addOptions(optparser)
    with pytest.raises(SystemExit) as exit:
        tool.run(main, *optparser.parse_args([str(a) for a in args]))
    return exit.value.code


def profiledFunctions(path):
    return {name for _, _, name in pstats.Stats(str(path)).stats}


def test_resource_usage(g2p, released_model):
    plain = g2p("--model", released_model, "--word", "роз")
    result = g2p("--resource-usage", "--model", released_model, "--word", "роз")
    assert result.returncode == 0, result.stderr
    assert result.stdout == plain.stdout
    assert "elapsed time:" in result.stderr
    assert "processor time:" in result.stderr


def test_profile(g2p, released_model):
    arguments = ["--model", released_model, "--apply", "-"]
    plain = g2p(*arguments, input="роз\n")
    result = g2p("--profile", "profile", *arguments, input="роз\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == plain.stdout != ""
    assert "function calls" in result.stderr
    assert "mainApply" in profiledFunctions(g2p.path("profile"))


def test_profile_and_resource_usage_of_another_tool(tmp_path):
    (tmp_path / "text").write_text("a b a\n", encoding="utf-8")
    command = [sys.executable, "-m", "sequitur_g2p.mGramCounts", "-R", "-p", "profile", "-t", "text", "-w", "counts"]
    result = subprocess.run(command, stderr=subprocess.PIPE, encoding="utf-8", cwd=str(tmp_path), timeout=300)
    assert result.returncode == 0, result.stderr
    assert "function calls" in result.stderr
    assert "processor time:" in result.stderr
    assert "main" in profiledFunctions(tmp_path / "profile")
    assert (tmp_path / "counts").exists()


@pytest.mark.parametrize("status", [None, 0, 1, 3])
def test_profile_keeps_the_exit_status(tmp_path, status):
    assert runTool(lambda options, args: status, "--profile", tmp_path / "profile") == status


@pytest.mark.parametrize("error, status", [(SystemExit(7), 7), (tool.UsageError("wrong"), 1)])
def test_profile_is_written_if_main_fails(tmp_path, error, status):
    def failingMain(options, args):
        raise error

    assert runTool(failingMain, "--profile", tmp_path / "profile") == status
    assert "failingMain" in profiledFunctions(tmp_path / "profile")


def test_profile_is_written_if_main_crashes(tmp_path):
    def crashingMain(options, args):
        raise ZeroDivisionError

    with pytest.raises(ZeroDivisionError):
        runTool(crashingMain, "--profile", tmp_path / "profile")
    assert "crashingMain" in profiledFunctions(tmp_path / "profile")


def test_unwritable_profile_is_reported_first(tmp_path, capsys):
    def main(options, args):
        pytest.fail("main was called")

    assert runTool(main, "--profile", tmp_path / "missing" / "profile") == 1
    assert "error: cannot write the profile" in capsys.readouterr().err
