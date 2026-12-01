import os
import random
import string
import subprocess

SCRIPT = os.path.join(os.path.dirname(__file__), os.pardir, os.pardir, "tools", "build-id.sh")


def git(where, *args):
    return subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@t",
                           *args], check=True, capture_output=True, text=True, timeout=30).stdout.strip()


def repository(where):
    os.makedirs(where)
    git(where, "init", "-q", "-b", "trunk")
    (where / "f.txt").write_text("".join(random.choices(string.ascii_letters, k=17)))
    git(where, "add", "f.txt")
    git(where, "commit", "-q", "-m", "first")
    return where


def build_id(where):
    return subprocess.run(["bash", SCRIPT, str(where)], check=True, capture_output=True,
                          text=True, timeout=30).stdout.strip()


def test_the_build_id_names_the_commit(tmp_path):
    where = repository(tmp_path / "r")
    assert git(where, "rev-parse", "--short", "HEAD") in build_id(where), "the build id dont name the commit"


def test_the_build_id_names_the_branch(tmp_path):
    where = repository(tmp_path / "r")
    assert "on trunk" in build_id(where), "the build id dont name the branch"


def test_the_build_id_calls_an_untouched_tree_clean(tmp_path):
    where = repository(tmp_path / "r")
    assert ", clean" in build_id(where), "the build id dont call an untouched tree clean"


def test_the_build_id_reports_local_changes(tmp_path):
    where = repository(tmp_path / "r")
    (where / "f.txt").write_text("changed ü")
    assert "local changes" in build_id(where), "the build id dont report local changes"


def test_the_build_id_reports_commits_behind_upstream(tmp_path):
    origin = repository(tmp_path / "origin")
    git(tmp_path, "clone", "-q", str(origin), "clone")
    (origin / "f.txt").write_text("newer")
    git(origin, "commit", "-q", "-am", "second")
    git(tmp_path / "clone", "fetch", "-q")
    assert "1 behind origin/trunk" in build_id(tmp_path / "clone"), "the build id dont report the missing commit"


def test_the_build_id_survives_a_tree_without_git(tmp_path):
    assert build_id(tmp_path) == "commit unknown (not a git checkout)", "the build id cannot handle a plain directory"


def test_the_build_id_dont_call_a_tree_ahead_of_upstream_behind(tmp_path):
    origin = repository(tmp_path / "origin")
    git(tmp_path, "clone", "-q", str(origin), "clone")
    (tmp_path / "clone" / "f.txt").write_text("local work")
    git(tmp_path / "clone", "commit", "-q", "-am", "mine")
    assert "behind" not in build_id(tmp_path / "clone"), "the build id called a tree with only local commits behind"
