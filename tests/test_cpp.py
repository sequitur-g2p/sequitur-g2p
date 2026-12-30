"Compiles and runs the tests of C++ classes in tests/cpp.  Each file is a program of its own."

import os
import shutil
import subprocess
from pathlib import Path

import pytest

TESTS = Path(__file__).parent / "cpp"
SOURCES = Path(__file__).parent.parent / "src" / "sequitur_g2p"
LIBRARY = [SOURCES / name for name in ("Assertions.cc", "Types.cc", "Utility.cc")]

compiler = shutil.which(os.environ.get("CXX", "c++")) or shutil.which("g++")


@pytest.mark.skipif(not compiler, reason="needs a C++ compiler")
@pytest.mark.parametrize("name", sorted(path.stem for path in TESTS.glob("test_*.cc")))
def test_cpp(tmp_path, name):
    program = str(tmp_path / name)
    command = [compiler, "-std=c++11", "-O1", "-Wall", "-I", str(SOURCES), "-I", str(TESTS), "-o", program]
    command += [str(TESTS / (name + ".cc"))] + [str(path) for path in LIBRARY]
    for args in command, [program]:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        assert result.returncode == 0, result.stdout.decode("utf-8", "replace")
