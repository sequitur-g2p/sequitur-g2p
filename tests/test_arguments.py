"Arguments that do not belong to any option are reported, not ignored."

import subprocess
import sys


def test_forgotten_apply(g2p, released_model):
    with open(g2p.path("words.txt"), "w") as f:
        f.write("a\n")
    result = g2p("--model", released_model, "words.txt")
    assert result.returncode == 2
    assert result.stdout == ""
    assert "unexpected argument: 'words.txt'" in result.stderr
    assert "--apply FILE" in result.stderr


def test_nothing_is_done_with_unexpected_arguments(g2p, lexicon):
    result = g2p("--train", lexicon, "--write-model", "model", "test.lex")
    assert result.returncode == 2
    assert "unexpected argument: 'test.lex'" in result.stderr


def test_empty_arguments_are_harmless(g2p, lexicon):
    assert "total: 23 strings" in g2p.check("--fake", lexicon, "--test", lexicon, "", "")
    assert "unexpected argument: 'x'" in g2p("--fake", lexicon, "", "x").stderr


def test_makeOvModel(tmp_path):
    command = [sys.executable, "-m", "sequitur_g2p.makeOvModel", "--write-tokens", "tokens", "lexicon.xml"]
    result = subprocess.run(command, stderr=subprocess.PIPE, encoding="utf-8", cwd=str(tmp_path), timeout=300)
    assert result.returncode == 2
    assert "unexpected argument: 'lexicon.xml'" in result.stderr


def test_usage(g2p):
    assert "[OPTION]...\n" in g2p.check("--help")
