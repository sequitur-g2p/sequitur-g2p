"release.py with a repository in a local directory instead of GitHub, and without PyPI."

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "release.py"
pytestmark = [
    pytest.mark.skipif(not SCRIPT.exists(), reason="release.py is only in the repository"),
    pytest.mark.skipif(not shutil.which("git"), reason="needs git"),
    pytest.mark.skipif(sys.platform == "win32", reason="releases are not made on Windows"),
]

CHANGES = """Unreleased:
- something new
- something else

2011-08-03:
- third public release
"""


def git(directory, *args):
    return subprocess.run(
        ("git",) + args, cwd=str(directory), check=True, stdout=subprocess.PIPE, universal_newlines=True
    ).stdout.strip()


class GitHub:
    """
    What the script asks GitHub Actions.  There is a list of answers for the branch and for every
    tag, one answer (conclusion, [(failed job, number of steps)...]) per question.  The last one stays.
    """

    def __init__(self):
        self.answers = {"master": [("success", [])]}
        self.reruns = 0
        self.jobs = {}

    def api(self, path):
        if "/jobs" in path:
            run = int(path.split("/")[2])
            return {"jobs": [{"name": "good", "conclusion": "success", "steps": [{}]}] + [
                {"name": name, "conclusion": "failure" if steps else "cancelled", "steps": [{}] * steps}
                for name, steps in self.jobs[run]
            ]}
        commit = path.split("head_sha=")[1].split("&")[0]
        assert git(self.remote, "cat-file", "-t", commit) == "commit"  # not the object of the tag
        runs = [{"id": 99, "head_branch": branch, "event": "pull_request", "status": "queued", "conclusion": None}
                for branch in self.answers]
        # like the real one, the release commit has a run for the branch and one for the tag
        for number, (branch, answers) in enumerate(self.answers.items()):
            number = 50 if branch == "master" else number
            if branch != "master" and branch not in git(self.remote, "tag", "--points-at", commit).split():
                continue
            answer = answers.pop(0) if len(answers) > 1 and branch != "master" else answers[0]
            if isinstance(answer, Exception):
                raise answer
            self.jobs[number] = answer[1]
            runs.append({
                "id": number, "head_branch": branch, "event": "push", "html_url": "https://run",
                "status": "completed" if answer[0] else "in_progress", "conclusion": answer[0],
            })
        return {"workflow_runs": runs}


@pytest.fixture
def release(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("release", str(SCRIPT))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    for name in "AUTHOR", "COMMITTER":
        monkeypatch.setenv("GIT_%s_NAME" % name, "Test")
        monkeypatch.setenv("GIT_%s_EMAIL" % name, "test@example.com")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-config"))
    remote, local = tmp_path / "remote", tmp_path / "local"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(tmp_path, "init", "-q", str(local))
    git(local, "checkout", "-q", "-b", "master")
    (local / "pyproject.toml").write_text('[project]\nname = "sequitur-g2p"\nversion = "1.0.9"\n')
    (local / "CHANGES").write_text(CHANGES)
    git(local, "add", ".")
    git(local, "commit", "-q", "-m", "first")
    git(local, "push", "-q", str(remote), "master")

    github = GitHub()
    github.remote = remote
    run = module.run

    def fake_run(*command, **kwargs):
        if command[0] == "gh":
            assert command[:4] == ("gh", "run", "rerun", "1")
            github.reruns += 1
            return ""
        return run(*command, **kwargs)

    monkeypatch.setattr(module, "run", fake_run)
    monkeypatch.setattr(module, "gh_api", github.api)
    monkeypatch.setattr(module, "ROOT", local)
    monkeypatch.setattr(module, "URL", str(remote))
    monkeypatch.setattr(module, "POLL_SECONDS", 0)
    monkeypatch.setattr(module, "is_on_pypi", lambda version: version in ("1.0.9", "1.0.12"))
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    module.github, module.remote, module.local = github, remote, local
    return module


def state(release):
    remote, local = release.remote, release.local
    return git(remote, "rev-parse", "master"), git(remote, "tag"), git(local, "rev-parse", "HEAD")


def is_unchanged(release, before):
    return state(release) == before and not git(release.local, "status", "--porcelain") + git(release.local, "tag")


def test_release(release, capsys):
    release.github.answers["1.0.10"] = [(None, []), ("success", [])]
    release.main([])
    assert "something new" in capsys.readouterr().out
    assert git(release.remote, "rev-parse", "master") == git(release.remote, "rev-parse", "1.0.10^{}")
    assert git(release.remote, "log", "-1", "--format=%s", "master") == "Release 1.0.10"
    assert 'version = "1.0.10"' in git(release.remote, "show", "master:pyproject.toml")
    text = git(release.remote, "show", "master:CHANGES")
    assert release.notes(text, "1.0.10") == "- something new\n- something else"
    assert release.notes(text, "1.0.1") == ""
    assert "Unreleased" not in text
    assert text.endswith("2011-08-03:\n- third public release")


def test_dry_run_and_cancel(release, monkeypatch):
    before = state(release)
    release.main(["--dry-run", "1.1.0"])
    assert is_unchanged(release, before)
    monkeypatch.setattr("builtins.input", lambda prompt: "")
    with pytest.raises(release.ReleaseError, match="cancelled"):
        release.main(["1.1.0"])
    assert is_unchanged(release, before)


@pytest.mark.parametrize("version", ["1.0.9", "1.0.8", "1.0", "1.0.9.0", "v1.1", "1.01", "1.1rc1", "1.0.12"])
def test_wrong_version(release, version):
    before = state(release)
    if version == "1.0.9":
        git(release.remote, "tag", "0.1", "master")
        before = state(release)
    with pytest.raises(release.ReleaseError):
        release.main([version])
    assert is_unchanged(release, before)


def test_wrong_state_of_the_repository(release):
    (release.local / "CHANGES").write_text("changed")
    with pytest.raises(release.ReleaseError, match="uncommitted"):
        release.main([])
    git(release.local, "commit", "-q", "-a", "-m", "not pushed")
    with pytest.raises(release.ReleaseError, match="differs"):
        release.main([])
    git(release.local, "checkout", "-q", "-b", "other", "HEAD~1")
    with pytest.raises(release.ReleaseError, match="switch to"):
        release.main([])
    assert git(release.remote, "tag") == ""


def test_ci_of_master(release):
    master = release.github.answers["master"]
    for answer, message in ((None, []), "not finished"), (("failure", [("Test", 3), ("Wheels", 0)]), "failed: Test"):
        master[0] = answer
        with pytest.raises(release.ReleaseError, match=message):
            release.main(["--dry-run"])
    master[0] = ("cancelled", [("Wheels", 0)])
    with pytest.raises(release.ReleaseError, match="failed"):
        release.main(["--dry-run"])
    master[0] = ("failure", [("Wheels", 0)])
    release.main(["--dry-run"])


def test_no_machine_and_lost_connection(release):
    release.github.answers["1.0.10"] = [
        release.TemporaryError("no connection"), (None, []), ("failure", [("Wheels", 0)]), (None, []), ("success", []),
    ]
    release.main([])
    assert release.github.reruns == 1


def test_does_not_wait_forever(release, monkeypatch):
    release.github.answers["1.0.10"] = [("failure", [("Wheels", 0)])]
    with pytest.raises(release.ReleaseError, match="Wheels"):
        release.main([])
    assert release.github.reruns == release.MAX_RERUNS
    release.github.answers["1.0.10"] = [(None, []), release.TemporaryError("no connection")]
    with pytest.raises(release.TemporaryError):
        release.main(["1.0.10"])


def test_cancelled_release_is_not_started_again(release):
    release.github.answers["1.0.10"] = [("cancelled", [("Wheels", 0)])]
    with pytest.raises(release.ReleaseError, match="cancelled"):
        release.main([])
    assert release.github.reruns == 0


@pytest.mark.parametrize("is_uploaded", [False, True])
def test_failure_and_continue(release, monkeypatch, is_uploaded):
    release.github.answers["1.0.10"] = [("failure", [("Publish", 3), ("Wheels", 0)])]
    with pytest.raises(release.ReleaseError, match="release.py 1.0.11"):
        release.main([])
    assert release.github.reruns == 0
    before = state(release)
    if is_uploaded:  # maybe only some of the files
        monkeypatch.setattr(release, "is_on_pypi", lambda version: True)
    # without a version, too, it goes on with the unfinished one, and does not ask again
    monkeypatch.setattr("builtins.input", None)
    for args in [], ["1.0.10"]:
        with pytest.raises(release.ReleaseError, match="Publish"):
            release.main(args)
        release.github.answers["1.0.10"] = [(None, []), (None, []), ("success", [])]
        release.main(args)
        release.github.answers["1.0.10"] = [("failure", [("Publish", 3)])]
    assert state(release) == before


def test_next_version_after_a_release(release, capsys):
    release.github.answers["1.0.10"] = [("success", [])]
    release.main([])
    release.main(["1.0.10"])
    assert "already been released" in capsys.readouterr().out
    release.main(["--dry-run"])
    assert "Version 1.0.11" in capsys.readouterr().out


def refuse(release, hook, script):
    path = release.remote / "hooks" / hook
    path.parent.mkdir(exist_ok=True)
    path.write_text("#!/bin/sh\n%s\n" % script)
    path.chmod(0o755)
    return path


@pytest.mark.parametrize("version", [[], ["1.0.10"]])
@pytest.mark.parametrize("problem", ["refused", "tag refused", "no connection", "interrupted"])
def test_continue_after_failed_push(release, monkeypatch, problem, version):
    before = state(release)
    with monkeypatch.context() as patch:
        git_remote = release.git_remote

        def broken(*args):
            if args[0] == "push":
                patch.setattr(release, "remote_ref", broken)
                raise KeyboardInterrupt if problem == "interrupted" else release.ReleaseError("no connection")
            return git_remote(*args)

        if problem == "refused":
            hook = refuse(release, "pre-receive", "exit 1")
        elif problem == "tag refused":
            hook = refuse(release, "update", 'case "$1" in refs/tags/*) exit 1;; esac')
        else:
            hook = None
            patch.setattr(release, "git_remote", broken)
        with pytest.raises(KeyboardInterrupt if problem == "interrupted" else release.ReleaseError):
            release.main(version)
    assert state(release)[:2] == before[:2]
    if hook:
        hook.unlink()
    with pytest.raises(release.ReleaseError, match="1.0.10 is committed"):
        release.main(["1.0.11"])
    release.github.answers["1.0.10"] = [("success", [])]
    release.main(version)
    assert git(release.remote, "rev-parse", "master") == git(release.remote, "rev-parse", "1.0.10^{}")
    assert git(release.remote, "rev-parse", "master~1") == before[0]


def test_push_that_worked_in_spite_of_an_error(release, monkeypatch, capsys):
    git_remote = release.git_remote

    def lost(*args):
        result = git_remote(*args)
        if args[0] == "push":
            raise release.ReleaseError("no connection")
        return result

    monkeypatch.setattr(release, "git_remote", lost)
    release.github.answers["1.0.10"] = [("success", [])]
    release.main([])
    assert "Released" in capsys.readouterr().out


def move_master(release):
    "Somebody else merges something on GitHub."
    other = release.local.parent / "other"
    git(release.local.parent, "clone", "-q", "-b", "master", str(release.remote), str(other))
    git(other, "commit", "-q", "--allow-empty", "-m", "other")
    git(other, "push", "-q", "origin", "master")


def test_master_is_out_of_date(release):
    move_master(release)
    for args in [], ["1.0.10"], ["1.0.8"]:
        with pytest.raises(release.ReleaseError, match="differs|not newer"):
            release.main(args)
    assert git(release.remote, "tag") == ""


@pytest.mark.parametrize("version", [[], ["1.0.10"]])
@pytest.mark.parametrize("is_pushed", [False, True])
def test_master_moves_during_the_question(release, monkeypatch, version, is_pushed):
    def move(prompt):
        move_master(release)
        return "y"

    with monkeypatch.context() as patch:
        patch.setattr("builtins.input", move)
        with pytest.raises(release.ReleaseError, match="only committed locally"):
            release.main(version)
    with pytest.raises(release.ReleaseError, match="pull --rebase"):
        release.main(version)
    git(release.local, "pull", "-q", "--rebase", str(release.remote), "master")
    if is_pushed:  # without the tag
        git(release.local, "push", "-q", str(release.remote), "master")
    release.github.answers["1.0.10"] = [("success", [])]
    release.main(version)
    assert git(release.remote, "rev-parse", "master") == git(release.remote, "rev-parse", "1.0.10^{}")
    assert git(release.remote, "log", "--format=%s", "master").split("\n") == ["Release 1.0.10", "other", "first"]


def test_other_commits_are_not_pushed(release):
    git(release.local, "commit", "-q", "--allow-empty", "-m", "not pushed")
    git(release.local, "commit", "-q", "--allow-empty", "-m", "Release 1.0.9")
    with pytest.raises(release.ReleaseError, match="differs"):
        release.main([])


def test_run_does_not_exist_yet(release, capsys):
    release.github.answers["1.0.10"] = [("failure", [("Test", 1)])]
    with pytest.raises(release.ReleaseError):
        release.main([])
    del release.github.answers["1.0.10"]
    with pytest.raises(release.TemporaryError, match="did not start"):
        release.main(["1.0.10"])
    assert "already been released" not in capsys.readouterr().out


def test_failed_commit_changes_nothing(release):
    before = state(release)
    hook = release.local / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(release.ReleaseError, match="commit"):
        release.main([])
    assert is_unchanged(release, before)


@pytest.mark.parametrize("is_committed", [False, True])
def test_changes_during_the_question(release, monkeypatch, is_committed):
    def edit(prompt):
        (release.local / "CHANGES").write_text("corrected")
        if is_committed:
            git(release.local, "commit", "-q", "-a", "-m", "correction")
        return "y"

    monkeypatch.setattr("builtins.input", edit)
    with pytest.raises(release.ReleaseError, match="differs" if is_committed else "uncommitted"):
        release.main([])
    assert (release.local / "CHANGES").read_text() == "corrected"
    assert git(release.remote, "tag") == ""


def test_existing_local_tag(release):
    git(release.local, "tag", "1.0.10")
    with pytest.raises(release.ReleaseError, match="local tag"):
        release.main([])


@pytest.mark.parametrize("heading", ["Unreleased:", "unreleased", "\nUnreleased :  "])
def test_heading_of_changes(release, heading):
    text = release.update_changes(CHANGES.replace("Unreleased:", heading), "1.0.10", "2026-12-31")
    assert text.startswith("2026-12-31: 1.0.10\n- something new")
    text = "2011-08-03:\n- Unreleased\n"
    assert release.update_changes(text, "1.0.10", "2026-12-31") == text


def test_files_of_this_repository(release, monkeypatch):
    monkeypatch.setattr(release, "ROOT", SCRIPT.parent)
    files = release.updated_files("99.0", "2099-01-01")
    assert release.current_version(files["pyproject.toml"]) == "99.0"
