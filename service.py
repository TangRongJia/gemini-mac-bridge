"""Register this checkout as a macOS per-user LaunchAgent."""

import argparse
import os
import plistlib
import subprocess
from pathlib import Path

LABEL = "local.geminitools.queries"
SCRIPT = Path(__file__).resolve().with_name("Start.command")


def config(script):
    return dict(
        Label=LABEL,
        ProgramArguments=["/usr/bin/python3", "-I", str(script)],
        RunAtLoad=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "status", "uninstall"])
    action = parser.parse_args().action
    domain = f"gui/{os.getuid()}"
    target = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    if action == "status":
        raise SystemExit(subprocess.call(["launchctl", "print", domain + "/" + LABEL]))
    if action == "install":
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() or target.is_symlink():
            raise SystemExit(f"已有同名服务配置，未覆盖 {target}")
        with target.open("xb") as f:
            plistlib.dump(config(SCRIPT), f)
        try:
            subprocess.run(["launchctl", "bootstrap", domain, str(target)], check=True)
        except Exception:
            target.unlink()
            raise
    else:
        if target.is_symlink() or plistlib.loads(target.read_bytes()) != config(SCRIPT):
            raise SystemExit("配置不属于本目录，保留原文件")
        if (
            subprocess.call(
                ["launchctl", "print", domain + "/" + LABEL], stdout=subprocess.DEVNULL
            )
            == 0
        ):
            subprocess.run(["launchctl", "bootout", domain, str(target)], check=True)
        target.unlink()


if __name__ == "__main__":
    main()
