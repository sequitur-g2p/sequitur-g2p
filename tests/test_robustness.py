"""
Damaged or malicious input must be rejected, and long-running processes must
not lose memory.
"""

import os

import pytest

from sequitur_g2p import modelio, sequitur

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture
def loaded(released_model):
    return modelio.loadModel(released_model)


# ---------------------------------------------------------------------------
# search


def bestVariants(model, word, n=10):
    "list of (log likelihood, phonemes)"
    translator = sequitur.Translator(model)
    context = translator.nBestInit(word)
    result = []
    for i in range(n):
        logLik, phonemes = translator.nBestNext(context)
        result.append((logLik, " ".join(phonemes)))
    return result


def test_variants_are_the_same_as_before(loaded, entries):
    "data/variants.txt was written by the old code (686066c). Do not regenerate."
    expected = {}
    with open(os.path.join(HERE, "data", "variants.txt"), encoding="utf-8") as f:
        for line in f:
            word, logLik, phonemes = line.rstrip("\n").split("\t")
            expected.setdefault(word, []).append((float(logLik), phonemes))
    assert set(expected) == {word for word, phonemes in entries}
    for word in expected:
        actual = bestVariants(loaded, word)
        scores = [logLik for logLik, phonemes in expected[word]]
        assert [logLik for logLik, phonemes in actual] == pytest.approx(scores)
        # The order of equally good variants depends on the C++ library, and so
        # does the choice among those that tie for the last place.
        last = scores[-1] + 1e-4
        assert sorted(p for l, p in actual if l > last) == sorted(p for l, p in expected[word] if l > last)
