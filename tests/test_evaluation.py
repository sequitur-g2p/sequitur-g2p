"""
Evaluating a model: --test, --test-segmental and --self-test
"""

import os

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


def results(output):
    "the summaries, without the name in the first line"
    return [part.split("\n    \n")[0] for part in output.split("    total: ")[1:]]


@pytest.mark.parametrize("training", [True, False])
@pytest.mark.parametrize("transpose", [[], ["--transpose"]])
def test_self_test_is_the_same_as_test(g2p, model, lexicon, training, transpose):
    options = ["--train", lexicon, "-i", 1, "-I", 3] if training else ["--model", model]
    output = g2p.check(*options, *transpose, "--devel", lexicon, "--self-test", "--test", lexicon)
    selfTest, test = results(output)
    assert "string errors" in test
    assert selfTest == test


@pytest.mark.parametrize(
    "options",
    [
        ["--train", "lexicon"],
        ["--model", "model"],
        ["--model", "model", "--devel", "5%"],
        ["--resume-from-checkpoint", "model", "--devel", "5%"],
    ],
)
def test_self_test_without_a_devel_sample(g2p, model, lexicon, options):
    options = [{"lexicon": lexicon, "model": model}.get(option, option) for option in options]
    result = g2p(*options, "--self-test", "--write-model", "new")
    assert result.returncode == 1
    assert result.stderr.startswith("error: cannot do --self-test")
    assert "iteration" not in result.stdout
    assert not os.path.exists(g2p.path("new"))


@pytest.mark.parametrize("devel", ["empty", "0%"])
def test_self_test_with_an_empty_devel_sample(g2p, lexicon, devel):
    write(g2p, "empty", "")
    options = ["--train", lexicon, "-i", 1, "-I", 3, "--devel", devel, "--write-model", "new"]
    result = g2p(*options, "--self-test", "--word", "a")
    assert result.returncode == 1
    assert "error: cannot do --self-test, the devel sample is empty" in result.stderr
    # everything else is still done
    assert os.path.exists(g2p.path("new"))
    assert "\na\t" in result.stdout or "failed to convert" in result.stderr


def test_self_test_of_a_model_with_an_empty_devel_sample(g2p, model):
    write(g2p, "empty", "")
    result = g2p("--model", model, "--devel", "empty", "--self-test")
    assert result.returncode == 1
    assert "the devel sample is empty" in result.stderr
