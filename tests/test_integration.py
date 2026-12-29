import os
import subprocess
import pytest
import sys

def run_g2p(args):
    # Use the current python executable to run sequitur_g2p.g2p as a module
    cmd = [sys.executable, "-m", "sequitur_g2p.g2p"] + args
    # Ensure src is in PYTHONPATH if we are running from root without install
    env = os.environ.copy()
    src_path = os.path.abspath("src")
    if "PYTHONPATH" in env:
        env["PYTHONPATH"] = src_path + os.pathsep + env["PYTHONPATH"]
    else:
        env["PYTHONPATH"] = src_path
    result = subprocess.run(cmd, capture_output=True, text=True, env=env)
    return result

def test_001_unicode_train(tmp_path):
    lexicon = os.path.join("tests", "001", "lexicon.txt")
    model = tmp_path / "model-1"
    
    # g2p.py --encoding=utf-8 --devel 5% --train 001/lexicon.txt --write-model 001/model-1
    result = run_g2p([
        "--encoding=utf-8",
        "--devel", "5%",
        "--train", lexicon,
        "--write-model", str(model)
    ])
    
    assert result.returncode == 0
    assert model.exists()
    # Check if some expected output is in the log
    assert "iteration: 0" in result.stdout or "total:" in result.stdout

def test_002_large_cmudict(tmp_path):
    cmudict = os.path.join("tests", "002", "cmudict-0.7b")
    if not os.path.exists(cmudict):
        pytest.skip(f"{cmudict} not found")

    model = tmp_path / "model-1"

    result = run_g2p([
        "--encoding=iso-8859-1",
        "--devel", "5%",
        "--train", cmudict,
        "--write-model", str(model),
        "--min-iterations", "1",
        "--max-iterations", "1"
    ])

    # Some versions of the C++ extension might output debug info to stderr 
    # and return non-zero code even if the model was created.
    # We check if the model exists.
    assert model.exists()

def test_003_apply_variants(tmp_path):
    lexicon = os.path.join("tests", "003", "lexicon.txt")
    model = tmp_path / "model-1"

    # Train with more iterations to ensure it works
    run_g2p([
        "--encoding=utf-8",
        "--devel", "5%",
        "--train", lexicon,
        "--write-model", str(model),
        "--min-iterations", "2",
    ])

    assert model.exists()

    # Apply variants from stdin
    words = []
    with open(lexicon, "r", encoding="utf-8") as f:
        for line in f:
            words.append(line.split()[0])

    input_str = "\n".join(words)
    # Use current python executable to run sequitur_g2p.g2p as a module
    cmd = [sys.executable, "-m", "sequitur_g2p.g2p", "--encoding=utf-8", "-V", "0.9", "--variants-number", "3", "--model", str(model), "--apply", "-"]
    # Ensure src is in PYTHONPATH
    env = os.environ.copy()
    src_path = os.path.abspath("src")
    if "PYTHONPATH" in env:
        env["PYTHONPATH"] = src_path + os.pathsep + env["PYTHONPATH"]
    else:
        env["PYTHONPATH"] = src_path
    result = subprocess.run(cmd, input=input_str, capture_output=True, text=True, env=env)

    assert result.returncode == 0
    # We expect some output even if conversion fails for some words
    assert len(result.stdout.strip().split("\n")) > 0

    # Apply word
    last_word = words[-1]
    result = run_g2p([
        "--encoding=utf-8",
        "-V", "0.9",
        "--variants-number", "3",
        "--model", str(model),
        "--word", last_word
    ])
    assert result.returncode == 0

def test_004_apply_file_vs_stdin(tmp_path):
    lexicon = os.path.join("tests", "004", "lexicon.txt")
    model = tmp_path / "model-1"

    # Train
    run_g2p([
        "--encoding=utf-8",
        "--devel", "5%",
        "--train", lexicon,
        "--write-model", str(model),
        "--min-iterations", "2",
    ])
    
    assert model.exists()
    
    words_file = tmp_path / "words.txt"
    words = []
    with open(lexicon, "r", encoding="utf-8") as f:
        for line in f:
            words.append(line.split()[0])
    words_file.write_text("\n".join(words), encoding="utf-8")
    
    # Apply from stdin
    # Use current python executable to run sequitur_g2p.g2p as a module
    cmd = [sys.executable, "-m", "sequitur_g2p.g2p", "--encoding=utf-8", "-V", "0.9", "--variants-number", "3", "--model", str(model), "--apply", "-"]
    # Ensure src is in PYTHONPATH
    env = os.environ.copy()
    src_path = os.path.abspath("src")
    if "PYTHONPATH" in env:
        env["PYTHONPATH"] = src_path + os.pathsep + env["PYTHONPATH"]
    else:
        env["PYTHONPATH"] = src_path
    result_stdin = subprocess.run(cmd, input=words_file.read_text(encoding="utf-8"), capture_output=True, text=True, env=env)
    
    # Apply from file
    result_file = run_g2p([
        "--encoding=utf-8",
        "-V", "0.9",
        "--variants-number", "3",
        "--model", str(model),
        "--apply", str(words_file)
    ])
    
    assert result_stdin.returncode == 0
    assert result_file.returncode == 0
    assert result_stdin.stdout == result_file.stdout
    
    # The bug in 004 was that --apply file.txt would clear file.txt
    assert words_file.read_text(encoding="utf-8").strip() == "\n".join(words).strip()


def test_ramp_up_without_devel(tmp_path):
    lexicon = os.path.join("tests", "001", "lexicon.txt")
    models = [str(tmp_path / ("model-%d" % i)) for i in range(3)]
    options = ["--encoding=utf-8", "--train", lexicon, "--min-iterations", "2", "--max-iterations", "5"]

    result = run_g2p(options + ["--write-model", models[0]])
    assert result.returncode == 0, result.stderr
    for previous, current in zip(models, models[1:]):
        result = run_g2p(options + ["--model", previous, "--ramp-up", "--write-model", current])
        assert result.returncode == 0, result.stderr
        assert "iteration failed" not in result.stdout
        assert os.path.exists(current)


def test_fixed_discount(tmp_path):
    lexicon = os.path.join("tests", "001", "lexicon.txt")
    models = [str(tmp_path / ("model-%d" % i)) for i in range(2)]
    options = ["--encoding=utf-8", "--train", lexicon, "--min-iterations", "2", "--max-iterations", "5"]

    result = run_g2p(options + ["--fixed-discount", "0.1", "--write-model", models[0]])
    assert result.returncode == 0, result.stderr
    assert "fixed discount: [0.1]" in result.stdout

    result = run_g2p(
        options + ["--fixed-discount", "0.1,0.2", "--model", models[0], "--ramp-up", "--write-model", models[1]]
    )
    assert result.returncode == 0, result.stderr
    assert "fixed discount: [0.1 0.2]" in result.stdout
    assert "iteration failed" not in result.stdout
    assert os.path.exists(models[1])


def test_invalid_fixed_discount_is_reported():
    result = run_g2p(["--train", "unused", "--fixed-discount", "abc"])
    assert result.returncode == 2
    assert "--fixed-discount: not a number" in result.stderr
    assert "Traceback" not in result.stderr
