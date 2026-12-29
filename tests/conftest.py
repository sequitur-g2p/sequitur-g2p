"""
The tests run against the installed package, not against the source tree:

    pip install . && pytest

Call `pytest`, not `python -m pytest`: the latter puts the current directory
on the module search path, and the sources there have no compiled extension.
"""

import importlib.util
import os
import subprocess
import sys

import pytest

TESTS = os.path.dirname(os.path.abspath(__file__))

# The pytest command puts its own directory on the module search path. The
# script g2p.py is installed there as well and would hide the module g2p.
SCRIPTS = os.path.dirname(os.path.abspath(sys.argv[0]))
sys.path[:] = [p for p in sys.path if not p or os.path.abspath(p) != SCRIPTS]

# These need the SparseVector module, which is not part of the package.
collect_ignore = []
if importlib.util.find_spec("SparseVector") is None:
    collect_ignore += ["test_LanguageModel.py", "test_SparseVector.py"]


class G2P:
    "Runs the command line tool in an empty working directory."

    def __init__(self, cwd):
        self.cwd = str(cwd)

    def __call__(self, *args, **kwargs):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["PYTHONIOENCODING"] = "utf-8"
        result = subprocess.run(
            [sys.executable, "-m", "g2p", "--encoding=utf-8"] + [str(a) for a in args],
            input=kwargs.pop("input", ""),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            cwd=self.cwd,
            env=env,
            timeout=300,
        )
        assert not kwargs
        return result

    def check(self, *args, **kwargs):
        "Run and require success. Failed iterations do not affect the exit status."
        result = self(*args, **kwargs)
        assert result.returncode == 0, result.stderr
        assert "iteration failed" not in result.stdout, result.stdout + result.stderr
        return result.stdout

    def path(self, name):
        return os.path.join(self.cwd, name)


@pytest.fixture
def g2p(tmp_path):
    return G2P(tmp_path)


@pytest.fixture(scope="session")
def lexicon():
    return os.path.join(TESTS, "001", "lexicon.txt")


@pytest.fixture(scope="session")
def entries(lexicon):
    "list of (word, phonemes)"
    with open(lexicon, encoding="utf-8") as f:
        return [tuple(line.split(None, 1)) for line in f.read().splitlines()]


@pytest.fixture(scope="session")
def released_model():
    "Trained on 001/lexicon.txt with 1.0.1668.30 from PyPI. Do not regenerate."
    return os.path.join(TESTS, "data", "model-1.0.1668.30")


@pytest.fixture(scope="session")
def expected():
    "what 1.0.1668.30 outputs for all words of 001/lexicon.txt with that model"
    with open(os.path.join(TESTS, "data", "expected.txt"), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="session")
def model(tmp_path_factory, lexicon):
    "a freshly trained unigram model"
    g2p = G2P(tmp_path_factory.mktemp("model"))
    g2p.check("--train", lexicon, "-i", 2, "-I", 5, "--write-model", "model")
    return g2p.path("model")
