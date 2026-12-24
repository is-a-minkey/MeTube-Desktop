"""Build the desktop app for the OS this runs on. Output goes to dist/."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import PyInstaller.__main__

os.chdir(Path(__file__).resolve().parent.parent)
if not os.environ.get("SKIP_UI"):
    pnpm = shutil.which("pnpm") or sys.exit("pnpm not found")
    subprocess.run([pnpm, "install", "--frozen-lockfile"], cwd="ui", check=True)
    subprocess.run([pnpm, "run", "build"], cwd="ui", check=True)
args = [
    "desktop/launcher.py", "--name=MeTube", "--windowed", "--noconfirm", "--paths=app",
    f"--add-data=ui/dist/metube/browser{os.pathsep}ui/dist/metube/browser",
    "--hidden-import=engineio.async_drivers.aiohttp",
    "--collect-all=yt_dlp_ejs",
    "--collect-all=curl_cffi",
    "--hidden-import=sysconfig",  # used by the downloaded PO token plugin
    "--copy-metadata=yt-dlp",  # the updater compares versions
]
if sys.platform == "win32":  # one MeTube.exe; FFmpeg and Deno are fetched on first run
    args += ["--onefile", "--icon=ui/src/favicon.ico"]
else:
    deno = shutil.which("deno") or sys.exit("deno not found: run this through `uv run`")
    args.append(f"--add-binary={deno}{os.pathsep}bin")
PyInstaller.__main__.run(args)
