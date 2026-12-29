"""
Reading and writing of model files.

A model file is a pickle, and a pickle refers to classes by module name.
Before the code moved into the sequitur_g2p package these modules were
top-level (e.g. "sequitur.Model").  Model files keep using those names, so
that they can be exchanged with older releases in both directions.
"""

import importlib
import pickle
import sys
import threading
from contextlib import contextmanager

# modules whose classes occur in model files, by their name in the file
MODEL_MODULES = ("sequitur", "SequenceModel", "symbols")

_lock = threading.Lock()


class ModelUnpickler(pickle.Unpickler):
    "Accepts both the historic and the package-qualified module names."

    def find_class(self, module, name):
        if module in MODEL_MODULES:
            module = __package__ + "." + module
        return super().find_class(module, name)


@contextmanager
def _historicModuleNames():
    """
    Make the model classes appear to live in the historic top-level modules.
    pickle looks at __module__ and checks that the class can be found there,
    so both the classes and sys.modules have to be adjusted.
    """
    with _lock:
        classes = []
        previous = {name: sys.modules.get(name) for name in MODEL_MODULES}
        try:
            for name in MODEL_MODULES:
                module = importlib.import_module(__package__ + "." + name)
                sys.modules[name] = module
                for obj in list(vars(module).values()):
                    if isinstance(obj, type) and obj.__module__ == module.__name__:
                        classes.append((obj, obj.__module__))
                        obj.__module__ = name
            yield
        finally:
            for cls, moduleName in classes:
                cls.__module__ = moduleName
            for name, module in previous.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module


def loadModel(fname, encoding="latin1"):
    "encoding applies to strings in files written by Python 2"
    with open(fname, "rb") as f:
        return ModelUnpickler(f, encoding=encoding).load()


def saveModel(model, fname):
    with open(fname, "wb") as f, _historicModuleNames():
        pickle.dump(model, f, pickle.HIGHEST_PROTOCOL)
