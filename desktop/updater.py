"""Keep yt-dlp current: newer releases are downloaded into the app's data folder."""
import importlib.metadata
import json
import multiprocessing
import re
import shutil
import sys
import zipfile

from deps import _download, _open

PYPI = "https://pypi.org/pypi/"


def _key(version):
    return tuple(int(part) for part in version.split(".") if part.isdigit())


def newer(a, b):
    return _key(a) > _key(b)


def _downloaded(data):
    found = [d for d in (data / "yt-dlp").glob("*") if d.name.replace(".", "").isdigit()]
    return sorted(found, key=lambda d: _key(d.name))


def current(data):
    return max([importlib.metadata.version("yt-dlp")] + [d.name for d in _downloaded(data)], key=_key)


def activate(data):
    """Put a downloaded yt-dlp ahead of the built-in one, if it is newer."""
    found = _downloaded(data)
    if found and newer(found[-1].name, importlib.metadata.version("yt-dlp")):
        sys.path.insert(0, str(found[-1]))


def _json(url, timeout=60):
    with _open(url, timeout) as response:
        return json.load(response)


def latest():
    release = _json(PYPI + "yt-dlp/json", timeout=8)
    return release["info"]["version"], release


def _probe(path):  # child process: does the new version really load?
    sys.path.insert(0, path)
    import yt_dlp
    import yt_dlp_ejs
    assert yt_dlp.__file__.startswith(path) and yt_dlp_ejs.__file__.startswith(path)
    yt_dlp.YoutubeDL({"quiet": True}).close()


def update(data, release, progress):
    version = release["info"]["version"]
    # each yt-dlp release needs one exact version of its JavaScript solver package
    ejs = re.search(r"yt-dlp-ejs==([\d.]+)", " ".join(release["info"]["requires_dist"]))[1]
    staging = data / "yt-dlp" / (version + ".part")
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    for item in (release, _json(f"{PYPI}yt-dlp-ejs/{ejs}/json")):
        wheel = next(f for f in item["urls"] if f["filename"].endswith("-py3-none-any.whl"))
        archive = staging / wheel["filename"]
        if _download(wheel["url"], archive, progress) != wheel["digests"]["sha256"]:
            raise RuntimeError("checksum mismatch")
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(staging)
        archive.unlink()
    probe = multiprocessing.Process(target=_probe, args=(str(staging),))
    probe.start()
    probe.join(90)
    if probe.exitcode != 0:
        probe.kill()
        raise RuntimeError("the new version didn't load, keeping the old one")
    staging.rename(staging.with_name(version))
    for old in _downloaded(data)[:-1]:
        shutil.rmtree(old, ignore_errors=True)
