"Input of --apply and --word that is given as phonemes."

import pytest

LEFT = "ab AA B\nba B AA\naab AA AA B\nbab B AA B\n"
RIGHT = "ab ah p\nba p ah\naab ah ah p\nbab p ah p\n"


def train(g2p, *options):
    g2p.check(*options, "--devel", "0%", "-s", "1,1,1,1", "-i", 2, "-I", 5, "--write-model", "model")


@pytest.fixture
def p2p(g2p, tmp_path):
    "apply a phoneme-to-phoneme model"
    (tmp_path / "left.lex").write_text(LEFT, encoding="utf-8")
    (tmp_path / "right.lex").write_text(RIGHT, encoding="utf-8")
    train(g2p, "--phoneme-to-phoneme", "--train", "left.lex:right.lex")
    return lambda *args, **kwargs: g2p("--phoneme-to-phoneme", "--model", "model", *args, **kwargs)


@pytest.fixture
def p2g(g2p, tmp_path):
    "apply a grapheme-to-phoneme model in the other direction"
    (tmp_path / "left.lex").write_text(LEFT, encoding="utf-8")
    train(g2p, "--train", "left.lex")
    return lambda *args, **kwargs: g2p("--transpose", "--model", "model", *args, **kwargs)


def test_phoneme_to_phoneme_skips_blank_lines(p2p):
    result = p2p("--apply", "-", input="\nw1 AA B\n\n \t \nw2 B AA\n\n")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "w1\tah p\nw2\tp ah\n"


@pytest.mark.parametrize("position", [0, 1, 2])
def test_transpose_skips_lines_in_unknown_format(p2g, position):
    lines = ["w1\tAA B\n", "B AA\n"]
    lines.insert(position, "bad\tAA\tB\n")
    result = p2g("--apply", "-", input="".join(lines))
    assert result.returncode == 0, result.stderr
    assert result.stdout == "w1\ta b\nB AA\tb a\n"
    assert result.stderr.count("unknown format in file:  bad\tAA\tB\n") == 1


@pytest.mark.parametrize("word", ["AA B", " AA  B "])
def test_word_of_phonemes(p2p, word):
    result = p2p("--word", word)
    assert result.returncode == 0, result.stderr
    assert result.stdout == word + "\tah p\n", result.stderr


def test_word_of_phonemes_transposed(p2g):
    assert p2g("--word", "AA B").stdout == "AA B\ta b\n"
