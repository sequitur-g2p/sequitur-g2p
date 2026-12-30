#!/usr/bin/env python3
"""
Releases a new version:

    ./release.py              next version, e.g. 1.0.1668.31 after 1.0.1668.30
    ./release.py 1.1.0        this version
    ./release.py --dry-run    only check and show what would happen

It writes the version to pyproject.toml and CHANGES, commits and tags
that, and pushes both to master.  GitHub Actions then tests and builds
everything, uploads it to PyPI and creates the release on GitHub.  The script
waits for that.  If it was interrupted, run it again with the same version.

The section "Unreleased" at the top of CHANGES, if there is one, becomes the
description of the release.  Needs git, and gh with permission to push.
"""

import argparse
import datetime
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPOSITORY = "sequitur-g2p/sequitur-g2p"
URL = "https://github.com/%s.git" % REPOSITORY
PYPI = "https://pypi.org/pypi/sequitur-g2p/%s/json"
ROOT = Path(__file__).resolve().parent
MAX_RERUNS = 8
MAX_PROBLEMS = 15
POLL_SECONDS = 60


class ReleaseError(Exception):
    pass


class TemporaryError(ReleaseError):
    "May go away while waiting."


def run(*command, error=ReleaseError):
    try:
        result = subprocess.run(command, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                universal_newlines=True)
    except FileNotFoundError:
        raise ReleaseError("%s is not installed" % command[0])
    if result.returncode:
        raise error("%s failed:\n%s" % (" ".join(command), (result.stderr or result.stdout).strip()))
    return result.stdout.strip()


def git_remote(*args):
    "Runs git with the login of gh, so that no SSH key is needed."
    return run("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", *args)


def gh_api(path):
    return json.loads(run("gh", "api", "repos/%s/%s" % (REPOSITORY, path), error=TemporaryError))


# ---------------------------------------------------------------------------
# versions and files


def parse_version(version):
    if not re.match(r"\d+(\.\d+)+$", version):
        raise ReleaseError("not a version number: %s" % version)
    parts = [int(part) for part in version.split(".")]
    if ".".join(map(str, parts)) != version:
        raise ReleaseError("not a normal version number: %s" % version)
    while parts[-1] == 0 and len(parts) > 1:  # 1.1 and 1.1.0 are the same for pip
        parts.pop()
    return parts


def next_version(version):
    parts = version.split(".")
    return ".".join(parts[:-1] + [str(int(parts[-1]) + 1)])


def current_version(text):
    versions = re.findall(r'^version = "([^"]+)"$', text, re.M)
    if len(versions) != 1:
        raise ReleaseError("cannot find the version in pyproject.toml")
    return versions[0]


def update_changes(text, version, date):
    "Gives the section Unreleased its version, or returns the text unchanged if there is none."
    return re.sub(r"\A\s*Unreleased[ \t]*:?[ \t]*$", "%s: %s" % (date, version), text, count=1, flags=re.M | re.I)


def notes(text, version):
    "What CHANGES says about the version, or an empty string."
    match = re.search(r"^[\d-]+: %s[ \t]*\n(.*?)(?=^\d{4}-\d\d-\d\d:|\Z)" % re.escape(version), text, re.M | re.S)
    return match.group(1).strip() if match else ""


def updated_files(version, date):
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    old, new = ('\nversion = "%s"\n' % v for v in (current_version(project), version))
    changes = (ROOT / "CHANGES").read_text(encoding="utf-8")
    return {"pyproject.toml": project.replace(old, new), "CHANGES": update_changes(changes, version, date)}


# ---------------------------------------------------------------------------
# checks


def is_on_pypi(version):
    try:
        with urllib.request.urlopen(PYPI % version, timeout=30):
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise ReleaseError("cannot ask PyPI: %s" % error)
    except OSError as error:
        raise ReleaseError("cannot ask PyPI: %s" % error)


def remote_ref(ref):
    "The commit that a branch or tag has on GitHub, or None."
    refs = dict(reversed(line.split("\t")) for line in git_remote("ls-remote", URL, ref, ref + "^{}").splitlines())
    return refs.get(ref + "^{}") or refs.get(ref)


def check_working_directory(expected=None):
    "Returns the commit to be released, which must be the master on GitHub, or the given one."
    if run("git", "rev-parse", "--abbrev-ref", "HEAD") != "master":
        raise ReleaseError("switch to the branch master first")
    if run("git", "status", "--porcelain", "--untracked-files=no"):
        raise ReleaseError("there are uncommitted changes")
    head = run("git", "rev-parse", "HEAD")
    if head != (expected or remote_ref("refs/heads/master")):
        raise ReleaseError("the local master differs from master on GitHub, push it or update it with\n"
                           "    git pull --rebase %s master" % URL)
    return head


def latest_run(commit, branch, events=("push",)):
    "The newest run of the workflow for this commit on a branch or tag."
    runs = gh_api("actions/workflows/pypi.yml/runs?head_sha=%s&per_page=100" % commit)["workflow_runs"]
    runs = [r for r in runs if r["head_branch"] == branch and r["event"] in events]
    return max(runs, key=lambda r: r["id"]) if runs else None


def failed_jobs(run_id):
    """
    Returns (jobs that failed, jobs that never got a machine).  GitHub gives up
    if there is no free machine for 15 minutes, which often happens for macOS.
    """
    jobs = gh_api("actions/runs/%d/jobs?per_page=100" % run_id)["jobs"]
    bad = [job for job in jobs if job["conclusion"] not in ("success", "skipped", None)]
    return (
        [job["name"] for job in bad if job["steps"]],
        [job["name"] for job in bad if not job["steps"]],
    )


def check_ci(commit):
    ci = latest_run(commit, "master", ("push", "workflow_dispatch"))
    if ci is None:
        raise ReleaseError("GitHub has not tested this commit of master, start the workflow there")
    if ci["status"] != "completed":
        raise ReleaseError("the tests of master have not finished yet, try again later\n%s" % ci["html_url"])
    if ci["conclusion"] != "success":
        failed, not_started = failed_jobs(ci["id"])
        if ci["conclusion"] != "failure" or failed or not not_started:
            raise ReleaseError("the tests of master failed: %s\n%s" % (", ".join(failed), ci["html_url"]))
        print("Note: there was no machine for %s, that was not tested." % ", ".join(not_started))


def is_released(version, commit):
    "Whether everything was done for a version whose tag is on GitHub."
    ci = latest_run(commit, version)
    if ci is None:  # GitHub deletes old runs
        return is_on_pypi(version)
    return ci["status"] == "completed" and ci["conclusion"] == "success"


# ---------------------------------------------------------------------------


def is_waiting_for_push(version):
    "Whether the last commit is the one made by this script for the version, and has not been pushed."
    return (
        run("git", "log", "-1", "--format=%s") == "Release %s" % version
        and remote_ref("refs/tags/%s" % version) is None
        and run("git", "rev-parse", "HEAD~1") == remote_ref("refs/heads/master")
    )


def commit_release(version, files):
    head = run("git", "rev-parse", "HEAD")
    old = {name: (ROOT / name).read_bytes() for name in files}
    try:
        for name, text in files.items():
            (ROOT / name).write_bytes(text.encode("utf-8"))
        run("git", "commit", "-q", "-m", "Release %s" % version, "--", *files)
    except BaseException:
        if run("git", "rev-parse", "HEAD") == head:
            for name, content in old.items():
                (ROOT / name).write_bytes(content)
        raise


def push_release(version):
    try:
        run("git", "tag", "-f", "-a", "-m", "Release %s" % version, version)
        git_remote("push", "--atomic", URL, "HEAD:refs/heads/master", "refs/tags/%s" % version)
    except ReleaseError as error:
        try:
            is_pushed = remote_ref("refs/tags/%s" % version) is not None
        except ReleaseError:
            raise ReleaseError("%s\n\nIt is unknown whether GitHub got the release. Run this script again as soon as "
                               "there is a connection." % error)
        if is_pushed:
            return
        raise ReleaseError(
            "%s\n\nThe release is only committed locally. Run this script again to continue, or undo it with\n"
            "    git tag -d %s; git reset --keep HEAD~1" % (error, version))


def wait_for_ci(version, commit):
    reruns = 0
    problems = 0
    is_announced = False
    while True:
        try:
            ci = latest_run(commit, version)
            if ci is None:
                raise TemporaryError("GitHub Actions did not start for the tag %s" % version)
            if not is_announced:
                print("Waiting for %s\nThis takes about half an hour." % ci["html_url"], flush=True)
                is_announced = True
            if ci["status"] == "completed":
                if ci["conclusion"] == "success":
                    return
                failed, not_started = failed_jobs(ci["id"])
                # a run that somebody cancelled has the conclusion "cancelled"
                if ci["conclusion"] != "failure" or failed or not not_started or reruns == MAX_RERUNS:
                    raise ReleaseError(
                        '%s: %s\n%s\nIf it was a temporary problem, start the failed jobs again there, and then '
                        '"release.py %s". Otherwise correct it on master, rename its section in CHANGES to '
                        'Unreleased, and release the next version with "release.py %s".' % (
                            ci["conclusion"], ", ".join(failed + not_started), ci["html_url"],
                            version, next_version(version)))
                run("gh", "run", "rerun", str(ci["id"]), "--failed", "--repo", REPOSITORY, error=TemporaryError)
                reruns += 1
                print("There was no machine for %s, trying again." % ", ".join(not_started), flush=True)
            problems = 0
        except TemporaryError:
            problems += 1
            if problems > MAX_PROBLEMS:
                raise
        time.sleep(POLL_SECONDS)


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", nargs="?", help="default: the last number of the current version plus one")
    parser.add_argument("--dry-run", action="store_true", help="only check and show what would happen")
    parser.add_argument("--notes", metavar="VERSION", help="print what CHANGES says about VERSION and stop")
    options = parser.parse_args(args)

    if options.notes:
        print(notes((ROOT / "CHANGES").read_text(encoding="utf-8"), options.notes))
        return

    current = current_version((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    is_committed = is_waiting_for_push(current)
    version = options.version
    if version is None:
        if not is_committed:
            check_working_directory()  # otherwise the current version may be an old one
        commit = remote_ref("refs/tags/%s" % current)
        # without a tag, e.g. if the commit of the script came to master without it
        is_unfinished = not is_released(current, commit) if commit else not is_on_pypi(current)
        version = current if is_unfinished else next_version(current)
    parse_version(version)

    commit = remote_ref("refs/tags/%s" % version)
    if commit:
        if is_released(version, commit):
            print("%s has already been released." % version)
            return
        print("%s has already been pushed." % version)
        if options.dry_run:
            return
    else:
        if is_committed and version != current:
            raise ReleaseError("the release of %s is committed, but not pushed. Run release.py %s to continue, or undo "
                               "it with\n    git tag -d %s; git reset --keep HEAD~1" % (current, current, current))
        if version != current and parse_version(version) <= parse_version(current):
            raise ReleaseError("%s is not newer than %s" % (version, current))
        if is_on_pypi(version):
            raise ReleaseError("%s is already on PyPI" % version)
        if is_committed:
            head = check_working_directory(run("git", "rev-parse", "HEAD"))
            check_ci(run("git", "rev-parse", "HEAD~1"))
            changes = (ROOT / "CHANGES").read_text(encoding="utf-8")
            print("Version %s, already committed\n" % version)
        else:
            head = check_working_directory()
            # if the version is already in pyproject.toml, the tag is from an attempt that did not reach GitHub
            if version != current and run("git", "tag", "--list", version):
                raise ReleaseError("there is a local tag %s, delete it first" % version)
            check_ci(head)
            files = updated_files(version, datetime.date.today().isoformat())
            changes = files["CHANGES"]
            print("Version %s, after %s, from commit %s\n" % (
                version, current, run("git", "log", "-1", "--format=%h %s")))
        print(notes(changes, version) or "(CHANGES has no section Unreleased, only pull requests will be listed)")
        if options.dry_run:
            print("\nAll checks passed, nothing was changed.")
            return
        print("\nA version on PyPI cannot be replaced later.")
        if input("Release %s? [y/N] " % version).strip().lower() not in ("y", "yes"):
            raise ReleaseError("cancelled, nothing was changed")
        check_working_directory(head)  # something may have changed in the meantime
        if not is_committed and any((ROOT / name).read_bytes() != text.encode("utf-8") for name, text in files.items()):
            commit_release(version, files)
        push_release(version)
        commit = run("git", "rev-parse", "HEAD")

    wait_for_ci(version, commit)
    print("Released: https://pypi.org/project/sequitur-g2p/%s/" % version)
    print("          https://github.com/%s/releases/tag/%s" % (REPOSITORY, version))


if __name__ == "__main__":
    try:
        main()
    except ReleaseError as error:
        sys.exit("release.py: %s" % error)
    except KeyboardInterrupt:
        sys.exit("\nrelease.py: interrupted. If the version has already been pushed, GitHub goes on with the release.\n"
                 "Run this script again to continue.")
