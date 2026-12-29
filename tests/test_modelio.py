"""
Model files must stay exchangeable with releases that had top-level modules.
data/model-toplevel-modules was written by such a version (master at 7bd56d5),
trained on 001/lexicon.txt.
"""

import os
import pickle
import pickletools
import sys

import pytest

from sequitur_g2p import modelio, sequitur
from sequitur_g2p.g2p import loadPlainSample

HERE = os.path.dirname(os.path.abspath(__file__))
OLD_MODEL = os.path.join(HERE, "data", "model-toplevel-modules")


def translateAll(model):
    translator = sequitur.Translator(model)
    sample = loadPlainSample(os.path.join(HERE, "001", "lexicon.txt"), "utf-8")
    return [translator.firstBest(left) for left, right in sample]


def stringsIn(fname):
    with open(fname, "rb") as f:
        return {arg for op, arg, pos in pickletools.genops(f) if isinstance(arg, str)}


def test_loads_model_with_toplevel_modules():
    assert "sequitur" in stringsIn(OLD_MODEL)
    model = modelio.loadModel(OLD_MODEL)
    assert type(model) is sequitur.Model
    assert len(translateAll(model)) == 23


def test_saves_with_toplevel_module_names(tmp_path):
    fname = str(tmp_path / "model")
    model = modelio.loadModel(OLD_MODEL)
    modelio.saveModel(model, fname)
    strings = stringsIn(fname)
    assert {"sequitur", "SequenceModel", "symbols"} <= strings
    assert not [s for s in strings if s.startswith("sequitur_g2p")]
    assert translateAll(modelio.loadModel(fname)) == translateAll(model)


def test_loads_model_with_package_module_names(tmp_path):
    fname = str(tmp_path / "model")
    model = modelio.loadModel(OLD_MODEL)
    with open(fname, "wb") as f:
        pickle.dump(model, f, pickle.HIGHEST_PROTOCOL)
    assert "sequitur_g2p.sequitur" in stringsIn(fname)
    assert translateAll(modelio.loadModel(fname)) == translateAll(model)


def test_saving_leaves_no_trace(tmp_path, monkeypatch):
    other = object()
    monkeypatch.setitem(sys.modules, "sequitur", other)
    monkeypatch.delitem(sys.modules, "symbols", raising=False)
    modelio.saveModel(modelio.loadModel(OLD_MODEL), str(tmp_path / "model"))
    with pytest.raises(Exception):
        modelio.saveModel(lambda: None, str(tmp_path / "unpicklable"))
    assert sys.modules["sequitur"] is other
    assert "symbols" not in sys.modules
    assert sequitur.Model.__module__ == "sequitur_g2p.sequitur"
