"""Exercise a private copy without modifying the installed bridge."""

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from service import config


class BridgeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / "Desktop").mkdir()
        self.x = self.home / "Exchange"
        self.x.mkdir()
        script = shutil.copy(Path(__file__).with_name("Start.command"), self.home)
        self.worker = subprocess.Popen(
            config(script)["ProgramArguments"],
            env=dict(os.environ, HOME=str(self.home)),
            stdout=subprocess.DEVNULL,
        )
        self.addCleanup(self.worker.wait, 5)
        self.addCleanup(self.worker.terminate)

    def request(self, tag, body):
        tmp = self.x / "test.tmp"
        tmp.write_text(f"@{tag} {body}")
        tmp.replace(self.x / "request.txt")
        for _ in range(100):
            self.assertIsNone(self.worker.poll())
            path = self.x / "result.txt"
            if path.exists():
                text = path.read_text()
                if text.startswith("@" + tag + " ") and "正在查询" not in text:
                    return text
            time.sleep(0.1)
        self.fail("timeout " + tag)

    def test_batch(self):
        out = self.request("one", "arch time arch")
        self.assertEqual(out.count("[arch]"), 1)
        self.assertIn("查询结束", out)
        self.assertIn("拒绝", self.request("two", "time ; echo hi"))
        self.assertIn("拒绝", self.request("big", "x" * 513))

    def test_creation(self):
        self.assertIn("拒绝", self.request("bad", "plan ../outside"))
        cmd = self.request("preview", "plan demo").splitlines()[-1]
        self.assertFalse((self.home / "Desktop/demo").exists())
        self.assertIn("已创建", self.request("ok", cmd))
        self.assertTrue((self.home / "Desktop/demo").is_dir())
        self.assertIn("拒绝", self.request("replay", cmd))
        cmd = self.request("again", "plan demo").splitlines()[-1]
        self.assertIn("已存在", self.request("exists", cmd))

    def test_shell_file_is_ignored(self):
        (self.x / "shell.txt").write_text("echo ignored")
        self.assertIn("支持", self.request("check", "help"))
        self.assertFalse((self.x / "shell-result.txt").exists())
