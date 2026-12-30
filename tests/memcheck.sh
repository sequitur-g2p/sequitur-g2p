#!/bin/bash
# Run the tests with AddressSanitizer and LeakSanitizer (Linux and gcc only).
#
#   pip install setuptools wheel pytest 'numpy>=2' swig
#   tests/memcheck.sh [pytest arguments]
#
# Known to work in the Docker image python:3.12-bookworm, not with every build
# of Python. In a container LeakSanitizer needs --cap-add SYS_PTRACE.
#
# Installs an instrumented build of the extension into the current environment.
# Fails on invalid memory access and on leaks that involve the extension.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cp -R "$root" "$work/source"
rm -rf "$work/source/build"
flags="-fsanitize=address -fno-omit-frame-pointer -g -O1 -D_GLIBCXX_ASSERTIONS"
CFLAGS="$flags" CXXFLAGS="$flags" \
LDFLAGS="-fsanitize=address" \
    pip install --no-build-isolation --no-deps --force-reinstall "$work/source"

extension=$(cd "$work" && python -c 'import importlib.util as u; print(u.find_spec("sequitur_g2p._sequitur_").origin)')
if ! nm -D "$extension" | grep -q __asan_report_; then
    echo "error: $extension is not instrumented" >&2
    exit 1
fi

# The growth tests measure the size of the process, which means nothing here.
mkdir "$work/reports"
status=0
LD_PRELOAD="$(gcc -print-file-name=libasan.so) $(gcc -print-file-name=libstdc++.so)" \
PYTHONMALLOC=malloc \
ASAN_OPTIONS="detect_leaks=1:exitcode=0:log_path=$work/reports/report" \
    pytest "$root/tests" -k "not memory_does_not_grow" "$@" || status=$?

python "$root/tests/memcheck.py" "$work"/reports || status=1
exit $status
