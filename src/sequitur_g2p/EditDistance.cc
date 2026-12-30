/*
 * $Id: EditDistance.cc 1667 2007-06-02 14:32:35Z max $
 *
 * Copyright (c) 2004-2005  RWTH Aachen University
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License Version 2 (June
 * 1991) as published by the Free Software Foundation.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program; if not, you will find it at
 * http://www.gnu.org/licenses/gpl.html, or write to the Free Software
 * Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110,
 * USA.
 *
 * Should a provision of no. 9 and 10 of the GNU General Public License
 * be invalid or become invalid, a valid provision is deemed to have been
 * agreed upon which comes closest to what the parties intended
 * commercially. In any case guarantee/warranty shall be limited to gross
 * negligent actions or intended actions or fraudulent concealment.
 */

#include "Assertions.hh"
#include <vector>
#include <iostream>
#include <new>

struct Hyp {
    int cost;
    size_t pre_i, pre_j;
    Hyp() {};
    Hyp(int _cost, int _pre_i, int _pre_j) : cost(_cost), pre_i(_pre_i), pre_j(_pre_j) {}
};

static PyObject *align(PyObject *args) {
  PyObject *argA = 0, *argB = 0;
  if (!PyArg_ParseTuple(args, "OO", &argA, &argB)) return NULL;
  // tuples cannot change while their items are compared
  PythonReference refA(PySequence_Tuple(argA));
  if (!refA.get()) return NULL;
  PythonReference refB(PySequence_Tuple(argB));
  if (!refB.get()) return NULL;
  PyObject *a = refA.get(), *b = refB.get();
  size_t len_a = PyTuple_GET_SIZE(a);
  size_t len_b = PyTuple_GET_SIZE(b);

  std::vector< std::vector<Hyp> > D(len_a + 1, std::vector<Hyp>(len_b + 1));
  int c;
  D[0][0] = Hyp(0, 0, 0);
  for (size_t j = 1 ; j <= len_b ; ++j) {
    c = D[0][j-1].cost;
    c += 1; // del_cost(b[j-1])
    D[0][j] = Hyp(c, 0, j-1);
  }

  for (size_t i = 1 ; i <= len_a ; ++i) {
    PyObject *ai = PyTuple_GET_ITEM(a, i-1);

    c = D[i-1][0].cost;
    c += 1; // ins_cost(ai);
    D[i][0] = Hyp(c, i-1, 0);

    for (size_t j = 1 ; j <= len_b ; ++j) {
      int isEqual = PyObject_RichCompareBool(ai, PyTuple_GET_ITEM(b, j-1), Py_EQ);
      if (isEqual < 0) return NULL;

      c = D[i][j-1].cost;
      c += 1; // del_cost(bj)
      D[i][j] = Hyp(c, i, j-1);

      c = D[i-1][j].cost;
      c += 1; // ins_cost(ai])
      if (c < D[i][j].cost)
        D[i][j] = Hyp(c, i-1, j);

      c = D[i-1][j-1].cost;
      c += isEqual ? 0 : 1; // sub_cost(ai, bj)
      if (c < D[i][j].cost)
        D[i][j] = Hyp(c, i-1, j-1);
    }
  }

  // traceback
  PyObject *alignment = PyList_New(0);
  size_t i = len_a;
  size_t j = len_b;
  while (i > 0 || j > 0) {
    Hyp &h(D[i][j]);
    //        alignment.append((a[pi:i], b[pj:j]))
    PyObject *p = 0;
    if (h.pre_i == i-1 && h.pre_j == j) {
      p = Py_BuildValue("(O,O)",
          PyTuple_GET_ITEM(a, h.pre_i),
          Py_None);
    } else if (h.pre_i == i && h.pre_j == j-1) {
      p = Py_BuildValue("(O,O)",
          Py_None,
          PyTuple_GET_ITEM(b, h.pre_j));
    } else if (h.pre_i == i-1 && h.pre_j == j-1) {
      p = Py_BuildValue("(O,O)",
          PyTuple_GET_ITEM(a, h.pre_i),
          PyTuple_GET_ITEM(b, h.pre_j));
    } else {
      defect();
      return NULL;
    }
    PyList_Append(alignment, p); Py_DECREF(p);
    i = h.pre_i;
    j = h.pre_j;
  }
  PyList_Reverse(alignment);

  PyObject *result = Py_BuildValue("Oi", alignment, D[len_a][len_b].cost);
  Py_DECREF(alignment);
  return result;
}

/** This is not a SWIG wrapper, therefore it has to handle C++ exceptions itself. */
PyObject *python_align(PyObject *self, PyObject *args) {
  try {
    return align(args);
  } catch (const std::bad_alloc&) {
    return PyErr_NoMemory();
  } catch (const std::exception &e) {
    PyErr_SetString(PyExc_RuntimeError, e.what());
    return NULL;
  }
}
