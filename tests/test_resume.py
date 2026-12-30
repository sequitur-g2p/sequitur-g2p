"Tests of --resume-from-checkpoint together with other options."

import io
import optparse
import pickle
import subprocess
import sys

import pytest

from sequitur_g2p import SequiturTool, modelio

# makes a checkpoint after each iteration
SCRIPT = """
import itertools, sys
from sequitur_g2p import g2p, misc
misc.cputime = itertools.count(0, 10**6).__next__
sys.exit(g2p.cli())
"""


def train(g2p, *args):
    args = ["--encoding=utf-8", "--checkpoint"] + [str(a) for a in args]
    subprocess.run([sys.executable, "-c", SCRIPT] + args, check=True, cwd=g2p.cwd, stdout=subprocess.DEVNULL)


def contents(g2p, name):
    "(history, token) -> probability"
    return {(h, t): p for h, t, p in modelio.loadModel(g2p.path(name)).sequenceModel.get()}


def nIterations(log):
    return log.count("iteration: ")


def test_repeated_command_does_not_train_again(g2p, lexicon):
    options = ["--train", lexicon, "--devel", "20%", "-i", 3, "-I", 4, "--self-test"]
    train(g2p, *options, "--write-model", "model")
    log = g2p.check(*options, "--write-model", "resumed", "--resume-from-checkpoint", "model-cp1")
    assert nIterations(log) == 2  # numbers 2 and 3
    assert "not training" in log
    assert contents(g2p, "resumed") == pytest.approx(contents(g2p, "model"))
    # --self-test uses the held-out words
    assert "devel sample: 20%" in log
    assert "warning: the devel sample" in log
    assert "string errors" in log


def test_repeated_ramp_up_command(g2p, lexicon, model):
    options = ["--model", model, "--ramp-up", "--train", lexicon, "-i", 1, "-I", 4]
    train(g2p, *options, "--write-model", "model")
    log = g2p.check(*options, "--write-model", "resumed", "--resume-from-checkpoint", "model-cp1")
    assert nIterations(log) == 2
    assert "not training" in log
    assert contents(g2p, "resumed") == pytest.approx(contents(g2p, "model"))


def test_ramp_up_of_the_resumed_model(g2p, lexicon):
    options = ["--train", lexicon, "-i", 1, "-I", 4]
    train(g2p, *options, "--write-model", "model")
    g2p.check("--model", "model", "--ramp-up", *options, "--write-model", "expected")
    log = g2p.check(*options, "--ramp-up", "--write-model", "resumed", "--resume-from-checkpoint", "model-cp1")
    assert nIterations(log) == 2 + 4
    assert "not training" not in log
    assert contents(g2p, "resumed") == pytest.approx(contents(g2p, "expected"))


def test_wiping_out_the_resumed_model(g2p, lexicon):
    options = ["--train", lexicon, "-i", 1, "-I", 4]
    train(g2p, *options, "--write-model", "model")
    g2p.check("--model", "model", "--wipe-out", *options, "--write-model", "expected")
    log = g2p.check(*options, "--wipe-out", "--write-model", "resumed", "--resume-from-checkpoint", "model-cp1")
    assert nIterations(log) == 2 + 4
    assert contents(g2p, "resumed") == pytest.approx(contents(g2p, "expected"))
    # the original command had a model, too
    log = g2p.check(*options, "--wipe-out", "--model", "model", "--resume-from-checkpoint", "model-cp1")
    assert nIterations(log) == 2


def test_options_of_a_program_without_model_option(g2p, lexicon):
    train(g2p, "--train", lexicon, "-i", 1, "-I", 3, "--write-model", "model")
    parser = optparse.OptionParser()
    SequiturTool.addTrainOptions(parser)
    for more in [], ["--train", lexicon]:
        options, _ = parser.parse_args(["--resume-from-checkpoint", g2p.path("model-cp0")] + more)
        del options.modelFile
        assert SequiturTool.procureModel(options, None, io.StringIO())


def test_ramp_up_without_training(g2p, lexicon, model):
    train(g2p, "--train", lexicon, "-i", 1, "-I", 4, "--write-model", "model")
    g2p.check("--model", "model", "--ramp-up", "--write-model", "expected")
    options = ["--resume-from-checkpoint", "model-cp1", "--ramp-up", "--write-model", "resumed"]
    for more in [], ["--model", model]:
        g2p.check(*options, *more)
        assert contents(g2p, "resumed") == pytest.approx(contents(g2p, "expected"))


def test_model_instead_of_checkpoint(g2p, model, released_model):
    for fname in (model, released_model):
        result = g2p("--resume-from-checkpoint", fname, "--word", "a")
        assert result.returncode == 1
        assert "error: " in result.stderr and "it is a model, not a checkpoint" in result.stderr
        assert "Traceback" not in result.stderr


def test_checkpoint_instead_of_model(g2p, lexicon):
    train(g2p, "--train", lexicon, "-i", 1, "-I", 2, "--write-model", "model")
    result = g2p("--model", "model-cp0", "--word", "a")
    assert result.returncode == 1
    assert "error: " in result.stderr and "it is a checkpoint, not a model" in result.stderr
    assert "Traceback" not in result.stderr


def test_other_bad_files(tmp_path):
    (tmp_path / "text").write_text("no pickle")
    for load in (modelio.loadModel, modelio.loadCheckpoint):
        with pytest.raises(pickle.UnpicklingError) as info:
            load(str(tmp_path / "text"))
        assert not isinstance(info.value, modelio.WrongKindOfFile)
