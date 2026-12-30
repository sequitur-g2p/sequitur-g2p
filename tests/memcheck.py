"""
Evaluate the reports of AddressSanitizer and LeakSanitizer, see memcheck.sh.

Python itself never frees some of its memory, therefore only leaks that were
allocated through the extension count.
"""

import glob
import os
import re
import sys

OURS = re.compile(r"_sequitur_|sequitur_g2p/")
# objects that SWIG creates once per process, when the module is imported
IGNORED = re.compile(r"\bSWIG_mod_exec\b|\bSWIG_init\b|\bPyInit__sequitur_\b")


def main(directory):
    reports = sorted(glob.glob(os.path.join(directory, "report.*")))
    problems = set()
    nIgnored = 0
    for fname in reports:
        with open(fname, errors="replace") as f:
            text = f.read()
        if "ERROR: AddressSanitizer" in text:
            problems.add(text)
            continue
        for block in text.split("\n\n"):
            if not re.search(r"(Direct|Indirect) leak of", block) or not OURS.search(block):
                continue
            if IGNORED.search(block):
                nIgnored += 1
            else:
                # without addresses, so that equal leaks are shown only once
                problems.add(re.sub(r"0x[0-9a-f]+|==\d+==", "", block).strip())
    for problem in sorted(problems):
        print(problem, end="\n\n")
    print("%d reports, %d problems, %d ignored leaks of SWIG" % (len(reports), len(problems), nIgnored))
    if not nIgnored:
        # These always exist. Without them the leak detection did not work.
        print("error: leak detection does not work with this build of Python")
        return 1
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
