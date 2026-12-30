"Tests of --fake, which uses a translation memory instead of a model."

import pytest

# "ab" has two pronunciations, and "k s" has two spellings
LEXICON = "ab a b\nab a p\nx k s\ncks k s\n"


@pytest.fixture
def memory(g2p):
    with open(g2p.path("memory.lex"), "w", encoding="utf-8") as f:
        f.write(LEXICON)
    return "memory.lex"


@pytest.fixture
def p2p_memory(g2p):
    "pairs of pronunciations: a b - A B, k s - K"
    with open(g2p.path("left.lex"), "w", encoding="utf-8") as f:
        f.write("ab a b\nx k s\n")
    with open(g2p.path("right.lex"), "w", encoding="utf-8") as f:
        f.write("ab A B\nx K\n")
    return "left.lex:right.lex"


def assert_no_errors(output, nStrings):
    assert "total: %d strings" % nStrings in output
    assert "total string errors:     0 (0.00%)" in output
    assert "total symbol errors:     0 (0.00%)" in output


@pytest.mark.parametrize("transpose", [(), ("--transpose",)])
def test_lexicon_against_itself(g2p, memory, transpose):
    assert_no_errors(g2p.check("--fake", memory, "--test", memory, *transpose), 3)


@pytest.mark.parametrize("transpose", [(), ("--transpose",)])
def test_p2p_lexicon_against_itself(g2p, p2p_memory, transpose):
    assert_no_errors(g2p.check("-P", "--fake", p2p_memory, "--test", p2p_memory, *transpose), 2)


def test_apply(g2p, memory):
    # the last entry of a word counts
    assert g2p.check("--fake", memory, "--apply", "-", input="ab\nx\n") == "ab\ta p\nx\tk s\n"


def test_apply_transposed(g2p, memory):
    output = g2p.check("--fake", memory, "--transpose", "--apply", "-", input="a b\nid\tk s\n")
    assert output == "a b\ta b\nid\tc k s\n"


def test_apply_p2p(g2p, p2p_memory):
    assert g2p.check("-P", "--fake", p2p_memory, "--apply", "-", input="ab a b\n") == "ab\tA B\n"
    output = g2p.check("-P", "--fake", p2p_memory, "--transpose", "--apply", "-", input="ab A B\nx K\n")
    assert output == "ab\ta b\nx\tk s\n"


def test_word(g2p, memory):
    assert g2p.check("--fake", memory, "--word", "ab") == "ab\ta p\n"
    assert g2p.check("--fake", memory, "--transpose", "--word", "a p") == "a p\ta b\n"


@pytest.mark.parametrize("option", [("--variants-mass", "0.9"), ("--variants-number", "2")])
def test_variants_need_a_model(g2p, option):
    # reported before the files are opened, which do not exist
    result = g2p("--fake", "missing.lex", "--apply", "missing.txt", *option)
    assert result.returncode == 2
    assert "error: --variants-mass and --variants-number need a model" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("option", [("--variants-mass", "0.9"), ("--variants-number", "2")])
def test_variants_without_apply(g2p, memory, option):
    "The options have no effect there."
    assert g2p.check("--fake", memory, "--word", "ab", *option) == "ab\ta p\n"
    assert_no_errors(g2p.check("--fake", memory, "--test", memory, *option), 3)
