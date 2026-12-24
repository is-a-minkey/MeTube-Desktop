"""bgutil-pot, the PO token provider MeTube's Docker image runs.

It lets more YouTube videos download without account cookies.
"""
import json
import shutil
import socket
import subprocess
import sys
import zipfile

from deps import _download, _open
from updater import _key

API = "https://api.github.com/repos/jim60105/bgutil-ytdlp-pot-provider-rs/releases/latest"
EXE = "bgutil-pot-windows-x86_64.exe"
PLUGIN = "bgutil-ytdlp-pot-provider-rs.zip"
PORT = 4416  # the plugin's default, which MeTube's connection guard allows


def _version(tag):
    return _key(tag.lstrip("v"))


def installed(data):
    """Folder of the newest complete install, or None."""
    found = [d for d in (data / "pot").glob("v*") if (d / "ready").is_file()]
    return max(found, key=lambda d: _version(d.name), default=None)


def activate(data):  # lets yt-dlp find the plugin
    folder = installed(data)
    if folder and str(folder / "plugin") not in sys.path:
        sys.path.append(str(folder / "plugin"))


def latest():
    with _open(API, timeout=8) as response:
        return json.load(response)


def newer(release, data):
    folder = installed(data)
    return not folder or _version(release["tag_name"]) > _version(folder.name)


def install(data, release, progress):
    target = data / "pot" / release["tag_name"]
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    assets = {asset["name"]: asset for asset in release["assets"]}
    for name in (EXE, PLUGIN):
        url, digest = assets[name]["browser_download_url"], assets[name].get("digest")
        if "sha256:" + _download(url, target / name, progress) != digest:
            raise RuntimeError("checksum mismatch")
    with zipfile.ZipFile(target / PLUGIN) as bundle:
        bundle.extractall(target / "plugin")
    (target / EXE).rename(target / "bgutil-pot.exe")
    (target / "ready").touch()
    for old in (data / "pot").glob("v*"):
        if old != target:
            shutil.rmtree(old, ignore_errors=True)


def start(data):
    """Run the token server for this PC only. It is stopped along with the app."""
    folder = installed(data)
    with socket.socket() as probe:
        if not folder or probe.connect_ex(("127.0.0.1", PORT)) == 0:  # one already runs
            return
    subprocess.Popen([str(folder / "bgutil-pot.exe"), "server", "--host", "127.0.0.1", "--port", str(PORT)],
                     stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr)
