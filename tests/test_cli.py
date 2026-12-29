"End-to-end tests of the command line tool, as described in README.md."

import os
import re

import pytest


def parseApplied(output):
    return dict(line.split("\t") for line in output.splitlines())


def logLikelihoods(output):
    return [float(x) for x in re.findall(r"^LL train: (\S+)", output, re.M)]


def test_help(g2p):
    assert "--write-model" in g2p.check("--help")


def test_training_is_deterministic_without_devel(g2p, lexicon):
    outputs = [g2p.check("--train", lexicon, "-i", 2, "-I", 5, "--write-model", name) for name in ("a", "b")]
    first, second = map(logLikelihoods, outputs)
    assert len(first) == 5
    assert first == pytest.approx(second, rel=1e-12)
    # EM must not make the training data less likely
    assert all(new >= old - 1e-6 for old, new in zip(first, first[1:]))


def test_training_with_devel(g2p, lexicon):
    output = g2p.check("--train", lexicon, "--devel", lexicon, "-i", 2, "-I", 4, "--write-model", "model")
    assert "LL devel:" in output
    assert os.path.exists(g2p.path("model"))


def test_training_with_devel_portion(g2p, lexicon):
    output = g2p.check("--train", lexicon, "--devel", "20%", "-i", 1, "-I", 3, "--write-model", "model")
    assert "training sample: 18 + 5 devel" in output


def test_apply_from_file_and_stdin(g2p, model, entries, expected):
    words = "".join(word + "\n" for word, phonemes in entries)
    with open(g2p.path("words.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(words)
    fromFile = g2p.check("--model", model, "--apply", "words.txt")
    fromStdin = g2p.check("--model", model, "--apply", "-", input=words)
    assert fromFile == fromStdin == expected
    # there once was a bug that emptied the input file
    with open(g2p.path("words.txt"), encoding="utf-8", newline="") as f:
        assert f.read() == words


def test_unknown_letter_is_reported(g2p, model, entries):
    word, phonemes = entries[0]
    result = g2p("--model", model, "--apply", "-", input="0\n%s\n" % word)
    assert result.returncode == 0
    assert 'failed to convert "0"' in result.stderr
    assert parseApplied(result.stdout) == {word: phonemes}


def test_variants(g2p, model, entries):
    word, phonemes = entries[0]
    output = g2p.check("--model", model, "--variants-number", 3, "--apply", "-", input=word + "\n")
    rows = [line.split("\t") for line in output.splitlines()]
    assert 1 <= len(rows) <= 3
    assert [int(row[1]) for row in rows] == list(range(len(rows)))
    assert rows[0][0] == word and rows[0][3] == phonemes
    posteriors = [float(row[2]) for row in rows]
    assert posteriors == sorted(posteriors, reverse=True)
    assert 0.0 < sum(posteriors) <= 1.0 + 1e-5


def test_transpose(g2p, model, entries):
    g2p.check("--model", model, "--transpose", "--write-model", "p2g")
    word, phonemes = entries[0]
    output = g2p.check("--model", "p2g", "--transpose", "--apply", "-", input=phonemes + "\n")
    assert output.splitlines()[0].startswith(phonemes + "\t")


def test_evaluation(g2p, model, lexicon):
    output = g2p.check("--model", model, "--test", lexicon)
    assert "total: 23 strings" in output
    # the unigram model gets three words wrong
    assert re.search(r"translation failed:\s+0 ", output)
    assert re.search(r"total string errors:\s+3 ", output)


def test_missing_arguments(g2p):
    result = g2p()
    assert result.returncode == 1
    assert "--help" in result.stdout
