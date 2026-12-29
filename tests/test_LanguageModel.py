"""
Counting n-grams and building language models.  The reference output comes
from the original version for Python 2, see data/lm/README.
"""

import ast
import gzip
import os
import subprocess
import sys

import pytest

from sequitur_g2p.IterMap import innerJoin, leftJoin
from sequitur_g2p.LanguageModel import (
    AbsoluteDiscounting,
    LanguageModelBuilder,
    Lm,
    contract,
    loadCounts,
    store,
    ungroup,
)
from sequitur_g2p.mGramCounts import (
    BiHeapMultifileStorage,
    DictStorage,
    ListStorage,
    SimpleMultifileStorage,
    loadVocabulary,
    mGramsChainCount,
)

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "lm")


def data(name):
    return os.path.join(DATA, name + ".gz")


def read(path):
    if str(path).endswith(".gz"):
        with gzip.open(str(path), "rt", encoding="utf-8") as f:
            return f.read()
    with open(str(path), encoding="utf-8") as f:
        return f.read()


def assertSameModel(actual, expected):
    "The comment at the top differs, and numbers may differ in the last digit."

    def fields(text):
        text = text[text.index("\\data\\") :]
        return [line.split("\t") for line in text.splitlines()]

    def same(a, e):
        try:
            return float(a) == pytest.approx(float(e), rel=1e-4, abs=2e-6)
        except ValueError:
            return a == e

    actual, expected = fields(actual), fields(expected)
    assert len(actual) == len(expected)
    for a, e in zip(actual, expected):
        assert len(a) == len(e) and all(map(same, a, e)), (a, e)


@pytest.fixture
def run(tmp_path):
    def run(module, *args):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        result = subprocess.run(
            [sys.executable, "-m", "sequitur_g2p." + module] + [str(a) for a in args],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", cwd=str(tmp_path), env=env, timeout=300,
        )  # fmt: skip
        assert result.returncode == 0, result.stderr
        return result.stdout

    return run


@pytest.fixture
def lm_input(tmp_path):
    "uncompressed, because LanguageModel writes a file next to the counts"
    for name in ["mapped.counts", "vocabulary.txt", "raw.coc"]:
        (tmp_path / name).write_text(read(data(name)), encoding="utf-8")
    return ["--read=mapped.counts", "--vocabulary=vocabulary.txt", "--counts-of-counts=raw.coc"]


# ---------------------------------------------------------------------------
@pytest.mark.parametrize("storage", ["smf", "bhmf", "list", "dict"])
def test_count_ngrams(run, tmp_path, storage):
    common = ["--text", data("corpus.txt"), "--order=3", "--storage-class", storage]
    run("mGramCounts", *common, "--write=raw.gz", "--counts-of-counts=coc")
    assert read(tmp_path / "raw.gz") == read(data("raw.counts"))
    assert ast.literal_eval(read(tmp_path / "coc")) == ast.literal_eval(read(data("raw.coc")))

    run("mGramCounts", *common, "--vocabulary", data("vocabulary.txt"), "--write=mapped")
    assert read(tmp_path / "mapped") == read(data("mapped.counts"))


@pytest.mark.parametrize("StorageClass", [SimpleMultifileStorage, BiHeapMultifileStorage])
def test_limited_memory(StorageClass):
    sentences = [line.split() for line in read(data("corpus.txt")).splitlines()]
    counts, expected = StorageClass(), DictStorage()
    counts.setMemoryLimit(100)
    counts.addIter(mGramsChainCount(sentences, 2))
    expected.addIter(mGramsChainCount(sentences, 2))
    assert list(counts.iter(sorted=True, consolidated=True)) == list(expected.iter(sorted=True))
    assert len(counts.files) > 1


def test_list_storage_can_be_read_twice():
    counts = ListStorage()
    counts.addIter([(((), "a"), 1), (((), "a"), 2)])
    for i in range(2):
        assert list(counts.iter(sorted=True, consolidated=True)) == [(((), "a"), 3)]


# ---------------------------------------------------------------------------
@pytest.mark.parametrize("order", [1, 3])
def test_arpa(run, lm_input, tmp_path, order):
    run("LanguageModel", *lm_input, "--order", order, "--lm=lm.gz")
    assertSameModel(read(tmp_path / "lm.gz"), read(data("lm%d.arpa" % order)))


def test_estar(run, lm_input, tmp_path):
    run("LanguageModel", *lm_input, "--order=3", "--lm-format=estar", "--lm=lm.txt")
    parts = [read(tmp_path / ("lm.estar-%s.txt" % part)) for part in ["1", "1bo", "2", "2bo", "3"]]
    assertSameModel("".join(parts), read(data("lm3.estar")))


def test_changed_input_is_noticed(run, lm_input, tmp_path):
    run("LanguageModel", *lm_input, "--order=3", "--lm=first")
    counts = tmp_path / "mapped.counts"
    binary = tmp_path / "mapped.counts.bin"
    assert binary.exists()
    os.utime(str(binary), (2000, 2000))
    os.utime(str(tmp_path / "vocabulary.txt"), (1000, 1000))
    os.utime(str(counts), (1000, 1000))
    run("LanguageModel", *lm_input, "--order=3", "--lm=second")
    assert binary.stat().st_mtime == 2000
    assert read(tmp_path / "second") == read(tmp_path / "first")

    counts.write_text(counts.read_text(encoding="utf-8").replace("\t1\n", "\t2\n"), encoding="utf-8")
    run("LanguageModel", *lm_input, "--order=3", "--lm=third")
    assert read(tmp_path / "third") != read(tmp_path / "first")


def test_counts_of_counts_are_optional(run, lm_input):
    assert "building order 2" in run("LanguageModel", *lm_input[:2], "--order=3", "--lm=lm")


def test_probabilities_sum_to_one():
    vocabulary = loadVocabulary(data("vocabulary.txt"))
    counts = loadCounts(data("mapped.counts"), vocabulary)
    assert list(contract(ungroup(counts))) == list(counts)

    builder = LanguageModelBuilder()
    builder.setDiscountTypes([AbsoluteDiscounting])
    builder.setVocabulary(vocabulary)
    builder.setHighestOrder(2)
    builder.estimateDiscounts(ast.literal_eval(read(data("raw.coc"))))
    lm = builder.build(store(counts), Lm(2))
    histories = [h for h in lm.nodes if len(h) == 2][:20] + [(), (vocabulary.index("zebra"),)]
    assert len(histories) == 22
    for history in histories:
        assert sum(lm(history, w) for w in builder.predictedWords) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
def test_joins():
    a, b = [(1, "a"), (3, "b"), (5, "c"), (7, "d")], [(0, "x"), (3, "y"), (5, "z")]
    assert list(leftJoin(a, b)) == [(1, "a", None), (3, "b", "y"), (5, "c", "z"), (7, "d", None)]
    assert list(innerJoin(a, b)) == [(3, "b", "y"), (5, "c", "z")]
    assert list(leftJoin(a, [])) == [(k, v, None) for k, v in a]
