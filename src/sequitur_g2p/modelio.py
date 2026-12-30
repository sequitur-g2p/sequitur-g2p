"""
Reading and writing of model files.

A model file is a pickle, and a pickle refers to classes by module name.
Before the code moved into the sequitur_g2p package these modules were
top-level (e.g. "sequitur.Model").  Model files keep using those names, so
that they can be exchanged with older releases in both directions.

A pickle can name any function to be called while it is loaded, for example
os.system.  Therefore only the classes that belong into the file are accepted.
"""

import errno
import importlib
import os
import pickle
import re
import shutil
import stat
import sys
import threading
import uuid
from contextlib import contextmanager

import numpy

from .tool import UsageError

# modules whose classes occur in model files, by their name in the file
MODEL_MODULES = ("sequitur", "SequenceModel", "symbols")

# classes of this package that may occur in model files
MODEL_CLASSES = {
    "sequitur": {"Model", "MixtureModel", "MixtureModelComponent", "MultigramInventory", "Sequitur"},
    "SequenceModel": {"SequenceModel"},
    "symbols": {"SymbolInventory"},
}

# classes of this package that may occur in checkpoints
CHECKPOINT_CLASSES = {
    "sequitur": MODEL_CLASSES["sequitur"]
    | {
        "DefaultDiscountAdjuster",
        "EagerDiscountAdjuster",
        "FixedDiscounts",
        "ModelTemplate",
        "Sample",
        "StaticDiscounts",
        "TrainingContext",
    },
    "SequenceModel": MODEL_CLASSES["SequenceModel"],
    "symbols": MODEL_CLASSES["symbols"],
    "SequiturTool": {"OnlineTester"},
    "Evaluation": {"Evaluator"},
}



# ---------------------------------------------------------------------------
# Replacements for what pickle and numpy need for plain objects, arrays and
# numbers.  The originals must not be used: with a manipulated dtype an array
# can be made to contain arbitrary addresses as pointers to Python objects.


class _Function:
    """
    A function for use by the unpickler.  A pickle can set attributes of any
    object it can name, and of a plain function this would be permanent.
    """

    __slots__ = ("function",)

    def __init__(self, function):
        self.function = function

    def __call__(self, *args):
        return self.function(*args)

    def __setstate__(self, state):
        raise pickle.UnpicklingError("invalid state")


class Pickled:
    """
    Base of the classes that occur in model files.  With a __setstate__ method
    pickle can set the state of an instance, but not of the class itself.
    """

    def __setstate__(self, state):
        self.__dict__.update(state)


class _DType:
    "Stands for numpy.dtype, but accepts only plain numbers."

    def __init__(self, spec, align=False, copy=False):
        if isinstance(spec, bytes):  # Python 2
            spec = spec.decode("ascii")
        if not isinstance(spec, str) or not re.match(r"^[<>=|]?(b1|[iu][1248]|f[248])$", spec):
            raise pickle.UnpicklingError("refusing to load an array of type %r" % (spec,))
        self.dtype = numpy.dtype(spec)

    def __setstate__(self, state):
        version, byteOrder, subdtype, names, fields = state[:5]
        if isinstance(byteOrder, bytes):
            byteOrder = byteOrder.decode("ascii")
        if byteOrder not in ("<", ">", "=", "|") or not (subdtype is names is fields is None):
            raise pickle.UnpicklingError("refusing to load an array of a structured type")
        if byteOrder in "<>":
            self.dtype = self.dtype.newbyteorder(byteOrder)


def _makeArray(data, dtype, shape, order):
    if type(dtype) is not _DType:
        raise pickle.UnpicklingError("invalid array")
    if isinstance(data, str):  # Python 2
        data = data.encode("latin1")
    # copy, because the result should be writable and not depend on data
    return numpy.frombuffer(bytes(data), dtype=dtype.dtype).reshape(shape, order=order).copy(order="K")


@_Function
def _frombuffer(data, dtype, shape, order, axisOrder=None):
    if order == "K" and axisOrder is not None:
        return _makeArray(data, dtype, shape, "C").transpose(axisOrder)
    return _makeArray(data, dtype, shape, order)


@_Function
def _scalar(dtype, data):
    return _makeArray(data, dtype, (), "C")[()]


class _PendingArray:
    """
    Up to pickle protocol 4 the contents of an array follow after the array
    object has been made.  This is replaced by the array in the end.
    """

    array = None

    def __setstate__(self, state):
        version, shape, dtype, isFortran, data = state
        self.array = _makeArray(data, dtype, shape, "F" if isFortran else "C")


@_Function
def _reconstruct(cls, shape, typecode):
    return _PendingArray()


def _insertArrays(obj, classes, memo):
    """
    Replace all instances of _PendingArray below obj and return the new obj.
    Looks into the usual containers and into instances of the given classes.
    """
    if id(obj) in memo:
        return memo[id(obj)][1]
    result = obj
    memo[id(obj)] = obj, result  # also keeps obj alive, so that its id stays unique
    if type(obj) is _PendingArray:
        result = obj.array
        if result is None:
            raise pickle.UnpicklingError("incomplete array")
    elif type(obj) is tuple:
        items = [_insertArrays(item, classes, memo) for item in obj]
        if any(new is not old for new, old in zip(items, obj)):
            result = tuple(items)
    elif type(obj) is list:
        obj[:] = [_insertArrays(item, classes, memo) for item in obj]
    elif type(obj) is dict:
        for key, value in obj.items():
            obj[key] = _insertArrays(value, classes, memo)
    elif type(obj) in classes:
        _insertArrays(obj.__dict__, classes, memo)
    memo[id(obj)] = obj, result
    return result


@_Function
def _encode(text, encoding):
    "Bytes in protocols 0 to 2, written by Python 3."
    if encoding != "latin1":
        raise pickle.UnpicklingError("unexpected encoding %r" % (encoding,))
    return text.encode("latin1")


@_Function
def _emptyBytes():
    "Empty bytes in protocols 0 to 2, written by Python 3."
    return b""


@_Function
def _newObject(cls, base, state):
    "Objects in protocols 0 and 1."
    if base is not object or state is not None:
        raise pickle.UnpicklingError("unexpected base class %r" % (base,))
    return object.__new__(cls)


FOREIGN_NAMES = {
    ("_codecs", "encode"): _encode,
    ("numpy", "dtype"): _DType,
    ("numpy", "ndarray"): "numpy.ndarray",  # only an argument of _reconstruct
}
for _module in ("copyreg", "copy_reg"):  # Python 3 and 2
    FOREIGN_NAMES[_module, "_reconstructor"] = _newObject
for _module in ("builtins", "__builtin__"):
    FOREIGN_NAMES[_module, "object"] = object
    FOREIGN_NAMES[_module, "bytes"] = _emptyBytes
for _module in ("numpy._core", "numpy.core"):  # numpy 2 and 1
    FOREIGN_NAMES[_module + ".multiarray", "_reconstruct"] = _reconstruct
    FOREIGN_NAMES[_module + ".multiarray", "scalar"] = _scalar
    FOREIGN_NAMES[_module + ".numeric", "_frombuffer"] = _frombuffer

_lock = threading.Lock()


class WrongKindOfFile(UsageError, pickle.UnpicklingError):
    "a checkpoint instead of a model or the other way round"


class ModelUnpickler(pickle.Unpickler):
    "Accepts both the historic and the package-qualified module names."

    def __init__(self, file, classes=MODEL_CLASSES, **kwargs):
        super().__init__(file, **kwargs)
        self.classes = classes
        self.fileName = getattr(file, "name", "file")
        self.usedClasses = set()
        self.hasPendingArrays = False

    def find_class(self, module, name):
        prefix = __package__ + "."
        ownModule = module[len(prefix) :] if module.startswith(prefix) else module
        if ownModule == "sequitur" and not self.usedClasses:  # the first class tells the kind of file
            if name == "ModelTemplate" and self.classes is MODEL_CLASSES:
                raise WrongKindOfFile("refusing to load %s: it is a checkpoint, not a model" % self.fileName)
            if name in ("Model", "MixtureModel") and self.classes is CHECKPOINT_CLASSES:
                raise WrongKindOfFile("refusing to load %s: it is a model, not a checkpoint" % self.fileName)
        if name in self.classes.get(ownModule, ()):
            cls = super().find_class(prefix + ownModule, name)
            self.usedClasses.add(cls)
            return cls
        if (module, name) in FOREIGN_NAMES:
            result = FOREIGN_NAMES[module, name]
            if result is _reconstruct:
                self.hasPendingArrays = True
            return result
        raise pickle.UnpicklingError(
            "refusing to load %s.%s: it does not belong into this kind of file" % (module, name)
        )

    def load(self):
        result = super().load()
        if self.hasPendingArrays:
            result = _insertArrays(result, self.usedClasses, {})
        return result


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


def _writeAndReplace(data, path):
    """
    Write a temporary file first, so that an existing file stays intact if
    anything goes wrong.  Returns False if the file has to be written directly.
    """
    old = os.stat(path) if os.path.exists(path) else None
    if old and not (stat.S_ISREG(old.st_mode) and old.st_nlink == 1 and os.access(path, os.W_OK)):
        return False
    directory, base = os.path.split(path)
    temporary = os.path.join(directory, "%s.%s.tmp" % (base[:50], uuid.uuid4().hex))
    try:
        f = open(temporary, "xb")
    except OSError:
        return False  # perhaps the file is writable, but not the directory
    try:
        new = os.stat(temporary)
        try:
            with f:
                if old and (old.st_uid, old.st_gid) != (new.st_uid, new.st_gid):
                    return False  # somebody else's file would change its owner
                f.write(data)
        except OSError:  # also from closing the file
            # not enough space for both, but perhaps for the new one alone
            available = shutil.disk_usage(directory).free + os.path.getsize(temporary)
            if old and old.st_size + available >= len(data):
                return False
            raise
        try:
            if old:
                os.chmod(temporary, stat.S_IMODE(old.st_mode))
            os.replace(temporary, path)
        except OSError:
            return False  # e.g. a mount point
        return True
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _write(data, file):
    "file is a name or, like for open(), a file descriptor"
    if not isinstance(file, int):
        name = os.fsdecode(file)
        if not os.path.abspath(name).startswith("/dev/"):
            if _writeAndReplace(data, os.path.realpath(name)):  # keeps symbolic links
                return
    with open(file, "wb") as f:
        f.write(data)


def checkWritable(fname):
    "Raise OSError if a model cannot be written to this file.  Does not change an existing file."
    # On Linux /dev/stdout exists, but the name it stands for does not if it is a pipe.
    path = fname if os.path.exists(fname) else os.path.realpath(fname)
    if os.path.isdir(path):
        raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), fname)
    if os.path.exists(path):
        if not os.access(path, os.W_OK) and os.path.exists(path):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), fname)
    else:
        try:
            with open(path, "xb"):
                pass
        except FileExistsError:
            return  # another process has just made it
        os.unlink(path)


def loadCheckpoint(fname):
    with open(fname, "rb") as f:
        return ModelUnpickler(f, CHECKPOINT_CLASSES).load()


def saveCheckpoint(state, fname):
    _write(pickle.dumps(state, pickle.HIGHEST_PROTOCOL), fname)


def saveModel(model, fname):
    with _historicModuleNames():
        data = pickle.dumps(model, pickle.HIGHEST_PROTOCOL)
    _write(data, fname)
