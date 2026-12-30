"""
Evaluating a model: --test and --test-segmental
"""

import pytest

REFERENCE = """\
ab a . ' b
cd c d
cd c . d .
ef .
gh g . h
gh h
ij i . j
"""

HYPOTHESIS = """\
ab a b .
cd . c d
ef "
gh g x
"""


def write(g2p, name, text):
    with open(g2p.path(name), "w", encoding="utf-8") as f:
        f.write(text)
    return name


def table(g2p, name):
    with open(g2p.path(name), encoding="utf-8") as f:
        return [line.rstrip("\n").split("\t") for line in f]


@pytest.fixture
def samples(g2p):
    write(g2p, "reference", REFERENCE)
    write(g2p, "hypothesis", HYPOTHESIS)
    return ["--fake", "hypothesis", "--test", "reference"]


def test_segmental(g2p, samples):
    output = g2p.check(*samples, "--test-segmental", "--result", "table")
    assert "total: 5 strings, 8 symbols" in output
    assert "successfully translated: 4 (80.00%) strings, 6 (75.00%) symbols" in output
    assert "string errors:       1 (25.00%)" in output
    assert "symbol errors:       1 (16.67%)" in output
    assert "translation failed:      1 (20.00%) strings, 2 (25.00%) symbols" in output
    # entry, weight, symbols, insertions, deletions, substitutions, errors
    assert table(g2p, "table") == [
        ["ab", "1", "2", "0", "0", "0", "0"],
        ["cd", "1", "2", "0", "0", "0", "0"],
        ["ef", "1", "0", "0", "0", "0", "0"],
        ["gh", "1", "2", "0", "0", "1", "1"],
    ]


def test_all_symbols_count_without_segmental(g2p, samples):
    g2p.check(*samples, "--result", "table")
    assert [row[-1] for row in table(g2p, "table")] == ["1", "1", "1", "1"]


def test_segmental_with_only_suprasegmental_symbols(g2p):
    write(g2p, "sample", "ef .\n")
    output = g2p.check("--fake", "sample", "--test", "sample", "--test-segmental")
    assert "total: 1 strings, 0 symbols" in output
    assert "symbol errors:       0 (n/a)" in output


def test_segmental_with_a_model(g2p, model, lexicon):
    def scores(*options):
        output = g2p.check("--model", model, "--test", lexicon, *options)
        return [line for line in output.splitlines() if "total" in line or "errors:" in line]

    assert scores()
    # there are no syllable boundaries or stress marks in this lexicon
    assert scores("--test-segmental") == scores()


def test_segmental_with_an_unknown_word(g2p, model):
    write(g2p, "sample", "?? a . b\n")
    output = g2p.check("--model", model, "--test", "sample", "--test-segmental")
    assert "translation failed:      1 (100.00%) strings, 2 (100.00%) symbols" in output
