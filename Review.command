#!/usr/bin/python3 -I
import datetime
import fcntl
import hashlib
import os
import pathlib
import re
import secrets
import stat
import subprocess
import sys
import tempfile

os.umask(0o077)
base = pathlib.Path(__file__).resolve().parent
if not sys.stdin.isatty() or not sys.stdout.isatty():
    sys.exit("需要交互式终端")
lock = open(base / ".review.lock", "a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
if (base / "Exchange").is_symlink():
    sys.exit("请使用真实的 Exchange 子目录")
os.chdir(base / "Exchange")
folder = os.open(".", os.O_RDONLY)
try:
    fd = os.open("shell.txt", os.O_NOFOLLOW | os.O_NONBLOCK | os.O_RDONLY)
except OSError:
    sys.exit("未找到可读取的 Exchange/shell.txt")
with os.fdopen(fd, "rb") as f:
    s = os.fstat(fd)
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        sys.exit("仅支持普通文件")
    raw = f.read(4097)
if len(raw) > 4096:
    sys.exit("超出 4096 字节")
try:
    cmd = raw.decode("utf-8-sig").replace("\r\n", "\n").strip("\n")
except UnicodeDecodeError:
    sys.exit("请保存为 UTF-8 纯文本。")
if not cmd or any(not c.isprintable() and c != "\n" for c in cmd):
    sys.exit("拒绝隐藏控制字符")
first = cmd.splitlines()[0]
match = re.fullmatch(r"#\s*([a-zA-Z0-9_-]{1,64})\s*", first)
if not match:
    sys.exit("首行须写 # 任务编号（1 至 64 位英文字母、数字、短横线、下划线）")
task = match.group(1)
fingerprint = hashlib.sha256(cmd.encode("utf-8")).hexdigest().encode("ascii")
if (base / ".last-review").exists() and (base / ".last-review").read_bytes() in (
    raw,
    fingerprint,
):
    sys.exit("已经处理过，请在 shell.txt 加上新的任务编号注释。")
print("执行目录", base, "。命令将使用当前用户权限，请核查所有行和引用的脚本。")
for i, line in enumerate(cmd.split("\n"), 1):
    print("%3d | %s" % (i, line))
token = secrets.token_hex(3)
if input("确认执行请输入 " + token + "，直接回车取消：").strip() != token:
    sys.exit("已取消")
if (base / "Exchange/shell.txt").lstat().st_ino != s.st_ino or (
    base / "Exchange/shell.txt"
).lstat().st_mtime_ns != s.st_mtime_ns:
    sys.exit("请求已更改，请重新审核。")
(base / ".last-review").write_bytes(fingerprint)
os.chdir(base)
env = dict(os.environ)
env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "/usr/bin:/bin")
with tempfile.TemporaryFile(dir=base) as log:
    code = subprocess.call(
        ["/bin/zsh", "-f", "-c", cmd],
        stdout=log,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        env=env,
    )
    log.seek(0)
    data = log.read(32769)
out = (
    f"@{task} "
    + datetime.datetime.now(datetime.timezone.utc).isoformat()
    + " exit="
    + str(code)
    + "\n"
    + data[:32768].decode("utf8", "replace")
)
if len(data) > 32768:
    out += "\n[输出已截断]"
print("返回内容预览（转义显示）", repr(out))
if (
    input("检查无敏感信息后，输入 SEND 将结果交给 Gemini，回车不分享：").strip()
    != "SEND"
):
    sys.exit("未分享")
os.fchdir(folder)
with tempfile.NamedTemporaryFile(mode="w", dir=".", delete=False) as f:
    f.write(out)
os.replace(f.name, "shell-result.txt")
print("已写入 Exchange/shell-result.txt")
