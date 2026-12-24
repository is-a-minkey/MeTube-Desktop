"""Windows dependency checker and downloader: WebView2, FFmpeg, Deno."""
import ctypes
import hashlib
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import certifi

FFMPEG = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
DENO = "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip"
WEBVIEW2 = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
# name: (programs, archive URL, checksum URL)
TOOLS = {
    "FFmpeg": (("ffmpeg.exe", "ffprobe.exe"), FFMPEG + "ffmpeg-n8.1-latest-win64-gpl-8.1.zip",
               FFMPEG + "checksums.sha256"),
    "Deno": (("deno.exe",), DENO, DENO + ".sha256sum"),
}


def ask(text):  # native Yes/No box, usable before WebView2 exists
    return ctypes.windll.user32.MessageBoxW(None, text, "MeTube setup", 0x24) == 6


def tell(text):
    ctypes.windll.user32.MessageBoxW(None, text, "MeTube setup", 0x30)


MINIMUM = {"deno": (2, 3, 0), "node": (22, 0, 0)}  # the oldest versions yt-dlp accepts


def usable(program):
    path = shutil.which(program)
    if not path:
        return False
    try:
        output = subprocess.run([path, "--version"], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=20).stdout
        return tuple(map(int, re.search(r"(\d+)\.(\d+)\.(\d+)", output).groups())) >= MINIMUM[program]
    except (OSError, subprocess.SubprocessError, AttributeError):
        return False


def missing():
    have = {"FFmpeg": all(map(shutil.which, TOOLS["FFmpeg"][0])),
            "Deno": usable("deno") or usable("node")}  # either JavaScript runtime will do
    return [name for name in TOOLS if not have[name]]


def _open(url, timeout=60):
    context = ssl.create_default_context()  # Windows store (company proxies)...
    context.load_verify_locations(certifi.where())  # ...plus certifi for fresh PCs
    return urllib.request.urlopen(url, timeout=timeout, context=context)


def _download(url, dest, progress):
    digest = hashlib.sha256()
    with _open(url) as response, open(dest, "wb") as out:
        total, done = int(response.headers.get("Content-Length") or 0), 0
        while chunk := response.read(1 << 18):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            progress(f"downloading {done * 100 // total}%" if total else f"downloading {done >> 20} MB")
    return digest.hexdigest()


def install(name, bin_dir, progress):
    exes, url, sums_url = TOOLS[name]
    archive_name = url.rsplit("/", 1)[1]
    with _open(sums_url) as response:
        sums = response.read().decode("utf-8-sig", "replace")
    pattern = r"\b[0-9a-fA-F]{64}\b"
    if len(re.findall(pattern, sums)) > 1:  # list of many files: keep our line
        sums = "".join(line for line in sums.splitlines() if line.endswith(archive_name))
    expected = re.search(pattern, sums)
    if not expected:
        raise RuntimeError("no published checksum")
    bin_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        archive = Path(tmp) / archive_name
        if _download(url, archive, progress) != expected[0].lower():
            raise RuntimeError("checksum mismatch")
        progress("installing")
        with zipfile.ZipFile(archive) as bundle:
            for item in bundle.namelist():
                exe = item.rsplit("/", 1)[-1]
                if exe in exes:
                    part = bin_dir / (exe + ".part")
                    with bundle.open(item) as src, open(part, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.replace(part, bin_dir / exe)


def _has_webview2():
    import winreg
    key = r"\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for hive, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"),
                       (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(hive, base + key) as handle:
                if winreg.QueryValueEx(handle, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def ensure_webview2():
    if _has_webview2():
        return True
    if ask("MeTube needs the Microsoft Edge WebView2 Runtime.\n\nDownload it from Microsoft and install it now?"):
        try:
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                setup = Path(tmp) / "MicrosoftEdgeWebview2Setup.exe"
                _download(WEBVIEW2, setup, lambda _: None)
                subprocess.run([str(setup), "/silent", "/install"], check=True)
        except Exception as error:
            tell(f"WebView2 installation failed: {error}")
    return _has_webview2()
