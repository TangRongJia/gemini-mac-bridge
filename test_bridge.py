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
        for support in ("bridge_io.py", "work_checks.py"):
            shutil.copy(Path(__file__).with_name(support), self.home)
        self.start(script)

    def start(self, script):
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

    def wait_for(self, name, tag):
        path = self.x / name
        for _ in range(80):
            self.assertIsNone(self.worker.poll())
            if path.exists():
                text = path.read_text()
                if text.startswith("@" + tag + " ") and "正在查询" not in text:
                    return text
            time.sleep(0.1)
        self.fail(f"未收到 {tag} 的结果")

    def test_separate_inboxes(self):
        for i in range(10):
            (self.x / f"request-a{i}.txt").write_text("time" if i % 2 else "arch")
        for i in range(10):
            result = self.wait_for(f"result-a{i}.txt", f"a{i}")
            self.assertTrue(result.endswith("查询结束\n"))
            self.assertIn("[time]" if i % 2 else "[arch]", result)
        self.assertFalse((self.x / "result.txt").exists())

    def test_invalid_then_recover(self):
        (self.x / "request-xx.txt").write_text("@yy arch")
        self.assertIn("拒绝", self.wait_for("result-xx.txt", "xx"))
        (self.x / "request.txt").write_text("\ufeff@bom arch time\r\n")
        self.assertIn("查询结束", self.wait_for("result.txt", "bom"))
        self.assertIn("拒绝", self.request("empty", ""))
        self.assertIn("拒绝", self.request("many", "arch " * 13))
        self.assertIn("查询结束", self.request("recovered", "time"))

    def test_restart_does_not_replay(self):
        result = self.request("saved", "time")
        self.worker.terminate()
        self.worker.wait(timeout=3)
        self.start(self.home / "Start.command")
        (self.x / "request-new.txt").write_text("arch")
        self.wait_for("result-new.txt", "new")
        self.assertEqual((self.x / "result.txt").read_text(), result)

    def test_multiple_directory_previews(self):
        first = self.request("one", "plan 借阅 示例").splitlines()[-1]
        second = self.request("two", "plan example-2").splitlines()[-1]
        self.assertIn("拒绝", self.request("bad", first.replace("借阅 示例", "Other")))
        self.assertIn("已创建", self.request("three", first))
        self.assertIn("已创建", self.request("four", second))
        self.assertIn("拒绝", self.request("bad2", "plan ABC/XYZ"))
        self.assertFalse((self.home / "Desktop/Other").exists())

    def test_work(self):
        self.assertIn("Work", self.request("before", "files"))
        d = self.x / "Work"
        d.mkdir()
        sub = d / "第 二批"
        sub.mkdir()
        csv = '\ufeffa,b\r\n1,"A,B"\r\n1,"A,B"\r\n2,\r\n3\r\n'
        (d / "测试.CSV").write_text(csv)
        (sub / "copy.csv").write_text(csv)
        (d / "空文件").touch()
        (d / "忽略.csv").write_bytes(b"\xff\x01")
        (d / "name1").write_text("abc")
        (d / "name2").write_text("def")
        text = self.request("inventory", "files csvcheck")
        for item in [
            "文件数=6",
            "重复组=1",
            "空文件=1",
            "CSV 文件数=3",
            "数据行=4",
            "空单元格=2",
            "列数异常行=1",
            "重复整行=1",
            "非 UTF-8",
        ]:
            self.assertIn(item, text)
        self.assertEqual((sub / "copy.csv").read_bytes(), csv.encode())

    def test_webcheck(self):
        work = self.x / "Work"
        work.mkdir()
        nested = work / "内页"
        nested.mkdir()
        (nested / "index.html").write_text(
            '<link rel="stylesheet" href="../style.css?v=1"><img src="a%20b.png"><script src="https://example.invalid/ignored.js"></script>'
        )
        (work / "style.css").write_text("body{background:url('missing.png')}")
        (nested / "a b.png").write_bytes(b"png")
        bad = self.request("badlink", "webcheck")
        self.assertIn("missing.png", bad)
        self.assertIn("本地引用存在=2 未找到=1 外部引用=1", bad)
        (work / "missing.png").write_bytes(b"png")
        self.assertIn("本地引用存在=3 未找到=0", self.request("oklink", "webcheck"))

    def test_no_link_traversal(self):
        work = self.x / "Work"
        work.mkdir()
        outer = self.home / "other"
        outer.mkdir()
        data = outer / "hidden.csv"
        data.write_text("a,b\nx,y\n")
        (work / "dir").symlink_to(outer)
        (work / "link.csv").symlink_to(data)
        os.link(data, work / "hard.csv")
        (self.x / "request-link.txt").symlink_to(data)
        (self.x / "result.txt").symlink_to(data)
        text = self.request("worklinks", "files csvcheck")
        self.assertIn("文件数=0", text)
        self.assertNotIn("hidden", text)
        self.assertFalse((self.x / "result-link.txt").exists())
        self.assertEqual(data.read_text(), "a,b\nx,y\n")

    def test_status_without_workspace(self):
        text = self.request("ping", "doctor help")
        self.assertIn("v2 在线", text)
        self.assertIn("webcheck", text)
        self.assertIn("未建立", text)
        self.assertNotIn(str(self.home), text)

    def test_invalid_input_formats(self):
        (self.x / "request-binary.txt").write_bytes(b"\x80")
        self.assertIn("UTF-8", self.wait_for("result-binary.txt", "binary"))
        self.assertIn("单行", self.request("broken", "time\narch"))
        self.assertIn("拒绝", self.request("odd", "arch\0time"))
        self.assertTrue(self.request("again", "time").endswith("查询结束\n"))

    def test_directory_and_file_limits(self):
        w = self.x / "Work"
        w.mkdir()
        with (w / "huge.csv").open("wb") as big:
            big.truncate(2 * 1024 * 1024 + 1)
        (w / "index.html").write_text(
            '<img src="../other.jpg"><img src="/not-local"><img src="https://example.invalid/test"><link href="empty.css">'
        )
        (w / "empty.css").touch()
        result = self.request("limits", "webcheck files csvcheck")
        self.assertIn("超过内容检查上限", result)
        self.assertIn("外部路径，未访问", result)
        self.assertIn("站点根路径", result)
        self.assertIn("空资源", result)

    def test_work_directory_alias(self):
        (self.x / "Work").symlink_to(self.home / "Desktop")
        (self.home / "Desktop/should-not-appear.csv").write_text("abc")
        text = self.request("alias", "files csvcheck webcheck")
        self.assertIn("真实的 Work", text)
        self.assertNotIn("should-not-appear", text)

    def test_malformed_directory_input_never_creates(self):
        for seq, body in enumerate(
            ["plan\tx name", "create\tname extra", "plan\nname", "create name"]
        ):
            self.assertIn("拒绝", self.request("fail" + str(seq), body))
        self.assertEqual(list((self.home / "Desktop").iterdir()), [])
