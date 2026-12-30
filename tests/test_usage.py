"Tests of the messages about options that do not make sense."


def test_no_model(g2p):
    result = g2p("--word", "ab")
    assert result.returncode == 1
    assert "error: there is no model" in result.stderr
    assert "--help" in result.stdout
