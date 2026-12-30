"""
Damaged or malicious input must be rejected, and long-running processes must
not lose memory.
"""

import os
import subprocess
import sys

import pytest

from sequitur_g2p import modelio, sequitur, sequitur_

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


# ---------------------------------------------------------------------------
# memory


MEMORY_PROLOGUE = """
import resource, sys
from sequitur_g2p import modelio, sequitur_

def usage():
    "peak memory in megabytes"
    if sys.platform == "linux":
        # ru_maxrss would include the peak of the parent process
        with open("/proc/self/status") as f:
            return [int(line.split()[1]) for line in f if line.startswith("VmHWM")][0] / 2.0**10
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (2.0**20 if sys.platform == "darwin" else 2.0**10)

model = modelio.loadModel(sys.argv[1])
translator = sequitur_.Translator()
translator.setMultigramInventory(model.sequitur.inventory)
translator.setSequenceModel(model.sequenceModel)

def attempt(function, *args):
    try:
        function(*args)
    except (RuntimeError, TypeError):
        pass

def growth(action, warmUp, n):
    for i in range(warmUp): action()
    before = usage()
    for i in range(n): action()
    print(usage() - before)
"""

LEAKS = {
    "failed variants": """
growth(lambda: attempt(translator.nBestInit, [1, 9999]), 1000, 100000)
""",
}


@pytest.mark.skipif(sys.platform == "win32", reason="needs the resource module")
@pytest.mark.parametrize("name", sorted(LEAKS))
def test_memory_does_not_grow(released_model, name, tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", MEMORY_PROLOGUE + LEAKS[name], released_model],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        cwd=str(tmp_path),
        timeout=300,
    )
    assert result.returncode == 0, result.stderr
    assert float(result.stdout) < 15
