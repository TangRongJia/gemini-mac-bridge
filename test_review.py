"""Exercise the local manual approval UI using only an isolated printf fixture."""

import os
import pty
import re
import select
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path


class ReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.exchange = self.home / "Exchange"
        self.exchange.mkdir()
        self.tool = shutil.copy(Path(__file__).with_name("Review.command"), self.home)
        self.command = self.exchange / "shell.txt"
        self.result = self.exchange / "shell-result.txt"
        self.command.write_bytes(b"# check_test\r\n/usr/bin/printf hello\r\n")

    def launch(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.proc = subprocess.Popen(
            ["/usr/bin/python3", "-I", self.tool],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=self.home,
            env={
                "HOME": str(self.home),
                "PATH": "/usr/bin:/bin",
                "LC_ALL": "en_US.UTF-8",
            },
        )
        os.close(slave)
        self.addCleanup(self.proc.wait, 4)
        self.addCleanup(self.proc.terminate)
        self.terminal = master

    def expect(self, word):
        out = b""
        until = time.monotonic() + 6
        while time.monotonic() < until and word.encode() not in out:
            ready, _, _ = select.select([self.terminal], [], [], 0.2)
            if ready:
                block = os.read(self.terminal, 4096)
                if not block:
                    break
                out += block
        self.assertIn(word.encode(), out)
        return out.decode("utf-8", "replace")

    def submit_fixture(self, change=False):
        self.launch()
        preview = self.expect("直接回车取消")
        self.assertIn("/usr/bin/printf hello", preview)
        code = re.search("请输入 ([0-9a-f]{6})", preview)[1]
        if change:
            self.command.write_text("# updated\n/usr/bin/printf updated")
        os.write(self.terminal, (code + "\n").encode())

    def test_cancel(self):
        self.launch()
        self.expect("直接回车取消")
        os.write(self.terminal, b"\n")
        self.expect("已取消")
        self.assertFalse(self.result.exists())
        self.assertFalse((self.home / ".last-review").exists())

    def test_changed_after_preview(self):
        self.submit_fixture(True)
        self.expect("请求已更改")
        self.assertFalse(self.result.exists())

    def test_no_sharing(self):
        self.submit_fixture()
        self.expect("不分享")
        os.write(self.terminal, b"\n")
        self.expect("未分享")
        self.assertFalse(self.result.exists())

    def test_share_and_reject_repeat(self):
        self.submit_fixture()
        self.expect("不分享")
        os.write(self.terminal, b"SEND\n")
        self.assertEqual(self.proc.wait(timeout=4), 0)
        self.assertRegex(self.result.read_text(), r"^@check_test .* exit=0\nhello$")
        self.assertNotIn(b"hello", (self.home / ".last-review").read_bytes())
        self.launch()
        self.expect("已经处理过")
