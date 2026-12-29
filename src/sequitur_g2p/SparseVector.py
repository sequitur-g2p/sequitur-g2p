"""
Sparse vectors with integer keys, stored in ascending order of the keys.

This is a NumPy version of the extension module SparseVector.pyx, which was
part of the repository until 2024 (see commit 15d068f).
"""

__author__ = "Maximilian Bisani"
__version__ = "$LastChangedRevision: 1667 $"
__date__ = "$LastChangedDate: 2007-06-02 16:32:35 +0200 (Sat, 02 Jun 2007) $"
__copyright__ = "Copyright (c) 2004-2005  RWTH Aachen University"
__license__ = """
This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License Version 2 (June
1991) as published by the Free Software Foundation.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program; if not, you will find it at
http://www.gnu.org/licenses/gpl.html, or write to the Free Software
Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110,
USA.

Should a provision of no. 9 and 10 of the GNU General Public License
be invalid or become invalid, a valid provision is deemed to have been
agreed upon which comes closest to what the parties intended
commercially. In any case guarantee/warranty shall be limited to gross
negligent actions or intended actions or fraudulent concealment.
"""

import operator

import numpy as num

# also the file format, compatible with the extension module
_Size = num.dtype("i4")
_Item = num.dtype([("key", "i4"), ("value", "f8")], align=True)


class SparseVector(object):
    """
    Immutable.  Missing keys have the value 0.0, but iterating and size only
    consider the keys that are present.
    """

    __slots__ = ["keys", "values"]

    def __init__(self, keys, values):
        "keys must be unique and in ascending order, see sparse()"
        self.keys = keys
        self.values = values

    @property
    def size(self):
        return len(self.keys)

    def __copy__(self):
        return SparseVector(self.keys, self.values)

    def __eq__(self, othr):
        if not isinstance(othr, SparseVector):
            return NotImplemented
        return num.array_equal(self.keys, othr.keys) and num.array_equal(self.values, othr.values)

    __hash__ = None

    def __repr__(self):
        return "sparse(%r)" % list(self)

    def __bool__(self):
        return len(self.keys) > 0

    def __iter__(self):
        return zip(self.keys.tolist(), self.values.tolist())

    def find(self, key):
        i = int(self.keys.searchsorted(key))
        if i < len(self.keys) and self.keys[i] == key:
            return i
        return None

    def __contains__(self, key):
        return self.find(key) is not None

    def __getitem__(self, key):
        i = self.find(key)
        if i is None:
            return 0.0
        return float(self.values[i])

    def __add__(self, othr):
        if not isinstance(othr, SparseVector):
            return NotImplemented
        return sumSparse([self, othr])

    def __mul__(self, factor):
        return SparseVector(self.keys, self.values * float(factor))

    def __truediv__(self, den):
        return SparseVector(self.keys, self.values / float(den))

    def sum(self):
        return float(self.values.sum())

    def threshold(self, minValue):
        "Drop all items with a smaller value."
        selected = self.values >= minValue
        return SparseVector(self.keys[selected], self.values[selected])


def sparse(seq):
    "Make a SparseVector from (key, value) pairs in any order."
    if type(seq) is SparseVector:
        return seq
    keys, values = [], []
    for item in seq:
        if isinstance(item, str):
            raise TypeError("(key, value) pair expected", item)
        key, value = item
        keys.append(operator.index(key))
        if isinstance(value, str):
            raise TypeError("number expected", value)
        values.append(value)
    keys = num.array(keys, dtype=_Item["key"])
    values = num.array(values, dtype=_Item["value"])
    order = keys.argsort(kind="stable")
    keys, values = keys[order], values[order]
    duplicates = keys[1:][keys[1:] == keys[:-1]]
    if len(duplicates):
        raise ValueError("duplicate key encountered", int(duplicates[0]))
    return SparseVector(keys, values)


def sumSparse(svs):
    for sv in svs:
        if not isinstance(sv, SparseVector):
            raise TypeError("SparseVector expected", sv)
    if len(svs) == 0:
        return sparse([])
    if len(svs) == 1:
        return svs[0]
    keys = num.concatenate([sv.keys for sv in svs])
    if len(keys) == 0:
        return svs[0]
    values = num.concatenate([sv.values for sv in svs])
    order = keys.argsort(kind="stable")
    keys, values = keys[order], values[order]
    starts = num.flatnonzero(num.concatenate([[True], keys[1:] != keys[:-1]]))
    return SparseVector(keys[starts], num.add.reduceat(values, starts))


def leftJoinInterpolateAndAddOneSparse(aa, scale, bb, extraKey, extraValue):
    """
    aa[k] + scale * bb[k] for all k in aa, and extraValue for extraKey, which
    has to be smaller than all keys of aa.
    """
    if aa and aa.keys[0] <= extraKey:
        raise ValueError("extra key must come first", extraKey)
    values = aa.values.copy()
    if bb:
        i = bb.keys.searchsorted(aa.keys)
        i[i == len(bb.keys)] = 0
        found = bb.keys[i] == aa.keys
        values[found] += scale * bb.values[i[found]]
    return SparseVector(
        num.concatenate([num.array([extraKey], dtype=aa.keys.dtype), aa.keys]),
        num.concatenate([[float(extraValue)], values]),
    )


def dump(sv, file):
    items = num.zeros(sv.size, dtype=_Item)
    items["key"] = sv.keys
    items["value"] = sv.values
    file.write(num.array(sv.size, dtype=_Size).tobytes())
    file.write(items.tobytes())


def load(file):
    def read(dtype, n):
        data = file.read(n * dtype.itemsize)
        if len(data) != n * dtype.itemsize:
            raise ValueError("unexpected end of file")
        return num.frombuffer(data, dtype=dtype)

    items = read(_Item, int(read(_Size, 1)[0]))
    return SparseVector(items["key"].copy(), items["value"].copy())
