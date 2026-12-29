"The top-level modules of earlier releases must keep working."

import importlib
import sys

import pytest

MODULES = [
    "Evaluation",
    "Minimization",
    "SequenceModel",
    "SequiturTool",
    "g2p",
    "misc",
    "sequitur",
    "sequitur_",
    "symbols",
    "tool",
]


@pytest.mark.parametrize("name", MODULES)
def test_toplevel_module_is_alias(name, monkeypatch):
    monkeypatch.delitem(sys.modules, name, raising=False)
    with pytest.warns(DeprecationWarning, match="sequitur_g2p.%s" % name) as record:
        module = importlib.import_module(name)
    assert record
    assert module is importlib.import_module("sequitur_g2p." + name)
