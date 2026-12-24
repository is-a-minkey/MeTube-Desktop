# MeTube desktop

**Windows:** run `MeTube.exe`. At launch it checks for WebView2, FFmpeg and Node.js 22+ or Deno, and asks before
downloading anything missing. FFmpeg and Deno go to `%APPDATA%\MeTube\bin` (delete it to fetch them again).

Building needs [uv](https://docs.astral.sh/uv/), Node.js and pnpm. macOS and Linux builds also need ffmpeg.

Build, from the project root (the app lands in `dist/`):

    uv run --python 3.13 --with pywebview --with psutil --with pyinstaller python desktop/build.py

On Linux use `--with "pywebview[qt]"` instead of `--with pywebview`.

No local toolchain? Push to your GitHub fork and run Actions > desktop, then download the artifact.
The app is unsigned, so Windows/macOS will warn on first launch.

- Downloads: `~/Downloads/MeTube` (override with `DOWNLOAD_DIR`)
- Settings, queue and log: `%APPDATA%\MeTube`, `~/Library/Application Support/MeTube` or `~/.local/share/metube`
- YouTube without cookies (Windows): the app offers to install
  [bgutil-pot](https://github.com/jim60105/bgutil-ytdlp-pot-provider-rs) and runs it on 127.0.0.1:4416.
  Private, members-only and age-restricted videos still need cookies (see below).
- Cookies menu: yt-dlp's `--cookies-from-browser` with a choice of browser. While one is selected, an
  uploaded cookies.txt is ignored. On Windows, Chrome and Edge usually can't be read; Firefox works.
- Listens on 127.0.0.1:18081 only (override with `METUBE_DESKTOP_PORT`)
- At launch it also looks for a newer yt-dlp on PyPI and asks before installing it into the
  `yt-dlp` folder next to the log (delete that folder to go back to the built-in one).

MeTube is AGPL-3.0: if you share the app, share its source too.
