import types

import numpy as np
import pytest

from sequitur_g2p.SequiturTool import parseDiscount
from sequitur_g2p.sequitur import FixedDiscounts, StaticDiscounts


@pytest.mark.parametrize(
    "makeAdjuster",
    [lambda d: StaticDiscounts(None, None, d, False), FixedDiscounts],
    ids=["static", "fixed"],
)
def test_discount_is_extended_to_higher_order(makeAdjuster):
    adjuster = makeAdjuster([0.1, 0.2])
    context = types.SimpleNamespace(log=None)
    # as in training, the previous model still refers to its discounts
    previous = adjuster.adjust(context, None, 1)
    extended = adjuster.adjust(context, None, 3)
    np.testing.assert_array_equal(extended, [0.1, 0.2, 0.2, 0.2])
    np.testing.assert_array_equal(previous, [0.1, 0.2])


@pytest.mark.parametrize(
    "text, expected",
    [
        ("0", [0.0]),
        ("0.1", [0.1]),
        ("0.1,0.2", [0.1, 0.2]),
        ("[0.1, 0.2]", [0.1, 0.2]),
        ("(0.1, 1)", [0.1, 1.0]),
    ],
)
def test_parse_discount(text, expected):
    assert parseDiscount(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "[]", "-0.1", "1e999", "[[1]]", "__import__('os').getcwd()"])
def test_parse_discount_rejects(text):
    with pytest.raises(ValueError):
        parseDiscount(text)
