"""Offline learner checkout tests. Only file transport to a disposable Git repo is allowed."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/learner"
URL = "https://github.com/example/learning.git"
GIT = shutil.which("git")


class LearnerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "learning"
        self.remote = self.root / "remote"
        self.env = dict(PATH=f"{self.root}:{os.environ['PATH']}", HOME=str(self.root),
                        SPANISH_LEARNING=str(self.data), GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file", REAL_GIT=GIT, REMOTE=str(self.remote),
                        TEST_URL=URL)
        self.stub("gh", '''echo gh >> "$HOME/calls"
echo "{\\"full_name\\":\\"example/learning\\",\\"private\\":${PRIVATE:-true},\\"default_branch\\":\\"trunk\\"}"
''')
        self.stub("git", '''case " $* " in
*" fetch "*|*" push "*)
    echo transport >> "$HOME/calls"
    if [ -e "$HOME/reject" ]; then echo hidden-diagnostic >&2; exit 1; fi
    exec "$REAL_GIT" -c "url.$REMOTE.insteadOf=$TEST_URL" "$@" ;;
*" credential "*) exit 1 ;;
esac
exec "$REAL_GIT" "$@"
''')

    def stub(self, name, body):
        script = self.root / name
        script.write_text("#!/bin/sh\nset -eu\n" + body)
        script.chmod(0o755)

    def learner(self, command, fail=False, **env):
        result = subprocess.run([SCRIPT, command], env={**self.env, **env}, timeout=10,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode != 0, fail, result)
        self.assertNotIn("hidden-diagnostic", result.stderr + result.stdout)
        return result.stdout

    def git(self, *args, cwd=None):
        return subprocess.check_output([GIT, *args], cwd=cwd or self.data, env=self.env,
                                       text=True, stderr=subprocess.PIPE).strip()

    def test_local_records(self):
        self.data.mkdir()
        (self.data / "profile.md").write_text("synthetic")
        self.learner("init")
        folder = self.data / "sessions/20260717-000000-0123abcd"
        folder.mkdir(parents=True)
        expected = ["profile.md", "review.md", "progress.md"]
        expected.extend(str(folder.relative_to(self.data) / name) for name in
                        ["briefing.md", "observations.md", "handover.md", "assessment.md", "exercises.jsonl"])
        for name in expected + ["current", ".lock", ".env", "sessions/profile.md",
                                "sessions/other/assessment.md", str(folder / "private.md")]:
            path = self.data / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("synthetic")
        self.learner("sync", fail=True, SPANISH_AGENT="tutor")
        self.learner("sync")
        self.assertEqual(self.git("ls-tree", "-r", "--name-only", "HEAD").splitlines(), sorted(expected))
        self.assertEqual(self.git("log", "-1", "--format=%an"), "Spanish Teacher")
        self.learner("init")
        self.learner("sync")
        self.assertEqual(self.git("rev-list", "--count", "HEAD"), "1")
        (self.data / "profile.md").unlink()
        self.learner("sync")
        self.assertNotIn("profile.md", self.git("ls-files"))
        self.git("add", ".env")
        self.learner("sync", fail=True)
        self.assertEqual(self.git("diff", "--cached", "--name-only"), ".env")
        self.assertFalse((self.root / "calls").exists())

    def test_wrong_volume(self):
        self.learner("init")
        self.learner("init", LEARNER_REPO=URL, fail=True)
        self.git("remote", "add", "origin", URL)
        self.git("remote", "set-url", "--push", "origin", URL + "other")
        for command in ("init", "sync"):
            self.learner(command, fail=True)
            self.learner(command, LEARNER_REPO=URL, fail=True)
        self.assertFalse((self.root / "calls").exists())

    def test_forwarded_credential_fallback(self):
        with patch.dict(os.environ, self.env | {"LEARNER_REPO": URL}):
            verify = runpy.run_path(str(SCRIPT))["private_branch"]
        with patch("subprocess.run") as command, patch("http.client.HTTPSConnection") as connection:
            command.side_effect = [FileNotFoundError(), subprocess.CompletedProcess(
                [], 0, stdout=b"username=example\npassword=synthetic\n"), subprocess.CompletedProcess([], 0)]
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = (b'{"private":true,"full_name":"example/learning",'
                                          b'"default_branch":"main"}')
            self.assertEqual(verify(), "main")
            request = connection.return_value.request.call_args
            self.assertEqual(request.args, ("GET", "/repos/example/learning"))
            self.assertEqual(request.kwargs["headers"]["Authorization"], b"Bearer synthetic")

    def test_private(self):
        self.git("init", "--bare", "-b", "trunk", str(self.remote), cwd=self.root)
        self.env["LEARNER_REPO"] = URL
        self.learner("init", fail=True, LEARNER_REPO="https://example.org/foo/bar")
        self.learner("init", fail=True, PRIVATE="false")
        self.assertFalse((self.data / ".git").exists())
        self.learner("init")
        profile = self.data / "profile.md"
        profile.write_text("first")
        self.learner("sync", fail=True, PRIVATE="false")
        (self.root / "reject").touch()
        self.learner("sync", fail=True)
        commit = self.git("rev-parse", "HEAD")
        (self.root / "reject").unlink()
        self.learner("sync")
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.remote), commit)
        (self.data / ".gitignore").write_text(".lock\n")
        self.git("add", ".gitignore")
        self.git("-c", "user.name=Example", "-c", "user.email=test@localhost",
                 "commit", "-m", "Ignore classroom lock")
        self.git("push", str(self.remote), "trunk")
        second = self.root / "second"
        second.mkdir()
        lock = second / ".lock"
        lock.write_text("nonempty")
        self.learner("init", fail=True, SPANISH_LEARNING=str(second))
        lock.unlink()
        lock.symlink_to(profile)
        self.learner("init", fail=True, SPANISH_LEARNING=str(second))
        lock.unlink()
        lock.touch()
        self.learner("init", SPANISH_LEARNING=str(second))
        self.assertEqual((second / "profile.md").read_text(), "first")
        (second / "profile.md").write_text("next")
        self.learner("sync", SPANISH_LEARNING=str(second))
        profile.write_text("dirty")
        self.learner("init")
        self.assertEqual(profile.read_text(), "dirty")
        profile.write_text("first")
        (self.data / ".lock").touch()
        self.learner("init")
        self.assertEqual(profile.read_text(), "next")
        profile.write_text("local")
        self.learner("sync")
        (second / "profile.md").write_text("divergent")
        self.learner("sync", fail=True, SPANISH_LEARNING=str(second))
        self.learner("init", fail=True, SPANISH_LEARNING=str(second))
        self.assertEqual(self.git("show", "HEAD:profile.md", cwd=self.remote), "local")


if __name__ == "__main__":
    unittest.main()
