"""File transport. Only a tiny request signature is stored outside Exchange."""

import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path

NAME = re.compile(r"request(?:-([A-Za-z0-9_-]{1,40}))?\.txt")
TAG = re.compile(r"@[A-Za-z0-9_-]{1,40}")
MAX_REQUEST = 512
MAX_CHANNELS = 128


def atomic_write(path, text):
    path = Path(path)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf-8"
    ) as output:
        name = output.name
        try:
            output.write(text)
            output.flush()
            os.replace(name, path)
        except BaseException:
            Path(name).unlink(missing_ok=True)
            raise


def signature(info):
    return [info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size]


def read_regular(path, limit, expected=None, dir_fd=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("需要非链接的普通文件")
        if expected is not None and signature(info) != expected:
            raise ValueError("文件正在更新")
        data = os.read(fd, limit + 1)
        if len(data) != min(info.st_size, limit + 1) or signature(
            os.fstat(fd)
        ) != signature(info):
            raise ValueError("文件正在更新")
        return data
    finally:
        os.close(fd)


class Inbox:
    """Handle the legacy slot and independent named slots in modification order."""

    def __init__(self, state):
        self.state = Path(state)
        self.seen = (
            json.loads(self.state.read_text(encoding="utf-8"))
            if self.state.exists()
            else {}
        )
        if not isinstance(self.seen, dict):
            raise ValueError("桥接状态应为 JSON 对象")
        self.previous = {}

    def discover(self):
        candidates = {}
        with os.scandir(".") as entries:
            for entry in entries:
                if not NAME.fullmatch(entry.name):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    candidates[entry.name] = signature(info)
        return candidates

    def step(self, handle):
        current = self.discover()
        self.seen = {
            name: value for name, value in self.seen.items() if name in current
        }
        ready = [
            (stamp[2], name)
            for name, stamp in current.items()
            if self.seen.get(name) != stamp and self.previous.get(name) == stamp
        ]
        self.previous = current
        # Always keep the original channel usable, even when the archive fills.
        for _, name in sorted(ready):
            label = NAME.fullmatch(name).group(1)
            target = "result.txt" if not label else f"result-{label}.txt"
            try:
                data = read_regular(name, MAX_REQUEST, current[name])
            except (OSError, ValueError):
                continue
            full = label and len(current) - int("request.txt" in current) > MAX_CHANNELS
            self.seen[name] = current[name]
            # Record before dispatch, so an interrupted action is never retried
            # on startup. Labels identify responses; they do not grant access.
            try:
                atomic_write(self.state, json.dumps(self.seen, sort_keys=True))
            except OSError:
                self.seen.pop(name, None)
                raise
            try:
                if full:
                    atomic_write(
                        target,
                        f"@{label} 拒绝执行：请先归档旧请求文件，再用新编号提交。",
                    )
                    continue
                handle(data, label, target)
            except Exception as exc:
                ident = label or name
                print(f"请求 {ident} 失败 {type(exc).__name__}", flush=True)
                atomic_write(
                    target, f"@{ident} 请求失败 {type(exc).__name__}，请用新编号重试。"
                )

    def run(self, handle):
        while True:
            try:
                self.step(handle)
                time.sleep(0.35)
            except KeyboardInterrupt:
                return
            except OSError as exc:
                print(f"桥接读写失败 errno={exc.errno}", flush=True)
                time.sleep(2)
