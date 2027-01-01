"End-to-end tests of the command line tool, as described in README.md."

import importlib.metadata
import itertools
import os
import re
import subprocess
import sys

import pytest

from sequitur_g2p import modelio


def parseApplied(output):
    return dict(line.split("\t") for line in output.splitlines())


def logLikelihoods(output):
    return [float(x) for x in re.findall(r"^LL \w+: (\S+)", output, re.M)]


def probabilities(model):
    return {(history, token): value for history, token, value in model.sequenceModel.get()}


@pytest.mark.parametrize("module", ["g2p", "makeOvModel"])
def test_version_is_the_one_of_the_package(module):
    command = [sys.executable, "-m", "sequitur_g2p." + module, "--version"]
    output = subprocess.run(command, stdout=subprocess.PIPE, encoding="utf-8", check=True).stdout
    assert output.split()[-1] == importlib.metadata.version("sequitur-g2p")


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


@pytest.mark.parametrize("devel", [False, True])
@pytest.mark.parametrize("limits", [(1, 1), (3, 3), (2, 3)])
def test_training_always_gives_a_model(g2p, lexicon, limits, devel):
    options = ["--train", lexicon, "-i", limits[0], "-I", limits[1]] + ["--devel", lexicon] * devel
    output = g2p.check(*options, "--write-model", "model")
    assert output.count("iteration: ") == limits[1]
    assert "using the model of the last iteration" in output or (devel and limits == (2, 3))
    # after three iterations the model is already useful
    if limits[1] == 3:
        evaluation = g2p.check("--model", "model", "--test", lexicon)
        assert int(re.search(r"total string errors:\s+(\d+)", evaluation)[1]) < 12


def test_no_iterations_give_no_model(g2p, lexicon):
    result = g2p("--train", lexicon, "-i", 0, "-I", 0, "--write-model", "model")
    assert result.returncode == 1
    assert os.listdir(g2p.cwd) == []


def test_unwritable_model_file_is_reported_before_training(g2p, lexicon):
    os.mkdir(g2p.path("directory"))
    names = [os.path.join("no", "such", "model"), "directory"]
    if sys.platform != "win32" and os.geteuid() != 0:
        with open(g2p.path("readonly"), "w"):
            pass
        os.chmod(g2p.path("readonly"), 0o444)
        names.append("readonly")
    before = sorted(os.listdir(g2p.cwd))
    for name in names:
        result = g2p("--train", lexicon, "--write-model", name)
        assert result.returncode == 1
        assert "cannot write the model" in result.stderr and name in result.stderr.replace("\\\\", "\\")
        assert "iteration" not in result.stdout
    assert sorted(os.listdir(g2p.cwd)) == before


def test_model_file_made_by_another_process(tmp_path, monkeypatch):
    path = tmp_path / "model"

    def exists(name, answers=iter([False, False])):
        "The other process is faster than the check."
        path.write_text("other")
        return next(answers)

    monkeypatch.setattr(modelio.os.path, "exists", exists)
    modelio.checkWritable(str(path))
    assert path.read_text() == "other"


@pytest.mark.skipif(not os.path.isdir("/dev/fd"), reason="needs /dev/fd")
def test_model_can_be_written_to_a_pipe(g2p, lexicon):
    command = [sys.executable, "-m", "g2p", "--encoding=utf-8", "--train", lexicon, "-i", "1", "-I", "3"]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    with open(g2p.path("model"), "wb") as model:
        reader = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=model)
        name = "/dev/fd/%d" % reader.stdin.fileno()
        fds = [reader.stdin.fileno()]
        subprocess.run(command + ["-n", name], check=True, cwd=g2p.cwd, env=env, pass_fds=fds, timeout=300)
        reader.communicate()
    assert "total: 23 strings" in g2p.check("--model", "model", "--test", lexicon)


@pytest.mark.parametrize("devel", [True, False])
@pytest.mark.parametrize("minIterations", [0, 1, 2])
def test_training_with_few_minimum_iterations(g2p, lexicon, devel, minIterations):
    args = ["--train", lexicon, "-I", 4, "--write-model", "model"] + ["--devel", lexicon] * devel
    result = g2p(*args, "-i", minIterations)
    assert result.returncode == 0, result.stderr
    assert "RuntimeWarning" not in result.stderr
    assert "nan" not in result.stdout
    # the likelihood still grows a lot
    assert "iteration: 3" in result.stdout
    assert "iteration converged" not in result.stdout


@pytest.mark.parametrize("withDevel", [False, True])
def test_continuous_test_does_not_change_the_model(g2p, lexicon, entries, withDevel):
    "Letters that occur only in the test sample must not get into the training."
    with open(g2p.path("test.txt"), "w", encoding="utf-8") as f:
        f.write("%s\t%s\n0123\ta b\n" % entries[0])
    options = ["--train", lexicon, "--test", "test.txt", "-i", 1, "-I", 4]
    if withDevel:
        with open(lexicon, encoding="utf-8") as f:
            sample = f.read()
        with open(g2p.path("devel.txt"), "w", encoding="utf-8") as f:
            f.write(sample + "789\ta b\n")
        options += ["--devel", "devel.txt"]
    plain = g2p.check(*options, "--write-model", "plain")
    observed = g2p.check(*options, "--write-model", "observed", "--continuous-test")
    assert len(re.findall("^ER test: ", observed, re.M)) == 4

    assert logLikelihoods(observed) == pytest.approx(logLikelihoods(plain), rel=1e-12)
    plain, observed = modelio.loadModel(g2p.path("plain")), modelio.loadModel(g2p.path("observed"))
    assert observed.sequitur.leftInventory.list == plain.sequitur.leftInventory.list
    assert observed.sequitur.symbols() == plain.sequitur.symbols()
    assert observed.sequenceModel.size() == plain.sequenceModel.size()


def test_devel_portion_is_reproducible(g2p, lexicon, monkeypatch):
    options = ["--train", lexicon, "--devel", "20%", "-i", 1, "-I", 3]
    outputs = []
    for hashSeed in "123":
        monkeypatch.setenv("PYTHONHASHSEED", hashSeed)
        outputs.append(g2p.check(*options))
    assert "seed 1\n" in outputs[0]
    # Sums can differ in the last digit, as their order depends on memory addresses.
    expected = logLikelihoods(outputs[0])
    assert expected
    for output in outputs[1:]:
        assert logLikelihoods(output) == pytest.approx(expected, rel=1e-9)
    other = g2p.check(*options, "--seed", 2)
    assert "seed 2\n" in other
    assert "training sample: 18 + 5 devel" in other
    assert logLikelihoods(other) != pytest.approx(expected, rel=1e-9)


def test_devel_portion_of_phonemes_is_reproducible(g2p, monkeypatch):
    "The words are read in random order.  Some have the same left side."
    left = right = ""
    for word in map("".join, itertools.product("abcd", repeat=3)):
        a, b, c = [letter * 2 for letter in word]
        left += " ".join([word, a, b]) + "\n"
        right += " ".join([word, a, b, c]) + "\n"
    for name, content in ("left", left), ("right", right):
        with open(g2p.path(name), "w", encoding="utf-8") as f:
            f.write(content)
    models = []
    for hashSeed in "123":
        monkeypatch.setenv("PYTHONHASHSEED", hashSeed)
        output = g2p.check(
            "-P", "--train", "left:right", "--devel", "20%", "-i", 1, "-I", 3, "--write-model", "model"
        )
        assert "training sample: 48 + 16 devel" in output
        models.append(modelio.loadModel(g2p.path("model")))
    expected = models[0]
    for model in models[1:]:
        assert model.sequitur.symbols() == expected.sequitur.symbols()
        assert probabilities(model) == pytest.approx(probabilities(expected), rel=1e-9)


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


@pytest.mark.skipif(not os.path.exists("/dev/stdin"), reason="needs /dev/stdin")
def test_samples_from_a_pipe(g2p, model, lexicon):
    "Files must not be opened twice.  The beginning was lost then."
    entries = "".join("%s a b c d\n" % word for word in map("".join, itertools.product("xyz", repeat=8)))
    output = g2p.check("--train", "/dev/stdin", "-i", 0, "-I", 2, input=entries)
    assert "training sample: 6561 + 0 devel" in output

    with open(lexicon, encoding="utf-8") as f:
        sample = f.read()
    options = ["--train", lexicon, "--test", "/dev/stdin", "--continuous-test", "-i", 0, "-I", 2]
    output = g2p.check(*options, input=sample)
    assert "ER test:" in output
    assert "total: 23 strings" in output


def test_same_input_for_two_options(g2p, lexicon):
    commands = [("--train", "-", "--devel", "-"), ("-P", "--fake", "-:-")]
    if os.path.exists("/dev/stdin"):
        commands += [("--train", "-", "--test", "/dev/stdin"), ("--train", "/dev/stdin", "--test", "/dev/fd/0")]
    for options in commands:
        result = g2p(*options, input="a a\n")
        assert result.returncode == 2
        assert "more than once" in result.stderr
    # an ordinary file, and an option that has no effect
    assert "total: 23 strings" in g2p.check("--fake", lexicon, "--test", lexicon)
    assert "total: 23 strings" in g2p.check("--fake", "-", "--devel", "-", "--test", lexicon, input="a a\n")


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/dev/stdin starts again only on Linux")
def test_redirected_file_can_be_read_twice(g2p, lexicon):
    for names in [("-", "/dev/stdin"), ("/dev/stdin", "/dev/stdin")]:
        with open(lexicon, "rb") as f:
            command = [sys.executable, "-m", "g2p", "--encoding=utf-8", "--fake", names[0], "--test", names[1]]
            env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
            result = subprocess.run(command, cwd=g2p.cwd, env=env, stdin=f, stdout=subprocess.PIPE, timeout=300)
        assert b"total: 23 strings" in result.stdout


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


def test_phoneme_to_phoneme(g2p):
    left = "one a b\ntwo b a\ntwo b b\nthree a\nthree b\nthree a a\nleft a\n"
    right = "right x\nthree y\nthree x\ntwo y x\none x y\none x x\n"
    for name, content in (("a.lex", left), ("b.lex", right)):
        with open(g2p.path(name), "w", encoding="utf-8") as f:
            f.write(content)
    files = "a.lex:b.lex"
    result = g2p("-P", "--train", files, "--devel", files, "--test", files, "-i", 1, "-I", 2)
    assert result.returncode == 0, result.stderr
    assert "training sample: 6 + 6 devel" in result.stdout
    assert "total: 5 strings" in result.stdout
    for message in ("ignored 2 words", "ignored 1 pronunciations"):
        assert result.stderr.count("a.lex:b.lex: " + message) == 3


def test_missing_arguments(g2p):
    result = g2p()
    assert result.returncode == 1
    assert "--help" in result.stdout
