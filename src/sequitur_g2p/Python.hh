/*
 * $Id:$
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

#ifndef _PYTHON_HH
#define _PYTHON_HH

#include <Python.h>

class PythonException {
public:
    PyObject *type_;
    const char *message_;
public:
    PythonException(PyObject *type, const char *message) :
        type_(type), message_(message) {}
};

class ExistingPythonException {};

/** Owns a reference to a Python object, or NULL. */
class PythonReference {
    PyObject *object_;
    PythonReference(const PythonReference&);
    PythonReference &operator=(const PythonReference&);
public:
    explicit PythonReference(PyObject *newReference) : object_(newReference) {}
    ~PythonReference() { Py_XDECREF(object_); }
    PyObject *get() const { return object_; }
};

#endif // _PYTHON_HH
