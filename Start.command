#!/usr/bin/python3 -I
import datetime
import fcntl
import heapq
import json
import os
import pathlib
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time

os.umask(0o077)
root = pathlib.Path(__file__).resolve().parent / "Exchange"
commands = {
    "version": ["/usr/bin/sw_vers"],
    "arch": ["/usr/bin/uname", "-m"],
    "uptime": ["/usr/bin/uptime"],
    "time": ["/bin/date", "-u"],
    "cpu": ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"],
    "git": ["/usr/bin/git", "--version"],
    "python": ["/usr/bin/python3", "--version"],
    "cores": ["/usr/sbin/sysctl", "-n", "hw.logicalcpu"],
}
lock = open(pathlib.Path(__file__).resolve().parent / ".lock", "a")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
home = os.path.expanduser("~")
commands.update(
    {
        "disk": ["/bin/df", "-h", home],
        "ram": ["/usr/sbin/sysctl", "-n", "hw.memsize"],
        "memory": ["/usr/bin/vm_stat"],
        "network": ["/sbin/ifconfig", "-lu"],
        "route": ["/usr/sbin/scutil", "-r", "1.1.1.1"],
        "load": ["/usr/sbin/sysctl", "-n", "vm.loadavg"],
    }
)
special = ["apps", "home", "library", "large", "storage"]
valid = list(commands) + special + ["dev", "bookcheck", "help"]
if root.is_symlink():
    sys.exit("请使用真实的 Exchange 子目录")
root.mkdir(mode=0o700, exist_ok=True)
os.chdir(root)
tag = ""


def write(text):
    if tag:
        text = tag + " " + text
    with tempfile.NamedTemporaryFile(mode="w", dir=".", delete=False) as tmp:
        tmp.write(text)
    os.replace(tmp.name, "result.txt")


def run(argv, timeout=8):
    return subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd="/",
        timeout=timeout,
        env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LC_ALL": "C"},
    )


def table(rows, n):
    return (
        "".join(
            "%.3f GiB  %s\n" % (size / 2**30, json.dumps(name, ensure_ascii=False))
            for size, name in heapq.nlargest(n, rows)
        )
        or "没有可见的符合项\n"
    )


pending = None


def directory(keys):
    """A one-time preview binds creation to a single Desktop basename."""
    global pending
    if (
        len(keys) == 2
        and keys[0] == "plan"
        and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", keys[1])
    ):
        name = keys[1]
        pending = (name, secrets.token_hex(6), time.monotonic() + 180)
        write(
            f"预览：仅在 ~/Desktop 创建一个空目录 {name}，不覆盖任何已有项目。核对用户原始要求和路径，若一致且无其他影响，将下一行单独写入 request.txt，180 秒内有效。\ncreate {name} {pending[1]}\n"
        )
        return
    plan, pending = pending, None
    if not plan or keys != ["create", plan[0], plan[1]] or time.monotonic() > plan[2]:
        write("拒绝创建，需先提交 plan 并复核同名目录。")
        return
    try:
        fd = os.open(
            os.path.join(home, "Desktop"), os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
        )
        try:
            os.mkdir(plan[0], 0o700, dir_fd=fd)
        finally:
            os.close(fd)
    except FileExistsError:
        write("目标已存在，未修改。")
        return
    except OSError as e:
        write("无法创建目录：" + str(e))
        return
    write("已创建 ~/Desktop/" + plan[0] + "。未授权该目录的读写。")


def devcheck():
    paths = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    env = {
        "PATH": paths,
        "HOME": home,
        "LC_ALL": "C",
        "MAVEN_SKIP_RC": "true",
        "HOMEBREW_NO_AUTO_UPDATE": "1",
        "HOMEBREW_NO_ANALYTICS": "1",
        "NPM_CONFIG_UPDATE_NOTIFIER": "false",
    }
    lines = ["仅检查系统及 Homebrew 常用位置，不加载交互式 shell 配置。"]

    def check(label, argv, match=None):
        try:
            r = subprocess.run(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd="/",
                timeout=10,
                env=env,
            )
            out = r.stdout.decode(errors="replace").splitlines()
            if match:
                out = [s for s in out if match in s.lower()]
            lines.append(
                label
                + " exit="
                + str(r.returncode)
                + " "
                + ("\n".join(out[:10])[:1200] or "无匹配记录")
            )
        except (OSError, subprocess.TimeoutExpired):
            lines.append(label + " 不可用或超时")

    for name, flag in [
        ("java", "-version"),
        ("mvn", "-version"),
        ("node", "-v"),
        ("npm", "-v"),
        ("mysql", "--version"),
        ("docker", "--version"),
        ("colima", "version"),
    ]:
        exe = next(
            (
                p + "/" + name
                for p in paths.split(":")
                if os.access(p + "/" + name, os.X_OK)
            ),
            None,
        )
        if not exe and name == "mvn":
            wrapped = next(
                (
                    str(p)
                    for p in sorted(
                        (pathlib.Path(home) / ".m2/wrapper/dists").glob(
                            "apache-maven-*/**/bin/mvn"
                        ),
                        reverse=True,
                    )
                    if p.is_file() and not p.is_symlink() and os.access(p, os.X_OK)
                ),
                "",
            )
            if os.access(wrapped, os.X_OK):
                lines.append("Maven 使用本机 Wrapper 缓存，未加入 PATH")
                exe = wrapped
        if not exe:
            lines.append(name + " 常用路径未找到")
            continue
        if (
            name == "java"
            and exe == "/usr/bin/java"
            and run(["/usr/libexec/java_home", "-V"]).returncode
        ):
            lines.append("java 未检测到系统 JDK")
            continue
        check(name, [exe, flag])
    check("Homebrew MySQL", ["/opt/homebrew/bin/brew", "services", "list"], "mysql")
    check("TCP 3306", ["/usr/sbin/lsof", "-nP", "-iTCP:3306", "-sTCP:LISTEN", "-Fc"])
    for sock in ["/.colima/default/docker.sock", "/.docker/run/docker.sock"]:
        if os.path.exists(home + sock):
            check(
                sock,
                [
                    "/opt/homebrew/bin/docker",
                    "--host",
                    "unix://" + home + sock,
                    "ps",
                    "--format",
                    "{{.Names}} {{.Image}}",
                ],
            )
    return "\n".join(lines) + "\n"


def bookcheck():
    import http.client

    lines = []
    for path in [
        "/",
        "/js/vue.min.js",
        "/js/app.js",
        "/css/style.css",
        "/api/stats",
        "/api/books",
        "/api/readers",
        "/api/borrows",
        "/api/books/categories",
    ]:
        conn = http.client.HTTPConnection("127.0.0.1", 18089, timeout=3)
        try:
            conn.request("GET", path)
            res = conn.getresponse()
            data = res.read(1024 * 1024 + 1)
            if res.status != 200 or len(data) > 1024 * 1024 or not data:
                lines.append(f"{path} 异常 HTTP {res.status} 或响应为空/超过1MiB")
                continue
            summary = ""
            if path.startswith("/api/"):
                obj = json.loads(data)
                if not isinstance(obj, dict) or obj.get("success") is not True:
                    raise ValueError()
                payload = obj.get("data")
                if path == "/api/stats":
                    fields = [
                        "bookTitles",
                        "totalCopies",
                        "availableCopies",
                        "readerCount",
                        "activeBorrows",
                        "overdueBorrows",
                    ]
                    if not isinstance(payload, dict) or not all(
                        type(payload.get(k)) is int for k in fields
                    ):
                        raise ValueError()
                    summary = " ".join(f"{k}={payload[k]}" for k in fields)
                else:
                    if not isinstance(payload, list):
                        raise ValueError()
                    summary = f"记录数={len(payload)}"
            elif path == "/" and b"/js/app.js" not in data:
                raise ValueError()
            lines.append(f"{path} HTTP 200 {summary}")
        except ConnectionRefusedError:
            lines.append("本机 18089 未运行。请先启动示例图书服务。")
            break
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            lines.append(path + " 读取超时或格式不匹配")
        finally:
            conn.close()
    return "\n".join(lines) + "\n"


def scan(key):
    if key == "help":
        return "支持 " + " ".join(valid) + "\n"
    if key == "bookcheck":
        return bookcheck()
    if key == "dev":
        return devcheck()
    if key in commands:
        r = run(commands[key])
        return r.stdout.decode(errors="replace") + "exit=" + str(r.returncode) + "\n"
    if key == "large":
        r = run(
            [
                "/usr/bin/find",
                "-x",
                home,
                "-maxdepth",
                "4",
                "-type",
                "f",
                "-size",
                "+500M",
                "-print0",
            ],
            90,
        )
        rows = []
        for path in r.stdout.split(b"\0"):
            if not path:
                continue
            try:
                rows.append(
                    (
                        os.lstat(path).st_size,
                        path.decode(errors="replace").replace(home + "/", "~/", 1),
                    )
                )
            except OSError:
                pass
        return table(rows, 20) + ("部分路径不可访问\n" if r.returncode else "")
    base = {"apps": "/Applications", "home": home, "library": home + "/Library"}[key]
    r = run(["/usr/bin/du", "-kx", "-d", "1", base], 180)
    rows = []
    for line in r.stdout.decode(errors="replace").splitlines():
        size, _, path = line.partition("\t")
        if size.isdigit() and os.path.dirname(path) == base:
            rows.append((int(size) * 1024, os.path.basename(path)))
    names = {name for _, name in rows}
    with os.scandir(base) as entries:
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
                if stat.S_ISREG(st.st_mode) and entry.name not in names:
                    rows.append(
                        (
                            512 * st.st_blocks,
                            os.fsencode(entry.name).decode(errors="replace"),
                        )
                    )
            except OSError:
                pass
    return table(rows, 20 if key == "apps" else 15) + (
        "部分路径不可访问，统计可能偏小\n" if r.returncode else ""
    )


def process(data):
    """Validate the entire batch before running any fixed queries."""
    keys = data.decode("ascii", "replace").split()
    global tag
    tag = ""
    if keys and re.fullmatch(r"@[a-zA-Z0-9_-]{1,40}", keys[0]):
        tag = keys.pop(0)
    if len(data) <= 512 and keys[:1] in (["plan"], ["create"]):
        directory(keys)
        return
    if len(data) > 512 or not 1 <= len(keys) <= 12 or any(k not in valid for k in keys):
        write("拒绝执行，未运行任何命令。支持 " + " ".join(valid))
        return
    items = list(
        dict.fromkeys(
            i
            for k in keys
            for i in (
                ["disk", "apps", "home", "library", "large"] if k == "storage" else [k]
            )
        )
    )
    out = (
        datetime.datetime.now(datetime.timezone.utc).isoformat()
        + " "
        + " ".join(keys)
        + "\n"
    )
    for key in items:
        write(out + "正在查询 " + key + "，请稍后重读\n")
        out += "[" + key + "]\n"
        try:
            out += scan(key)
        except subprocess.TimeoutExpired:
            out += "超时，结果不完整\n"
        except OSError as e:
            out += "无法执行 errno=" + str(e.errno) + "\n"
    write(out + "查询结束\n")


print("正在监听", root, "，按 Ctrl+C 退出", flush=True)
last = None
while True:
    try:
        time.sleep(0.5)
    except KeyboardInterrupt:
        break
    try:
        fd = os.open("request.txt", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                continue
            data = f.read(513)
        if (data, st.st_mtime_ns) == last:
            continue
        last = (data, st.st_mtime_ns)
        if data.strip():
            process(data)
    except (OSError, ValueError):
        continue
    except Exception as err:
        try:
            write("请求失败 " + type(err).__name__ + "，请更换编号重试。")
        except OSError:
            pass
