"Training samples for phoneme-to-phoneme conversion are made from two lexicons."

import pytest

from sequitur_g2p.g2p import loadP2PSample


@pytest.fixture
def load(tmp_path, monkeypatch):
    # the names are separated by a colon, which is also in absolute paths on Windows
    monkeypatch.chdir(tmp_path)

    def load(left, right):
        (tmp_path / "a.lex").write_text(left, encoding="utf-8")
        (tmp_path / "b.lex").write_text(right, encoding="utf-8")
        sample = loadP2PSample("a.lex:b.lex", "utf-8")
        return [(" ".join(source), " ".join(target)) for source, target in sample]

    return load


def plain(*pronunciations):
    return "".join("read %s\n" % phon for phon in pronunciations)


def xml(*pronunciations):
    phons = "".join("<phon>%s</phon>" % phon for phon in pronunciations)
    return "<lexicon><lemma><orth>read</orth>%s</lemma></lexicon>" % phons


def test_order_of_first_lexicon(load, capsys):
    words = ["w%d" % i for i in range(50)]
    left = "".join("%s a %s\n" % (w, w) for w in words)
    right = "".join("%s b %s\n" % (w, w) for w in reversed(words))
    assert load(left, right) == [("a " + w, "b " + w) for w in words]
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("format", [plain, xml])
@pytest.mark.parametrize(
    "left, right, pairs",
    [
        ("a", "yx", ["ay", "ax"]),
        ("ba", "x", ["bx", "ax"]),
        ("ba", "xy", ["bx", "ay"]),
        # repeated entries
        ("aa", "x", ["ax"]),
        ("aa", "xx", ["ax"]),
        ("aa", "xyz", ["ax", "ay", "az"]),
        ("aab", "xyz", ["ax", "ay", "bz"]),
        ("aab", "xy", ["ax", "by"]),
    ],
)
def test_variants(load, capsys, format, left, right, pairs):
    assert load(format(*left), format(*right)) == [tuple(pair) for pair in pairs]
    assert capsys.readouterr().err == ""


def test_ignored_entries_are_reported(load, capsys):
    left = plain("a", "b", "c", "d") + "left a\n"
    right = "right x\nother x\n" + plain("x", "y")
    assert load(left, right) == [("a", "x"), ("b", "y")]
    assert capsys.readouterr().err.splitlines() == [
        "a.lex:b.lex: ignored 3 words that are in only one of the lexicons",
        "a.lex:b.lex: ignored 2 pronunciations that could not be paired",
    ]
