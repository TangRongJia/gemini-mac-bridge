"""Read-only diagnostics for user-supplied copies under Exchange/Work."""

import csv
import hashlib
import io
import json
import os
import posixpath
import re
import stat
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from bridge_io import read_regular, signature

MAX_FILES = 250
MAX_ITEM = 2 * 1024 * 1024
MAX_ALL = 16 * 1024 * 1024
MAX_DEPTH = 6
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def quote(value):
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("\u2028", " ")
        .replace("\u2029", " ")
    )


def census():
    """Use directory descriptors to avoid following folder aliases."""
    found = {}
    skipped = 0
    budget = MAX_ALL
    visited = 0

    def visit(fd, prefix, depth):
        nonlocal skipped, budget, visited
        with os.scandir(fd) as entries:
            for entry in entries:
                if visited >= MAX_FILES:
                    skipped += 1
                    break
                visited += 1
                name = entry.name
                if name.startswith(".") or name in (
                    "node_modules",
                    "__pycache__",
                    "target",
                    "venv",
                ):
                    skipped += 1
                    continue
                rel = prefix + name
                try:
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode) and depth < MAX_DEPTH:
                        child = os.open(name, DIR_FLAGS, dir_fd=fd)
                        try:
                            visit(child, rel + "/", depth + 1)
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                        data = None
                        if info.st_size <= min(budget, MAX_ITEM):
                            data = read_regular(
                                name, MAX_ITEM, signature(info), dir_fd=fd
                            )
                            budget -= len(data)
                        found[rel] = (info.st_size, data)
                    else:
                        skipped += 1
                except (OSError, ValueError):
                    skipped += 1

    start = os.open("Work", DIR_FLAGS)
    try:
        visit(start, "", 1)
    finally:
        os.close(start)
    return dict(sorted(found.items())), skipped


def inventory(files):
    groups = defaultdict(list)
    lines = []
    for name, (size, data) in files.items():
        note = " 空文件" if size == 0 else " 未比对内容" if data is None else ""
        lines.append(f"{size} B  {quote(name)}{note}")
        if data:
            groups[hashlib.sha256(data).digest()].append(name)
    pairs = [names for names in groups.values() if len(names) > 1]
    yield f"文件数={len(files)} 空文件={sum(size == 0 for size, _ in files.values())} 已确认重复组={len(pairs)}"
    for names in pairs:
        yield "内容相同 " + quote(names)
    yield from lines


def csv_summary(data):
    if not data:
        return "空文件"
    try:
        reader = csv.reader(
            io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True
        )
        header = next(reader)
        if not header:
            return "表头为空"
        width = len(header)
        count = empty = uneven = dupes = blank = 0
        seen = set()
        for row in reader:
            if not row:
                blank += 1
                continue
            count += 1
            if count > 20000:
                return "数据超过 20000 行，未统计"
            if len(row) != width:
                uneven += 1
            empty += sum(not cell.strip() for cell in row) + max(0, width - len(row))
            key = tuple(row)
            if key in seen:
                dupes += 1
            else:
                seen.add(key)
        return (
            f"列数={width} 数据行={count} 重复整行={dupes} 空单元格={empty} "
            f"列数异常行={uneven} 空行={blank}"
        )
    except UnicodeDecodeError:
        return "非 UTF-8，请先转换副本"
    except (csv.Error, StopIteration):
        return "CSV 格式错误或字段过长"


def csvcheck(files):
    names = [name for name in files if name.lower().endswith(".csv")]
    yield f"CSV 文件数={len(names)}。首行为表头，重复按完整字段比对，空行不计入数据行。"
    for name in names:
        data = files[name][1]
        yield (
            quote(name)
            + " "
            + (csv_summary(data) if data is not None else "超过内容检查上限")
        )


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.base = False

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "base":
            self.base = True
        elif tag == "link" and d.get("href"):
            self.refs.append(d["href"])
        elif tag in ("script", "img", "video", "audio", "source", "iframe") and d.get(
            "src"
        ):
            self.refs.append(d["src"])


def webcheck(files):
    yield "仅检查静态 HTML 引用和 CSS url()，不执行脚本、不联网。"
    pages = [p for p in files if p.lower().endswith((".html", ".htm"))]
    if not pages:
        yield "未找到 HTML 页面。"
        return
    hits = missing = external = unknown = 0
    for path, (_, data) in files.items():
        if path not in pages and not path.lower().endswith(".css"):
            continue
        if not data:
            unknown += 1
            yield quote(path) + " 为空或超过内容上限"
            continue
        try:
            text = data.decode("utf-8-sig")
            if path in pages:
                page = Page()
                page.feed(text)
                page.close()
                if page.base:
                    unknown += 1
                    yield quote(path) + " 包含 base，跳过相对路径判断"
                    continue
                refs = page.refs
            else:
                text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
                refs = [
                    s.strip(" \t\r\n\"'")
                    for s in re.findall(r"url\(([^)]{1,4096})\)", text, re.I)
                ]
        except (ValueError, AssertionError):
            unknown += 1
            yield quote(path) + " 无法解析"
            continue
        for ref in refs:
            if hits + external + missing + unknown >= 500:
                yield "超过 500 个检查项，结果不完整"
                return
            if ref.startswith(("#", "data:")):
                continue
            try:
                url = urlsplit(ref.strip())
            except ValueError:
                unknown += 1
                continue
            if url.scheme or url.netloc:
                external += 1
                continue
            name = unquote(url.path)
            if name.startswith("/"):
                unknown += 1
                yield quote(path) + " 使用站点根路径，双击预览可能失效 " + quote(name)
                continue
            rel = posixpath.normpath(posixpath.join(posixpath.dirname(path), name))
            if rel == ".." or rel.startswith("../"):
                unknown += 1
                yield quote(path) + " 引用 Work 外部路径，未访问"
            elif rel not in files:
                missing += 1
                yield quote(path) + " 未找到 " + quote(rel)
            elif files[rel][0] == 0:
                unknown += 1
                yield quote(rel) + " 是空资源"
            else:
                hits += 1
    yield f"页面={len(pages)} 本地引用存在={hits} 未找到={missing} 外部引用={external} 待核实={unknown}"
    if "index.html" in pages:
        yield "入口 Work/index.html。可通过 Gemini 的文件附件交给用户点击打开。"


def inspect_work(key, cache):
    try:
        if "snapshot" not in cache:
            cache["snapshot"] = census()
        files, skipped = cache["snapshot"]
    except OSError:
        return "请在 Exchange 中新建真实的 Work 文件夹，放入待检查文件的副本。\n"
    lines = []
    if skipped:
        lines.append("有跳过、超限或不可读项，仅统计可访问文件。")
    if any(data is None for _, data in files.values()):
        lines.append("部分内容超出检查上限，仅保留文件大小。")
    lines.extend(
        {"files": inventory, "csvcheck": csvcheck, "webcheck": webcheck}[key](files)
    )
    out = "\n".join(lines).encode("utf-8", "backslashreplace")
    if len(out) > 32768:
        return out[:32768].decode("utf-8", "ignore") + "\n[已截断，请分批检查]\n"
    return out.decode() + "\n"
