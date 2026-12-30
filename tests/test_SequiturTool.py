"Tests of splitting a sample into training and development sample."

import io
import optparse
import random

import pytest

from sequitur_g2p import SequiturTool
from sequitur_g2p.SequiturTool import group_by_orth, partition_sample

SAMPLE = [(tuple(word), (word.upper(),)) for word in "one two three four five six seven eight nine ten".split()]


def heldOut(*args, **kwargs):
    return ["".join(left) for left, right in partition_sample(SAMPLE, *args, **kwargs)[1]]


def test_split_is_the_same_everywhere():
    "The words must not change with the platform or the version of Python."
    assert heldOut(0.3) == ["six", "four", "eight"]
    assert heldOut(0.3, seed=2) == ["one", "ten", "three"]
    assert heldOut(0.3, seed=-2) == ["six", "four", "one"]


def test_split_does_not_depend_on_the_order_of_the_sample():
    sample = SAMPLE + [(left, ("variant",)) for left, right in SAMPLE]
    assert partition_sample(sample[::-1]) == partition_sample(sample)


def test_split_keeps_variants_together():
    sample = SAMPLE + SAMPLE + [(left, ("variant",)) for left, right in SAMPLE]
    train, devel = partition_sample(sample, 0.3)
    assert sorted(train + devel) == sorted(sample)
    assert len(devel) == 9
    assert not set(left for left, right in train) & set(left for left, right in devel)


def test_global_random_state_is_not_touched():
    random.seed(5)
    state = random.getstate()
    list(group_by_orth(SAMPLE))
    assert random.getstate() == state


@pytest.mark.parametrize("seed", [None, "x", 1])
def test_seed_of_a_program_with_its_own_options(tmp_path, seed):
    options = optparse.Values(
        {"trainSample": "train", "develSample": "20%", "testSample": None, "observeTest": None, "seed": seed}
    )
    log = io.StringIO()
    sample = [(tuple("ab%d" % i), ("x",)) for i in range(10)]
    tool = SequiturTool.Tool(options, lambda name: sample, log)
    tool.loadSamples()
    assert len(tool.trainSample) == 8 and len(tool.develSample) == 2
    assert "seed %s\n" % seed in log.getvalue()
