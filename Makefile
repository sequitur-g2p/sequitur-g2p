default:	build

PYTHON	?= python3

build:
	$(PYTHON) setup.py build
build-py:
	$(PYTHON) setup.py build_py

.PHONY:	build test

# needs the package to be installed, e.g. with "pip install ."
test:
	pytest

INSTALL_TARGET = $(HOME)/sr/lib-$(ARX)

install: build
	umask 022; \
	$(PYTHON) setup.py install --skip-build --home $(INSTALL_TARGET)

clean:
	rm -f *~
	rm -rf build dist src/sequitur_g2p.egg-info
	rm -f *.pyc
	rm -f SparseVector.c
	rm -f src/sequitur_g2p/sequitur_.py src/sequitur_g2p/sequitur_wrap.cpp src/sequitur_g2p/_sequitur_*.so

# ---------------------------------------------------------------------------

TARGETS	= \
	_sequitur_.so sequitur_.py	\
	Evaluation.py  Minimization.py SequenceModel.py sequitur.py g2p.py \
	misc.py tool.py
