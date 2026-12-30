"""
Damaged or malicious input must be rejected, and long-running processes must
not lose memory.
"""

import importlib
import io
import os
import pickle
import random
import subprocess
import sys
from types import SimpleNamespace

import numpy
import pytest

from sequitur_g2p import modelio, sequitur, sequitur_
from sequitur_g2p.g2p import loadPlainSample
from sequitur_g2p.SequiturTool import OnlineTester

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.fixture
def loaded(released_model):
    return modelio.loadModel(released_model)


@pytest.fixture
def translator(loaded):
    result = sequitur_.Translator()
    result.setMultigramInventory(loaded.sequitur.inventory)
    result.setSequenceModel(loaded.sequenceModel)
    return result


# ---------------------------------------------------------------------------
# model files


class Call:
    def __init__(self, function, *args):
        self.call = function, args

    def __reduce__(self):
        return self.call


def writePickle(path, obj, protocol=pickle.HIGHEST_PROTOCOL):
    with open(str(path), "wb") as f:
        pickle.dump(obj, f, protocol)
    return str(path)


@pytest.mark.parametrize("load", [modelio.loadModel, modelio.loadCheckpoint])
@pytest.mark.parametrize("protocol", [0, 2, pickle.HIGHEST_PROTOCOL])
def test_model_file_cannot_run_code(tmp_path, load, protocol):
    victim = tmp_path / "victim"
    fname = writePickle(tmp_path / "model", Call(os.mkdir, str(victim)), protocol)
    with pytest.raises(pickle.UnpicklingError, match="refusing to load"):
        load(fname)
    assert not victim.exists()


@pytest.mark.parametrize(
    "module, name",
    [
        ("sequitur", "sys"),
        ("sequitur", "num.save"),
        ("sequitur", "sys.modules"),
        ("sequitur", "saveCheckpoint"),
        ("sequitur_g2p.sequitur", "sys.exit"),
        ("sequitur_g2p.misc", "gOpenOut"),
        ("sequitur", "ModelTemplate"),  # only in checkpoints
        ("numpy", "save"),
        ("builtins", "eval"),
        ("__builtin__", "eval"),
    ],
)
def test_model_file_cannot_refer_to_other_objects(tmp_path, module, name):
    # protocol 4: two short strings, then STACK_GLOBAL
    data = b"\x80\x04" + b"".join(b"\x8c" + bytes([len(s)]) + s.encode() for s in (module, name)) + b"\x93."
    (tmp_path / "model").write_bytes(data)
    with pytest.raises(pickle.UnpicklingError, match="refusing to load"):
        modelio.loadModel(str(tmp_path / "model"))


@pytest.mark.parametrize("protocol", range(2, pickle.HIGHEST_PROTOCOL + 1))
def test_all_pickle_protocols_are_accepted(tmp_path, loaded, protocol):
    model = modelio.loadModel(writePickle(tmp_path / "model", loaded, protocol))
    assert model.sequenceModel.get() == loaded.sequenceModel.get()
    assert type(model.discount) is numpy.ndarray and model.discount.flags.writeable
    assert list(model.discount) == list(loaded.discount)


@pytest.mark.parametrize("protocol", range(pickle.HIGHEST_PROTOCOL + 1))
def test_arrays_and_numbers(tmp_path, protocol):
    shared = numpy.array([0.5, 1.5])
    data = {
        "nested": [(1, shared), shared, None],
        "matrix": numpy.arange(6, dtype=">i4").reshape(2, 3),
        "fortran": numpy.asfortranarray(numpy.arange(6.0).reshape(2, 3)),
        "empty": numpy.zeros((0, 2)),
        "scalar": numpy.float64(0.25),
        "flag": numpy.bool_(True),
    }
    result = modelio.loadModel(writePickle(tmp_path / "file", data, protocol))
    assert result["nested"][0][1] is result["nested"][1]
    for name in ("matrix", "fortran", "empty"):
        assert type(result[name]) is numpy.ndarray
        assert result[name].dtype == data[name].dtype and result[name].shape == data[name].shape
        assert (result[name] == data[name]).all()
    assert list(result["nested"][1]) == [0.5, 1.5]
    assert type(result["scalar"]) is numpy.float64 and result["scalar"] == 0.25
    assert result["flag"] is numpy.True_ or result["flag"] == True  # noqa: E712


@pytest.mark.parametrize("protocol", range(pickle.HIGHEST_PROTOCOL + 1))
@pytest.mark.parametrize(
    "obj",
    [
        numpy.array([None]),
        numpy.zeros(1, dtype=[("field", "f8")]),
        numpy.zeros(1, dtype="V8"),
        numpy.dtype("O"),
        Call(numpy.ndarray, (1,)),
    ],
    ids=["objects", "structure", "void", "dtype", "constructor"],
)
def test_arrays_of_other_things_are_refused(tmp_path, protocol, obj):
    "They could be used to forge pointers."
    fname = writePickle(tmp_path / "file", obj, protocol)
    with pytest.raises((pickle.UnpicklingError, TypeError)):
        modelio.loadModel(fname)


def test_invalid_sequence_model_state(loaded):
    init, term, data, attributes = loaded.sequenceModel.__getstate__()
    for state in [(init, term, tuple(data), {}), (init, term, data, {"this": None})]:
        with pytest.raises(ValueError):
            sequitur.SequenceModel.SequenceModel().__setstate__(state)


# ---------------------------------------------------------------------------
# checkpoints


def makeTemplate(lexicon, checkpointFile, observers=()):
    seq = sequitur.Sequitur()
    sample = seq.compileSample(loadPlainSample(lexicon, "utf-8"))
    template = sequitur.ModelTemplate(seq)
    template.minIterations, template.maxIterations = 2, 5
    template.checkpointFile = checkpointFile
    template.checkpointInterval = 1e-9
    template.observers = list(observers)
    return template, template.makeContext(sample, sample[:5])


@pytest.mark.parametrize(
    "strategy",
    [
        sequitur.DefaultDiscountAdjuster,
        sequitur.EagerDiscountAdjuster,
        sequitur.StaticDiscounts,
        sequitur.FixedDiscounts(numpy.array([0.1])),
    ],
    ids=["default", "eager", "static", "fixed"],
)
def test_resumed_training_gives_the_same_model(tmp_path, lexicon, monkeypatch, strategy):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    monkeypatch.setattr(sequitur.ModelTemplate, "DiscountAdjustmentStrategy", strategy)
    observer = OnlineTester("test", loadPlainSample(lexicon, "utf-8")[:3])
    template, context = makeTemplate(lexicon, str(tmp_path / "cp%d"), [observer])
    template.run(context)
    assert not list(tmp_path.glob("*.tmp"))

    log = io.StringIO()
    resumed = sequitur.ModelTemplate.resume(str(tmp_path / "cp1"), log)
    assert "iteration: 2" in log.getvalue() and "iteration: 1" not in log.getvalue()
    assert "ER test:" in log.getvalue()
    assert sorted(resumed.sequenceModel.get(), key=repr) == sorted(context.bestModel.sequenceModel.get(), key=repr)


def test_resuming_a_converged_training_does_not_continue(tmp_path, lexicon, monkeypatch):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    template, context = makeTemplate(lexicon, str(tmp_path / "cp%d"))
    monkeypatch.setattr(sequitur.ModelTemplate, "iterate", lambda self, context: True)
    context.bestModel = "best"
    template.run(context)
    monkeypatch.setattr(sequitur.ModelTemplate, "iterate", None)
    assert sequitur.ModelTemplate.resume(str(tmp_path / "cp0")) == "best"


def test_resuming_after_the_first_iteration(tmp_path, lexicon, monkeypatch):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    template, context = makeTemplate(lexicon, str(tmp_path / "cp%d"))
    template.minIterations = 0
    template.run(context)
    assert context.iteration > 1

    log = io.StringIO()
    resumed = sequitur.ModelTemplate.resume(str(tmp_path / "cp0"), log)
    assert "iteration: 1" in log.getvalue()
    assert sorted(resumed.sequenceModel.get(), key=repr) == sorted(context.bestModel.sequenceModel.get(), key=repr)


def test_training_survives_failing_checkpoints(tmp_path, lexicon, monkeypatch, capsys):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    template, context = makeTemplate(lexicon, str(tmp_path / "no" / "such" / "cp%d"))
    template.run(context)
    assert context.iteration == template.maxIterations
    assert context.bestModel is not None
    assert "checkpointing failed: FileNotFoundError" in capsys.readouterr().out


@pytest.mark.parametrize("save, load", [
    (modelio.saveCheckpoint, modelio.loadCheckpoint),
    (modelio.saveModel, modelio.loadModel),
])  # fmt: skip
def test_failed_write_keeps_the_previous_file(tmp_path, save, load):
    fname = str(tmp_path / "file")
    save([1], fname)
    with pytest.raises(Exception):
        save(lambda: None, fname)
    assert load(fname) == [1]
    assert os.listdir(str(tmp_path)) == ["file"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_writing_keeps_permissions_and_links(tmp_path):
    target, link = tmp_path / "target", tmp_path / "link"
    modelio.saveCheckpoint(1, str(target))
    umask = os.umask(0)
    os.umask(umask)
    assert target.stat().st_mode & 0o777 == 0o666 & ~umask
    target.chmod(0o600)
    link.symlink_to(target)
    modelio.saveCheckpoint(2, str(link))
    assert link.is_symlink()
    assert modelio.loadCheckpoint(str(target)) == 2
    assert target.stat().st_mode & 0o777 == 0o600
    os.link(str(target), str(tmp_path / "hard"))
    modelio.saveCheckpoint(3, str(target))
    assert modelio.loadCheckpoint(str(tmp_path / "hard")) == 3


@pytest.mark.parametrize("function", ["open", "replace"])
def test_writing_without_temporary_file(tmp_path, monkeypatch, function):
    "The directory may be read-only, or the file a mount point."
    fname = str(tmp_path / "file")
    modelio.saveCheckpoint(1, fname)

    def fail(*args):
        raise PermissionError(*args)

    if function == "open":
        monkeypatch.setattr(modelio, "open", lambda f, mode: fail(f) if "x" in mode else open(f, mode), raising=False)
    else:
        monkeypatch.setattr(modelio.os, "replace", fail)
    modelio.saveCheckpoint(2, fname)
    assert modelio.loadCheckpoint(fname) == 2
    assert os.listdir(str(tmp_path)) == ["file"]


def test_full_disk_keeps_the_previous_file(tmp_path, monkeypatch):
    fname = str(tmp_path / "file")
    modelio.saveCheckpoint(1, fname)

    class FullDisk:
        def __init__(self, f):
            self.f = f

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.f.close()

        def write(self, data):
            self.f.write(data[:3])
            raise OSError(28, "No space left on device")

    with monkeypatch.context() as m:
        m.setattr(modelio, "open", lambda f, mode: FullDisk(open(f, mode)) if "x" in mode else open(f, mode), False)
        free = 0
        m.setattr(modelio.shutil, "disk_usage", lambda path: SimpleNamespace(free=free))
        with pytest.raises(OSError):
            modelio.saveCheckpoint("new " * 100, fname)
        assert modelio.loadCheckpoint(fname) == 1
        assert os.listdir(str(tmp_path)) == ["file"]
        # enough space, if the old file is given up
        free = 1000
        modelio.saveCheckpoint("new", fname)
    assert modelio.loadCheckpoint(fname) == "new"
    assert os.listdir(str(tmp_path)) == ["file"]


def test_interrupted_replacement_leaves_no_file(tmp_path, monkeypatch):
    fname = str(tmp_path / "file")
    modelio.saveCheckpoint(1, fname)

    def interrupt(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(modelio.os, "replace", interrupt)
        with pytest.raises(KeyboardInterrupt):
            modelio.saveCheckpoint(2, fname)
    assert modelio.loadCheckpoint(fname) == 1
    assert os.listdir(str(tmp_path)) == ["file"]


def test_kinds_of_file_names(tmp_path):
    fname = str(tmp_path / "file")
    for i, file in enumerate([fname, os.fsencode(fname), tmp_path / "file"]):
        modelio.saveCheckpoint(i, file)
        assert modelio.loadCheckpoint(fname) == i
    modelio.saveCheckpoint("descriptor", os.open(fname, os.O_WRONLY | os.O_TRUNC | getattr(os, "O_BINARY", 0)))
    assert modelio.loadCheckpoint(fname) == "descriptor"


def test_state_of_classes_cannot_be_changed():
    "pickle calls __setstate__ of the object, or else sets its attributes"
    for module, names in modelio.CHECKPOINT_CLASSES.items():
        for name in names:
            cls = getattr(importlib.import_module("sequitur_g2p." + module), name)
            with pytest.raises(TypeError):
                cls.__setstate__((None, {"x": 1}))
    for value in modelio.FOREIGN_NAMES.values():
        if value not in (object, "numpy.ndarray"):
            with pytest.raises((TypeError, pickle.UnpicklingError)):
                value.__setstate__((None, {"x": 1}))


def test_resumed_training_writes_next_to_the_checkpoint(tmp_path, lexicon, monkeypatch):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    (tmp_path / "old").mkdir()
    (tmp_path / "new%d").mkdir()
    template, context = makeTemplate(lexicon, str(tmp_path / "old" / "m-cp%d.bin"))
    template.run(context)
    before = sorted(os.listdir(str(tmp_path / "old")))
    moved = tmp_path / "new%d" / "m-cp3.bin"
    (tmp_path / "old" / "m-cp3.bin").rename(moved)
    sequitur.ModelTemplate.resume(str(moved))
    assert sorted(os.listdir(str(tmp_path / "new%d"))) == ["m-cp3.bin", "m-cp4.bin"]
    assert sorted(os.listdir(str(tmp_path / "old"))) == [name for name in before if name != "m-cp3.bin"]


def test_checkpoint_and_resume_from_the_command_line(g2p, lexicon):
    "a percent sign in the file name is allowed"
    script = """
import itertools, sys
from sequitur_g2p import g2p, misc, sequitur
misc.cputime = itertools.count(0, 10**6).__next__
sys.exit(g2p.cli())
"""
    options = ["--encoding=utf-8", "--train", lexicon, "-i", "2", "-I", "4", "--checkpoint", "-n", "a%b"]
    subprocess.run([sys.executable, "-c", script] + options, check=True, cwd=g2p.cwd)
    g2p.check("--resume-from-checkpoint", "a%b-cp1", "--write-model", "resumed")
    models = [modelio.loadModel(g2p.path(name)) for name in ("a%b", "resumed")]
    first, second = [sorted(m.sequenceModel.get(), key=repr) for m in models]
    assert first == second


def runFailing(g2p, failure, *args):
    "command line tool in which iterations number 2 (of 0, 1, ...) end with the given statement"
    script = """
import itertools, signal, sys
from sequitur_g2p import g2p, misc, sequitur
signal.signal(signal.SIGINT, signal.default_int_handler)  # it is ignored in background jobs
misc.cputime = itertools.count(0, 10**6).__next__
iterate = sequitur.ModelTemplate.iterate
def failingIterate(self, context):
    if context.iteration == 2:
        %s
    return iterate(self, context)
sequitur.ModelTemplate.iterate = failingIterate
sys.exit(g2p.cli())
"""
    return subprocess.run(
        [sys.executable, "-c", script % failure, "--encoding=utf-8"] + [str(a) for a in args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        cwd=g2p.cwd,
        timeout=300,
    )


@pytest.mark.parametrize("failure", ["raise MemoryError", "signal.raise_signal(signal.SIGINT)"])
def test_failed_training_is_reported(g2p, lexicon, failure):
    options = ["--train", lexicon, "--devel", lexicon, "-i", 1]
    g2p.check(*options, "-I", 2, "--write-model", "expected")
    result = runFailing(g2p, failure, *options, "-I", 5, "--write-model", "model", "--self-test", "--word", "a")
    assert result.returncode == 1
    assert "iteration failed" in result.stdout
    assert "training was not completed, the best model so far was written to model" in result.stderr
    models = [modelio.loadModel(g2p.path(name)) for name in ("expected", "model")]
    first, second = [sorted(m.sequenceModel.get(), key=repr) for m in models]
    assert first == second
    # what else was asked for is done with this model
    assert "string errors" in result.stdout
    assert "\na\t" in result.stdout or "failed to convert" in result.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX pipes")
def test_failed_training_with_closed_output(g2p, lexicon):
    "Ctrl-C also ends tee in: g2p.py ... 2>&1 | tee log"
    replaceOutput = "r, w = os.pipe(); os.close(r); os.dup2(w, 1); os.dup2(w, 2); raise KeyboardInterrupt"
    result = runFailing(g2p, "import os; " + replaceOutput, "--train", lexicon, "-i", 0, "-I", 5, "--write-model", "model")
    assert result.returncode != 0
    assert modelio.loadModel(g2p.path("model"))


def test_failed_training_without_a_model(g2p, lexicon):
    result = runFailing(g2p, "raise MemoryError", "--train", lexicon, "-i", 3, "-I", 5, "--write-model", "model")
    assert result.returncode == 1
    assert "training was not completed, no model was written" in result.stderr
    assert os.listdir(g2p.cwd) == []


def test_exit_during_training(g2p, lexicon):
    result = runFailing(g2p, "sys.exit(7)", "--train", lexicon, "-i", 1, "-I", 5, "--write-model", "model")
    assert result.returncode == 7
    assert os.listdir(g2p.cwd) == []


@pytest.mark.parametrize("minIterations, outcome", [(1, "written to resumed"), (4, "no model was written")])
def test_failed_training_after_resuming(g2p, lexicon, minIterations, outcome):
    options = ["--train", lexicon, "--devel", lexicon, "-i", minIterations, "-I", 5]
    runFailing(g2p, "raise MemoryError", *options, "--checkpoint", "--write-model", "model")
    resume = ["--resume-from-checkpoint", "model-cp1", "--write-model", "resumed"]
    result = runFailing(g2p, "raise MemoryError", *(resume + options))
    assert result.returncode == 1
    assert outcome in result.stderr
    assert "training sample" not in result.stdout  # no new training after the failed one
    assert os.path.exists(g2p.path("resumed")) == (minIterations == 1)
    # the checkpoint from before the failure is good
    g2p.check(*resume)


def test_interrupted_checkpoint_keeps_the_model(tmp_path, lexicon, monkeypatch):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    template, context = makeTemplate(lexicon, str(tmp_path / "cp%d"))
    save = sequitur.saveCheckpoint

    def interrupt(state, fname):
        if context.iteration == 3:
            raise KeyboardInterrupt
        save(state, fname)

    monkeypatch.setattr(sequitur, "saveCheckpoint", interrupt)
    try:
        template.run(context)
    except KeyboardInterrupt:  # would end pytest
        pytest.fail("the model is lost")
    assert context.isFailed
    assert context.bestModel is not None
    monkeypatch.undo()
    template.run(context)
    assert not context.isFailed


def test_resuming_a_checkpoint_of_an_older_version(tmp_path, lexicon, monkeypatch):
    monkeypatch.setattr(sequitur.misc, "cputime", iter(range(10**6)).__next__)
    template, context = makeTemplate(lexicon, str(tmp_path / "cp%d"))
    context.isConverged, context.bestModel = True, "best"
    assert "isFailed" not in vars(context)
    template.checkpoint(context)
    context = sequitur.ModelTemplate.resumeContext(str(tmp_path / "cp0"))
    assert context.bestModel == "best" and not context.isFailed


def test_self_test_without_training(g2p, released_model, lexicon):
    assert "string errors" in g2p.check("--model", released_model, "--devel", lexicon, "--self-test")


# ---------------------------------------------------------------------------
# input checks of the extension


@pytest.mark.parametrize(
    "multigram, error",
    [
        (((1,) * 9, (3,)), ValueError),
        (((3,), (1,) * 9), ValueError),
        (((-1,), ()), ValueError),
        (((2**70,), ()), ValueError),
        ((("a",), ()), TypeError),
        ((None, ()), TypeError),
        (((1,), (2,), (3,)), TypeError),
        (5, TypeError),
    ],
)
def test_bad_multigram(multigram, error):
    with pytest.raises(error):
        sequitur_.MultigramInventory().index(multigram)


@pytest.mark.parametrize("index", [0, 2, 10**8])
def test_multigram_index_out_of_range(index):
    inventory = sequitur_.MultigramInventory()
    assert inventory.index(((1,), (2,))) == 1
    assert inventory.symbol(1) == ((1,), (2,))
    with pytest.raises(Exception):
        inventory.symbol(index)


@pytest.mark.parametrize(
    "item, error",
    [
        (5, TypeError),
        (([1], 1, 0.5), TypeError),
        ((("a",), 1, 0.5), TypeError),
        (((), "a", 0.5), TypeError),
        (((), 1, "a"), TypeError),
        (((0,), 1, 0.5), ValueError),
        (((2**32,), 1, 0.5), (ValueError, OverflowError)),
        (((-1,), 1, 0.5), OverflowError),
        (((), 2**32, 0.5), (ValueError, OverflowError)),
        (((), 2**31, 0.5), ValueError),
        (((1,) * 65535, 1, 0.5), ValueError),
    ],
)
def test_bad_sequence_model_leaves_the_old_one(item, error):
    model = sequitur_.SequenceModel()
    model.set([((), None, 1.0), ((), 1, 0.5), ((1,), 1, 0.25)])
    before = model.get()
    with pytest.raises(error):
        model.set([((), 1, 0.5), item])
    assert model.get() == before


def test_longest_possible_history():
    model = sequitur_.SequenceModel()
    model.set([((), None, 1.0), ((1,) * 65534, 1, 0.5)])
    history = model.initial()
    for i in range(3):
        history = model.advanced(history, 1)
    assert model.historyAsTuple(history) == (1, 1, 1)


def test_advanced_finds_the_longest_known_history():
    rng = random.Random(1)
    sequences = [tuple(rng.choice((1, 2, 3)) for _ in range(length)) for length in (1, 2, 5, 15, 16, 17, 100)]
    histories = {sequence[:i] for sequence in sequences for i in range(len(sequence) + 1)}
    known = {history[i:] for history in histories for i in range(len(history) + 1)}
    model = sequitur_.SequenceModel()
    model.set([(history, None, 1.0) for history in sorted(histories)])

    def check(history, expected, token):
        history = model.advanced(history, token)
        expected += (token,)
        while expected not in known:
            expected = expected[1:]
        assert model.historyAsTuple(history) == expected
        return history, expected

    # following a sequence leads to long histories, and other tokens back to short ones
    for sequence in sequences * 2:
        history, expected = model.initial(), ()
        for token in sequence:
            for other in 1, 2, 3, 4:
                check(history, expected, other)
            history, expected = check(history, expected, token)
        assert expected == sequence
    # different histories of the same length directly after each other
    states = [(model.initial(), ())]
    for _ in range(4):
        states = [check(history, expected, token) for history, expected in states for token in (1, 2, 3)]
        for token in 1, 2, 3:
            for history, expected in states:
                check(history, expected, token)


def test_align():
    assert sequitur_.align("abc", "abd")[1] == 1
    assert sequitur_.align((1, 2, 3), [2, 3, 4]) == ([(1, None), (2, 2), (3, 3), (None, 4)], 2)
    assert sequitur_.align((), ()) == ([], 0)
    for args in [(None, ()), ((), None)]:
        with pytest.raises(TypeError):
            sequitur_.align(*args)

    class Incomparable:
        def __eq__(self, other):
            raise KeyError("from __eq__")

    with pytest.raises(KeyError):
        sequitur_.align([Incomparable()], [1])


# ---------------------------------------------------------------------------
# search


def bestVariants(model, word, n=10):
    "list of (log likelihood, phonemes)"
    translator = sequitur.Translator(model)
    context = translator.nBestInit(word)
    result = []
    for i in range(n):
        logLik, phonemes = translator.nBestNext(context)
        result.append((logLik, " ".join(phonemes)))
    return result


def test_using_a_model_does_not_change_it(loaded, entries):
    word, phonemes = entries[0]
    phonemes = tuple(phonemes.split())
    left, right = loaded.sequitur.leftInventory, loaded.sequitur.rightInventory
    before = list(left.list), list(right.list), loaded.sequitur.symbols()

    translator = sequitur.Translator(loaded)
    for unknown in ["0", "01", word + "0", "0" + word]:
        for method in translator, translator.firstBestJoint, translator.nBestInit:
            with pytest.raises(translator.TranslationFailure, match="^translation failed$"):
                method(unknown)
    assert translator(word) == phonemes

    segmenter = sequitur.Segmenter(loaded)
    for unknown in [(word + "0", phonemes), (word, phonemes + ("0",))]:
        with pytest.raises(segmenter.SegmentationFailure, match="^final node not reachable$"):
            segmenter.firstBestJoint(*unknown)
    segmenter.firstBestJoint(word, phonemes)

    assert (left.list, right.list, loaded.sequitur.symbols()) == before


def test_variants_are_the_same_as_before(loaded, entries):
    "data/variants.txt was written by the old code (686066c). Do not regenerate."
    expected = {}
    with open(os.path.join(HERE, "data", "variants.txt"), encoding="utf-8") as f:
        for line in f:
            word, logLik, phonemes = line.rstrip("\n").split("\t")
            expected.setdefault(word, []).append((float(logLik), phonemes))
    assert set(expected) == {word for word, phonemes in entries}
    for word in expected:
        actual = bestVariants(loaded, word)
        scores = [logLik for logLik, phonemes in expected[word]]
        assert [logLik for logLik, phonemes in actual] == pytest.approx(scores)
        # The order of equally good variants depends on the C++ library, and so
        # does the choice among those that tie for the last place.
        last = scores[-1] + 1e-4
        assert sorted(p for l, p in actual if l > last) == sorted(p for l, p in expected[word] if l > last)


def test_translator_works_after_a_failure(translator):
    good, bad = [1], [1, 9999]
    expected = translator(good)
    for method in (translator, translator.nBestInit):
        with pytest.raises(RuntimeError, match="translation failed"):
            method(bad)
        translator.setStackLimit(0)
        with pytest.raises(RuntimeError, match="stack size limit exceeded"):
            method(good)
        translator.setStackLimit(2**31 - 1)
        assert translator(good) == expected


def test_translator_without_inventory(loaded):
    translator = sequitur_.Translator()
    translator.setSequenceModel(loaded.sequenceModel)
    with pytest.raises(RuntimeError):
        translator([1, 2, 3])


def test_viterbi_with_impossible_multigrams(loaded):
    "Without a development set the back-off weight can be zero."
    model = sequitur.SequenceModel.SequenceModel()
    impossible = 1e11
    model.set([(h, p, impossible if p is None else score) for h, p, score in loaded.sequenceModel.get()])
    model.setInitAndTerm(loaded.sequitur.term, loaded.sequitur.term)
    builder = sequitur_.EstimationGraphBuilder()
    builder.addSizeTemplate(1, 1)
    builder.setSequenceModel(loaded.sequitur.inventory, model)
    graph = builder.create([1, 1], [5, 5])
    evidence = sequitur_.EvidenceStore()
    evidence.setSequenceModel(model)
    viterbi = sequitur_.ViterbiAccumulator()
    viterbi.setTarget(evidence)

    logLik, joint = viterbi.segment(graph)
    assert logLik == viterbi.logLik(graph) == pytest.approx(-70839641853, abs=1e4)  # impossible, but only once
    symbol = loaded.sequitur.inventory.symbol
    assert [symbol(q) for q in joint[:-1]] == [((1,), (5,))] * 2
    assert joint[-1] == loaded.sequitur.term
    viterbi.accumulate(graph, 1.0)
    assert evidence.total() == pytest.approx(3.0)


def makeGraph(model):
    builder = sequitur_.EstimationGraphBuilder()
    builder.addSizeTemplate(1, 1)
    builder.setSequenceModel(model.sequitur.inventory, model.sequenceModel)
    return builder.create([1], [1])


def test_none_is_not_accepted_as_object(loaded):
    graph = makeGraph(loaded)
    evidence = sequitur_.EvidenceStore()
    for function, args in [
        (sequitur_.Translator().setSequenceModel, (None,)),
        (sequitur_.Translator().nBestNext, (None,)),
        (sequitur_.Accumulator().logLik, (None,)),
        (sequitur_.EstimationGraphBuilder().setSequenceModel, (None, loaded.sequenceModel)),
        (evidence.setSequenceModel, (None,)),
    ]:
        with pytest.raises(TypeError, match="must not be None"):
            function(*args)
    for accumulator in (sequitur_.Accumulator, sequitur_.ViterbiAccumulator, sequitur_.OneForAllAccumulator):
        with pytest.raises(RuntimeError):  # no target set
            accumulator().accumulate(graph, 1.0)
    # no model set
    translator = sequitur.Translator(loaded)
    for function, args in [
        (sequitur_.EstimationGraphBuilder().create, ([1], [1])),
        (sequitur_.EstimationGraphBuilder().update, (graph,)),
        (sequitur_.EvidenceStore().makeSequenceModelEstimator, ()),
        (sequitur_.Translator().nBestNext, (translator.nBestInit("и"),)),
    ]:
        with pytest.raises(RuntimeError):
            function(*args)
    with pytest.raises(AttributeError):  # an empty graph would be useless
        sequitur_.EstimationGraph()


def test_invalid_history(loaded):
    with pytest.raises(ValueError, match="invalid history"):
        loaded.sequenceModel.historyAsTuple(0)


def test_bad_weight(loaded):
    evidence = sequitur_.EvidenceStore()
    evidence.setSequenceModel(loaded.sequenceModel)
    accumulator = sequitur_.Accumulator()
    accumulator.setTarget(evidence)
    with pytest.raises((TypeError, ValueError)):
        accumulator.accumulate(makeGraph(loaded), "much")


# ---------------------------------------------------------------------------
# lifetime of objects


def test_translator_keeps_its_model(released_model):
    model = modelio.loadModel(released_model)
    translator = sequitur.Translator(model)
    expected = translator.firstBest("и")
    model.strip()  # replaces model.sequenceModel
    others = [modelio.loadModel(released_model) for i in range(20)]
    assert translator.firstBest("и") == expected
    del others


def test_objects_keep_what_they_refer_to(released_model):
    "Everything but the last object of each step is released."

    def estimator():
        model = modelio.loadModel(released_model)
        builder = sequitur_.EstimationGraphBuilder()
        builder.addSizeTemplate(1, 1)
        builder.setSequenceModel(model.sequitur.inventory, model.sequenceModel)
        evidence = sequitur_.EvidenceStore()
        evidence.setSequenceModel(model.sequenceModel)
        accumulator = sequitur_.Accumulator()
        accumulator.setTarget(evidence)
        del model, evidence
        graph = builder.create([1], [1])
        builder.update(graph)
        del builder
        others = [modelio.loadModel(released_model) for i in range(5)]
        accumulator.accumulate(graph, 1.0)
        del others
        return accumulator._references.makeSequenceModelEstimator()

    result = estimator()
    others = [modelio.loadModel(released_model) for i in range(5)]
    model = sequitur_.SequenceModel()
    result.makeSequenceModel(model, 10.0, [0.0])
    assert model.get()
    del others


def test_very_long_word(released_model):
    "used to overflow the stack, a small stack shows it earlier"
    script = """
import sys, threading
from sequitur_g2p import modelio, sequitur
translator = sequitur.Translator(modelio.loadModel(sys.argv[1]))
def run():
    print(len(translator.firstBest("и" * 100000)[1]))
threading.stack_size(2**20)
thread = threading.Thread(target=run)
thread.start()
thread.join()
"""
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", script, released_model], stdout=subprocess.PIPE)
    assert result.returncode == 0
    assert result.stdout.split() == [b"100000"]


# ---------------------------------------------------------------------------
# memory


def test_failed_calls_release_their_arguments(loaded):
    evidence = sequitur_.EvidenceStore()
    evidence.setSequenceModel(loaded.sequenceModel)
    accumulator = sequitur_.Accumulator()
    accumulator.setTarget(evidence)
    accumulator.accumulate(makeGraph(loaded), 1.0)
    estimator = evidence.makeSequenceModelEstimator()
    target = sequitur_.SequenceModel()

    noDiscounts = numpy.zeros(0)
    badItem = (tuple(range(1, 5)), "a", 0.5)
    before = sys.getrefcount(noDiscounts), sys.getrefcount(badItem)
    for i in range(10):
        with pytest.raises(RuntimeError):
            estimator.makeSequenceModel(target, 10.0, noDiscounts)
        with pytest.raises(TypeError):
            target.set([badItem])
    assert (sys.getrefcount(noDiscounts), sys.getrefcount(badItem)) == before


MEMORY_PROLOGUE = """
import resource, sys
from sequitur_g2p import modelio, sequitur_

def usage():
    "peak memory in megabytes"
    if sys.platform == "linux":
        # ru_maxrss would include the peak of the parent process
        with open("/proc/self/status") as f:
            return [int(line.split()[1]) for line in f if line.startswith("VmHWM")][0] / 2.0**10
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (2.0**20 if sys.platform == "darwin" else 2.0**10)

model = modelio.loadModel(sys.argv[1])
translator = sequitur_.Translator()
translator.setMultigramInventory(model.sequitur.inventory)
translator.setSequenceModel(model.sequenceModel)

def attempt(function, *args):
    try:
        function(*args)
    except (RuntimeError, TypeError):
        pass

def growth(action, warmUp, n):
    for i in range(warmUp): action()
    before = usage()
    for i in range(n): action()
    print(usage() - before)
"""

LEAKS = {
    "failed variants": """
growth(lambda: attempt(translator.nBestInit, [1, 9999]), 1000, 100000)
""",
    # every model has its own history addresses, so no search state repeats
    "search states": """
state, models = model.sequenceModel.__getstate__(), []
def action():
    models.append(sequitur_.SequenceModel())
    models[-1].setInitAndTerm(state[0], state[1])
    models[-1].set([item for item in state[2] if not item[0]])
    translator.setSequenceModel(models[-1])
    attempt(translator, [1] * 5000 + [9999])
growth(action, 5, 200)
""",
}


@pytest.mark.skipif(sys.platform == "win32", reason="needs the resource module")
@pytest.mark.parametrize("name", sorted(LEAKS))
def test_memory_does_not_grow(released_model, name, tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", MEMORY_PROLOGUE + LEAKS[name], released_model],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        cwd=str(tmp_path),
        timeout=300,
    )
    assert result.returncode == 0, result.stderr
    assert float(result.stdout) < 15
