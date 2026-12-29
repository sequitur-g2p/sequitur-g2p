"Models and programs written for earlier releases must keep working."

import importlib

import pytest


def test_released_model_can_be_used(g2p, released_model, entries, expected):
    words = "".join(word + "\n" for word, phonemes in entries)
    assert g2p.check("--model", released_model, "--apply", "-", input=words) == expected


def test_released_model_can_be_ramped_up(g2p, released_model, lexicon):
    g2p.check(
        "--model", released_model, "--ramp-up", "--train", lexicon, "--devel", lexicon,
        "-i", 1, "-I", 2, "--write-model", "model-2",
    )  # fmt: skip
    g2p.check("--model", "model-2", "--apply", "-", input="")


@pytest.mark.parametrize(
    "name",
    "Evaluation Minimization SequenceModel SequiturTool g2p misc sequitur sequitur_ symbols tool".split(),
)
@pytest.mark.filterwarnings("ignore::DeprecationWarning")
def test_public_modules(name):
    importlib.import_module(name)
