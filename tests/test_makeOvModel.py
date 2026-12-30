"End-to-end tests of makeOvModel and of XML lexicons."

import gzip
import os
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

import pytest

from sequitur_g2p.g2p import loadBlissLexicon, loadG2PSample
from sequitur_g2p.IterMap import consolidate, mergeSort
from sequitur_g2p.mGramCounts import ClosedVocablary, DictStorage, SimpleMultifileStorage, TextStorage

LEXICON = """<?xml version="1.0" encoding="%s"?>
<lexicon>
  <lemma special="silence"><orth>[SILENCE]</orth><phon/></lemma>
  <lemma><orth>роз</orth><phon>р о з</phon></lemma>
  <lemma><orth>и</orth><phon>и</phon></lemma>
</lexicon>
"""
# "ты" is in the g2p training data, but not in the lexicon
TEXT = "роз и роз\n\nроз ты\n"


@pytest.fixture
def run(tmp_path, released_model):
    (tmp_path / "lexicon.xml").write_text(LEXICON % "utf-8", encoding="utf-8")
    (tmp_path / "text").write_text(TEXT, encoding="utf-8")

    def run(*args, **kwargs):
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        env.pop("PYTHONPATH", None)
        command = [sys.executable, "-m", "sequitur_g2p.makeOvModel"]
        if kwargs.get("defaults", True):
            command += ["--lexicon", "lexicon.xml", "--text", "text", "--g2p", released_model]
        kwargs.pop("defaults", None)
        return subprocess.run(
            command + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", cwd=str(tmp_path), env=env, timeout=300, **kwargs
        )  # fmt: skip

    return run


def readCounts(path):
    rows = [line.split("\t") for line in path.read_text(encoding="utf-8").splitlines()]
    return {tuple(gram.split()): int(count) for gram, count in rows}


def test_flat_hybrid_model(run, tmp_path):
    result = run(
        "--model-type=flat-hybrid", "--order=2", "--write-lexicon=out.xml", "--write-tokens=tokens",
        "--write-counts=counts", "--write-events=events", "--write-fragments=fragments", "--write-lm-text=lm",
    )  # fmt: skip
    assert result.returncode == 0, result.stderr

    word, fragments = (tmp_path / "fragments").read_text(encoding="utf-8").split("\t")
    fragments = fragments.split()
    assert word.strip() == "ты"
    assert fragments and all(f.startswith("*") and f.endswith("*") for f in fragments)

    assert (tmp_path / "lm").read_text(encoding="utf-8").splitlines() == ["роз и роз", "", "роз " + " ".join(fragments)]

    tokens = (tmp_path / "tokens").read_text(encoding="utf-8").split()
    assert tokens == sorted(tokens)
    assert {"<s>", "</s>", "[UNKNOWN]", "роз", "и"} | set(fragments) <= set(tokens)

    expected = {("<s>",): 2, ("<s>", "роз"): 2, ("роз", "и"): 1, ("и", "роз"): 1, ("роз", "</s>"): 1}
    path = ["роз"] + fragments + ["</s>"]
    for bigram in zip(path, path[1:]):
        expected[bigram] = expected.get(bigram, 0) + 1
    assert readCounts(tmp_path / "counts") == expected
    events = (tmp_path / "events").read_text(encoding="utf-8").splitlines()
    assert len(events) == sum(expected.values())

    # the extended lexicon is a valid lexicon and has an entry for every fragment
    extended = ElementTree.parse(str(tmp_path / "out.xml"))
    assert set(fragments) <= {tok.text for tok in extended.iter("tok")}
    assert ("роз", ("р", "о", "з")) in loadBlissLexicon(str(tmp_path / "out.xml"))


@pytest.mark.parametrize("model_type", ["flat-hybrid", "fragments"])
@pytest.mark.parametrize("range_type", ["fragments", "words"])
def test_counts_match_events(run, tmp_path, model_type, range_type):
    result = run(
        "--model-type", model_type, "--range-type", range_type, "--write-counts=counts", "--write-events=events"
    )
    assert result.returncode == 0, result.stderr
    events = (tmp_path / "events").read_text(encoding="utf-8").splitlines()
    assert events
    assert sum(readCounts(tmp_path / "counts").values()) == len(events)


@pytest.mark.parametrize("range_type", ["fragments", "words"])
def test_same_counts_as_original_version(run, tmp_path, range_type):
    data = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "lm")
    result = run(
        "--lexicon", os.path.join(data, "ov-lexicon.xml"), "--text", os.path.join(data, "ov-text.gz"),
        "--g2p", os.path.join(data, "ov-model"), "--model-type=flat-hybrid", "--range-type", range_type,
        "--write-counts=counts",
        defaults=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    with gzip.open(os.path.join(data, "flat-hybrid-%s.counts.gz" % range_type), "rt", encoding="utf-8") as f:
        assert (tmp_path / "counts").read_text(encoding="utf-8") == f.read()


def test_phoneme_model_needs_no_g2p_model(run, tmp_path):
    result = run(
        "--lexicon=lexicon.xml", "--text=text", "--model-type=phonemes", "--order=1",
        "--write-lexicon=out.xml", "--write-tokens=tokens", "--write-counts=counts",
        defaults=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "tokens").read_text(encoding="utf-8").split() == ["#1", "з", "и", "о", "р"]
    assert readCounts(tmp_path / "counts")[("#1",)] == 4
    toks = [t.text for t in ElementTree.parse(str(tmp_path / "out.xml")).iter("tok")]
    assert toks == ["р", "о", "з", "#1", "и", "#1"]


def test_subliminal_lexicon(run, tmp_path):
    entries = "".join(
        "<lemma><orth>%s</orth><phon>%s</phon></lemma>" % entry for entry in [("ты", "т ы"), ("zz", "q")]
    )
    (tmp_path / "sub.xml").write_text("<lexicon>%s</lexicon>" % entries, encoding="utf-8")
    result = run("--subliminal-lexicon=sub.xml", "--write-fragments=fragments")
    assert result.returncode == 0, result.stderr
    assert 'failed to segment "zz" /q/' in result.stdout
    assert (tmp_path / "fragments").read_text(encoding="utf-8").startswith("ты")


def test_output_to_stdout_and_gzip(run, tmp_path):
    result = run("--write-tokens=-", "--write-lm-text=lm.gz")
    assert result.returncode == 0, result.stderr
    assert "[UNKNOWN]" in result.stdout
    with gzip.open(str(tmp_path / "lm.gz"), "rt", encoding="utf-8") as f:
        assert f.readline() == "роз и роз\n"


@pytest.mark.parametrize(
    "args, message",
    [
        ([], "--lexicon is required"),
        (["--lexicon=l", "--write-lm-text=x"], "--write-lm-text requires --text"),
        (["--lexicon=l", "--text=t", "--write-lm-text=x"], "--write-lm-text requires --g2p"),
        (["--lexicon=l", "--text=t", "--write-counts=x"], "--write-counts requires --model-type"),
        (["--lexicon=l", "--range-type=word"], "unknown --range-type: word"),
        (["--lexicon=l", "--model-type=x"], "unknown --model-type: x"),
        (["--lexicon=l", "--subliminal-g2p=x"], "not implemented"),
    ],
)
def test_unusable_options_are_reported(run, args, message):
    result = run(*args, defaults=False)
    assert result.returncode == 2
    assert message in result.stderr


# ---------------------------------------------------------------------------
@pytest.mark.parametrize("declared, codec", [("utf-8", "utf-8"), ("koi8-r", "koi8-r"), ("utf-8", "utf-8-sig")])
def test_xml_lexicon_uses_its_own_encoding(tmp_path, declared, codec):
    path = tmp_path / "lexicon.xml"
    path.write_bytes((LEXICON % declared).encode(codec))
    # the encoding given by the user is for plain text files
    sample = loadG2PSample(str(path), "iso-8859-15")
    assert sample == [(("и",), ("и",)), (("р", "о", "з"), ("р", "о", "з"))]


@pytest.mark.skipif(not os.path.exists("/dev/stdin"), reason="needs /dev/stdin")
def test_input_from_a_pipe(run, tmp_path, released_model):
    options = ["--lexicon=/dev/stdin", "--text=text", "--g2p", released_model, "--model-type=flat-hybrid"]
    result = run(*options, "--write-lexicon=-", "--write-counts=counts", defaults=False, input=LEXICON % "utf-8")
    assert result.returncode == 0, result.stderr
    assert "роз" in result.stdout

    options = ["--lexicon=lexicon.xml", "--g2p", released_model, "--write-lm-text=lm"]
    for text in ("-", "/dev/stdin"):
        assert run(*options, "--text", text, defaults=False, input=TEXT).returncode == 0
        # the second output would be empty
        result = run(*options, "--text", text, "--write-fragments=f", defaults=False, input=TEXT)
        assert result.returncode == 2
        assert "requires a regular file" in result.stderr

    with open(os.path.join(str(tmp_path), "text"), encoding="utf-8") as f:
        result = run(*options, "--text=/dev/stdin", "--write-fragments=f", defaults=False, stdin=f)
    if sys.platform.startswith("linux"):
        assert result.returncode == 0
        assert (tmp_path / "lm").read_text(encoding="utf-8").count("\n") == TEXT.count("\n")
    else:
        assert result.returncode == 2
    assert run(*options, "--text=/dev/null", "--write-fragments=f", defaults=False).returncode == 0
    assert (tmp_path / "f").read_text() == ""


@pytest.mark.skipif(not os.path.isdir("/dev/shm"), reason="Linux only")
def test_regular_file_in_dev(run, tmp_path, released_model):
    options = ["--lexicon=lexicon.xml", "--g2p", released_model, "--write-lm-text=lm", "--write-fragments=f"]
    with tempfile.NamedTemporaryFile(dir="/dev/shm") as f:
        f.write(TEXT.encode("utf-8"))
        f.flush()
        assert run(*options, "--text", f.name, defaults=False).returncode == 0
    assert (tmp_path / "lm").read_text(encoding="utf-8").count("\n") == TEXT.count("\n")


def test_same_input_for_two_options(run, released_model):
    for text in ["-"] + ["/dev/stdin"] * os.path.exists("/dev/stdin"):
        result = run("--lexicon=-", "--g2p", released_model, "--write-lm-text=lm", "--text", text, defaults=False)
        assert result.returncode == 2
        assert "more than once" in result.stderr


def test_xml_lexicon_spelling_variants(tmp_path):
    path = tmp_path / "lexicon.xml"
    path.write_text(
        "<lexicon><lemma><orth>colour</orth><orth>color</orth><orth>color</orth><phon>k</phon></lemma>"
        "<lemma><orth>color</orth><phon>x</phon></lemma></lexicon>",
        encoding="utf-8",
    )
    assert loadBlissLexicon(str(path)) == [("color", ("k",)), ("color", ("x",)), ("colour", ("k",))]
    assert len(loadG2PSample(str(path))) == 3


def test_result_file_is_complete_after_failures(tmp_path, released_model):
    # the letter 0 is unknown to the model
    (tmp_path / "sample").write_text("роз р о з\n0 н\n", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "sequitur_g2p.g2p", "--encoding=utf-8", "--model", released_model,
         "--test", "sample", "--result", "table"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", cwd=str(tmp_path),
        env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=300,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    assert "роз" in (tmp_path / "table").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
def test_counts_spread_over_several_files():
    counts, expected = SimpleMultifileStorage(), DictStorage()
    counts.setMemoryLimit(3)
    for i in range(50):
        item = ((("a", "b")[i % 2],), "xyz"[i % 3])
        counts.add(item, 1)
        expected.add(item, 1)
    assert list(counts.iter(sorted=True, consolidated=True)) == list(expected.iter(sorted=True))
    assert len(counts.files) > 1


def test_text_storage_round_trip(tmp_path):
    counts = DictStorage()
    counts.add((("b", "a"), "c"), 2)
    counts.add(((), "a"), 1)
    storage = TextStorage(str(tmp_path / "counts"))
    storage.set(counts)
    assert (tmp_path / "counts").read_text() == "a\t1\na b c\t2\n"
    assert dict(storage) == dict(counts)


def test_empty_sequences():
    assert list(consolidate([])) == []
    assert list(mergeSort([[], [(1, 1)], [(1, 1)]])) == [(1, 1), (1, 1)]


def test_vocabulary_can_be_sorted():
    vocabulary = ClosedVocablary()
    vocabulary.add(["b", "a"])
    vocabulary.sort()
    assert list(vocabulary) == [None, "[UNKNOWN]", "a", "b"]
    assert [vocabulary.index(s) for s in (None, "a", "zzz")] == [0, 2, 1]
