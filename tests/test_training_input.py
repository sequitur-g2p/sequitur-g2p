"Tests of the messages about options and samples that cannot be used for training."

import io

import pytest

from sequitur_g2p.g2p import loadG2PSample
from sequitur_g2p.modelio import saveCheckpoint
from sequitur_g2p.sequitur import ModelTemplate, Sequitur


def checkError(result, *messages):
    assert result.returncode == 1
    assert "Traceback" not in result.stdout + result.stderr
    assert result.stderr.startswith("error: ")
    for message in messages:
        assert message in result.stderr


@pytest.mark.parametrize("option", ["--ramp-up", "--wipe-out"])
def test_training_needs_a_model(g2p, lexicon, option):
    result = g2p("--train", lexicon, option, "--write-model", "new")
    checkError(result, option, "--model")
    assert "training sample" not in result.stdout


def test_ramp_up_needs_a_model(g2p):
    checkError(g2p("--ramp-up", "--write-model", "new"), "--ramp-up", "--model")


@pytest.mark.parametrize("option", ["--ramp-up", "--wipe-out"])
def test_options_with_a_model(g2p, lexicon, model, option):
    g2p.check("--model", model, option, "--word", "ab")
    g2p.check("--model", model, option, "--train", lexicon, "-i", 1, "-I", 2)


@pytest.mark.parametrize("option", ["--ramp-up", "--wipe-out"])
def test_options_with_a_checkpoint(g2p, lexicon, option):
    template = ModelTemplate(Sequitur())
    template.maxIterations = 1
    sample = template.sequitur.compileSample(loadG2PSample(lexicon, "utf-8"))
    context = template.makeContext(sample, sample[:5])
    context.log = io.StringIO()
    template.run(context)
    context.log = None
    context.iteration = 0
    context.isConverged = True
    template.checkpointFile = g2p.path("cp%d")
    saveCheckpoint((template, context), g2p.path("cp0"))
    g2p.check("--resume-from-checkpoint", "cp0", option, "--train", lexicon, "-i", 1, "-I", 2)


def test_wipe_out_has_no_effect_without_training(g2p):
    checkError(g2p("--wipe-out", "--word", "ab"), "there is no model")
