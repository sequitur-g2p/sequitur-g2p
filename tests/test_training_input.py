"Tests of the messages about options and samples that cannot be used for training."

import io

import pytest

from sequitur_g2p.g2p import loadG2PSample
from sequitur_g2p.modelio import saveCheckpoint
from sequitur_g2p.sequitur import EstimationGraphBuilder, ModelTemplate, Sequitur
from sequitur_g2p.SequiturTool import MAXIMUM_MULTIGRAM_LENGTH, parseSizeConstraints
from sequitur_g2p.tool import UsageError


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


@pytest.mark.parametrize("text", ["0,1,0,1", " 0, 2, 0, 1 ", "1,1,0,8", "0,0,1,1", "2,8,3,3"])
def test_size_ranges(text):
    template = ModelTemplate(None)
    template.setLengthConstraints(*map(int, text.split(",")))
    assert parseSizeConstraints(text) == template.sizeTemplates


def test_size_list():
    assert parseSizeConstraints(" [1:1, 0:1,8:0,1:1] ") == [(1, 1), (0, 1), (8, 0), (1, 1)]


FORM = "l1,l2,r1,r2 or a list like [1:1,0:1]"
LIMITS = "from 0 to 8, and l1 <= l2 and r1 <= r2"
EMPTY = "without any symbols"

WRONG_SIZES = [
    ("0,2,0", FORM),
    ("0,1,0,1,0", FORM),
    ("a,b,c,d", FORM),
    (" ", FORM),
    ("[]", FORM),
    ("[1:1", FORM),
    ("[1:1,]", FORM),
    ("[1,1]", FORM),
    ("[1:1:1]", FORM),
    ("2,1,0,1", LIMITS),
    ("0,1,2,1", LIMITS),
    ("-1,1,0,1", LIMITS),
    ("0,9,0,1", LIMITS),
    ("0,1,0,999999999", LIMITS),
    ("[1:1,0:9]", "from 0 to 8, not"),
    ("[1:-1]", "from 0 to 8, not"),
    ("0,0,0,0", EMPTY),
    ("[1:1,0:0]", EMPTY),
]


@pytest.mark.parametrize("text, message", WRONG_SIZES)
def test_wrong_sizes(text, message):
    with pytest.raises(UsageError) as info:
        parseSizeConstraints(text)
    assert message in str(info.value)
    assert repr(text) in str(info.value)


def test_maximum_size_is_that_of_the_extension():
    builder = EstimationGraphBuilder()
    n = MAXIMUM_MULTIGRAM_LENGTH
    builder.setSizeTemplates([(n, 0), (0, n)])
    for size in (n + 1, 0), (0, n + 1):
        with pytest.raises(RuntimeError):
            builder.setSizeTemplates([size])


@pytest.mark.parametrize("text", ["0,2,0", "2,1,0,1", "0,9,0,1", "a,b,c,d", "0,0,0,0", "[0:0]"])
def test_wrong_sizes_are_found_before_the_training(g2p, lexicon, text):
    result = g2p("--train", lexicon, "--size-constraints", text, "--write-model", "new")
    checkError(result, "--size-constraints")
    assert "training sample" not in result.stdout


def test_sizes_have_no_effect_without_training(g2p, model):
    g2p.check("--model", model, "--size-constraints", "0,2,0", "--word", "ab")


def test_ranges_and_list_give_the_same_model(g2p, lexicon):
    outputs = [
        g2p.check("--train", lexicon, "-i", 1, "-I", 2, "--size-constraints", text, "--word", "ab")
        for text in ("0,1,0,1", "[0:1,1:0,1:1]")
    ]
    sizes = [[line for line in output.splitlines() if "model size" in line] for output in outputs]
    assert sizes[0] and sizes[0] == sizes[1]
