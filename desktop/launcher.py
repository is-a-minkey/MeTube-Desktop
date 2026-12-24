"""MeTube as a desktop app: server in a child process, UI in a native window."""
import json
import multiprocessing
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pot
import updater

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
HOME = Path.home()
if sys.platform == "win32":
    DATA = Path(os.environ.get("APPDATA", HOME)) / "MeTube"
elif sys.platform == "darwin":
    DATA = HOME / "Library/Application Support/MeTube"
else:
    DATA = HOME / ".local/share/metube"
DATA.mkdir(parents=True, exist_ok=True)
PORT = int(os.environ.get("METUBE_DESKTOP_PORT", "18081"))
BROWSER_FILE = DATA / "cookies-browser.txt"
BROWSERS = ["firefox", "chrome", "edge", "brave", "opera", "vivaldi", "chromium"]
BROWSERS += ["safari"] if sys.platform == "darwin" else []


def chosen_browser():
    try:
        name = BROWSER_FILE.read_text().strip()
    except OSError:
        return ""
    return name if name in BROWSERS else ""


def title():
    browser = chosen_browser()
    return f"MeTube (cookies from {browser.title()})" if browser else "MeTube"

# Everything down to serve() also applies to the download child processes.
if sys.stdout is None or sys.stderr is None:  # windowed builds have no console
    sys.stdout = sys.stderr = open(DATA / "metube.log", "a", encoding="utf-8", buffering=1)

BIN = DATA / "bin"  # tools fetched by deps.py
extra = [str(BIN), str(ROOT / "bin")]
if sys.platform == "darwin":  # apps opened from Finder miss Homebrew's PATH
    extra += ["/opt/homebrew/bin", "/usr/local/bin"]
os.environ["PATH"] = os.pathsep.join(extra + [os.environ.get("PATH", "")])

updater.activate(DATA)  # before anything imports yt_dlp
pot.activate(DATA)

if sys.platform == "win32":  # stop ffmpeg/deno from flashing console windows
    _popen_init = subprocess.Popen.__init__

    def _quiet_init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        _popen_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _quiet_init


def stop(pid):
    """End the server together with its yt-dlp and ffmpeg children."""
    import psutil
    try:
        root = psutil.Process(pid)
        procs = root.children(recursive=True) + [root]
    except psutil.NoSuchProcess:
        return
    for p in procs:
        try:
            p.terminate()
        except psutil.NoSuchProcess:
            pass
    for p in psutil.wait_procs(procs, timeout=5)[1]:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass


def serve():
    def watch_parent():  # don't outlive the window if the app is force-quit
        multiprocessing.parent_process().join()
        stop(os.getpid())

    threading.Thread(target=watch_parent, daemon=True).start()
    downloads = Path(os.environ.setdefault("DOWNLOAD_DIR", str(HOME / "Downloads" / "MeTube")))
    downloads.mkdir(parents=True, exist_ok=True)
    os.environ.update(HOST="127.0.0.1", PORT=str(PORT), STATE_DIR=str(DATA),
                      BASE_DIR=str(ROOT), URL_PREFIX="/", HTTPS="false")
    if not hasattr(signal, "SIGKILL"):  # Windows; MeTube's cancel() refers to it
        signal.SIGKILL = signal.SIGTERM
    options = json.loads(os.environ.get("YTDL_OPTIONS") or "{}")
    options.setdefault("js_runtimes", {"deno": {}, "node": {}})  # default is Deno only
    if pot.installed(DATA):  # yt-dlp's PO Token Guide pairs a provider with mweb
        extractor = options.setdefault("extractor_args", {})
        extractor.setdefault("youtube", {}).setdefault("player_client", ["default", "mweb"])
    browser = chosen_browser()
    if browser:  # --cookies-from-browser; never with "cookiefile", which yt-dlp writes back to
        options["cookiesfrombrowser"] = [browser]
        options.pop("cookiefile", None)
    os.environ["YTDL_OPTIONS"] = json.dumps(options)
    updater.activate(DATA)
    pot.activate(DATA)
    pot.start(DATA)
    sys.path.insert(0, str(ROOT / "app"))
    from aiohttp import web
    import main
    if browser:  # otherwise an uploaded cookies.txt would collect every browser cookie
        override = main.config.set_runtime_override
        main.config.set_runtime_override = lambda k, v: None if k == "cookiefile" else override(k, v)
    if os.path.exists(main.COOKIES_PATH):
        main.config.set_runtime_override("cookiefile", main.COOKIES_PATH)
    web.run_app(main.app, host="127.0.0.1", port=PORT)


def listening():
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def message(text):
    import webview
    webview.create_window("MeTube", html=f"<p style='font-family:sans-serif'>{text}</p>")
    webview.start()


SETUP_PAGE = """<body style="font-family:Segoe UI,sans-serif;background:#1e2327;color:#eee;padding:40px">
<h2>Starting MeTube</h2><ul id="list"></ul><script>
function show(key, text) {
  const item = document.getElementById(key) || list.appendChild(document.createElement("li"));
  item.id = key; item.textContent = key + ": " + text;
}</script></body>"""


def run():
    import webview
    from webview.menu import Menu, MenuAction
    if listening():
        return message(f"MeTube is already running, or port {PORT} is in use.")
    missing, agreed = [], False
    if sys.platform == "win32":
        import deps
        if not deps.ensure_webview2():
            return deps.tell("MeTube can't run without WebView2.")
        missing = deps.missing()
        agreed = bool(missing) and deps.ask(
            f"Not found on this PC: {', '.join(missing)}.\n"
            f"(Node.js 22 or newer also works in place of Deno.)\n\n"
            f"Download from github.com (roughly 200 MB or more) into\n{BIN}?")
    webview.settings["ALLOW_DOWNLOADS"] = True
    window = webview.create_window(title(), html=SETUP_PAGE, width=1200, height=850)
    closed = threading.Event()
    window.events.closed += closed.set
    server, lock = None, threading.Lock()
    shown = {}

    def status(key, text):
        if closed.is_set():
            raise SystemExit  # ends the background thread, aborting a download
        if shown.get(key) != text:
            shown[key] = text
            window.evaluate_js(f"show({json.dumps(key)}, {json.dumps(text)})")

    def boot():
        if sys.platform == "win32":
            status("WebView2", "found")
            node = deps.usable("node")
            status("Node.js", "found" if node else "not found (22 or newer)")
            for name in deps.TOOLS:
                text = "missing" if name in missing else "found"
                if name == "Deno" and node and not deps.usable("deno"):
                    text = "not needed, using Node.js"
                status(name, text)
            failed = []
            for name in missing if agreed else []:
                try:
                    deps.install(name, BIN, lambda text: status(name, text))
                    status(name, "installed")
                except Exception as error:
                    status(name, f"failed: {error}")
                    failed.append(name)
            if failed:
                deps.tell(f"Couldn't download {', '.join(failed)}. MeTube will start, but some "
                          "downloads may fail. It will ask again next launch.")
        version = updater.current(DATA)
        status("yt-dlp", f"{version}, checking for updates")
        try:
            newest, release = updater.latest()
            if updater.newer(newest, version) and window.create_confirmation_dialog(
                    "MeTube", f"yt-dlp {newest} is available (you have {version}). Update now?"):
                updater.update(DATA, release, lambda text: status("yt-dlp", text))
                version = newest
            status("yt-dlp", version)
        except Exception as error:
            status("yt-dlp", f"{version} (update failed: {error})")
            time.sleep(3)
        if sys.platform == "win32":
            status("PO token provider", "checking")
            try:
                release = pot.latest()
                if pot.newer(release, DATA) and window.create_confirmation_dialog(
                        "MeTube", f"Install the PO token provider bgutil-pot {release['tag_name']} from github.com?\n\n"
                                  "It lets more YouTube videos download without cookies."):
                    pot.install(DATA, release, lambda text: status("PO token provider", text))
            except Exception as error:
                status("PO token provider", f"check or install failed: {error}")
                time.sleep(3)
            folder = pot.installed(DATA)
            status("PO token provider", folder.name if folder else "not installed")
        with lock:
            start_server()

    def start_server():
        nonlocal server
        if closed.is_set():
            return
        server = multiprocessing.Process(target=serve)
        server.start()
        deadline = time.time() + 90
        while not listening() and server.is_alive() and time.time() < deadline:
            time.sleep(0.2)
        if closed.is_set():
            return
        if listening():
            window.load_url(f"http://127.0.0.1:{PORT}")
        else:
            window.load_html(f"<p>MeTube could not start. Log: {DATA / 'metube.log'}</p>")

    def approve(browser):
        name = browser.title()
        if not window.create_confirmation_dialog(
                f"Use {name} cookies?",
                f"MeTube will download as the account signed in to {name}. YouTube can ban accounts used "
                "with downloaders, so a spare account is safer.\n\nMeTube restarts to apply this. Continue?"):
            return False
        try:
            from yt_dlp.cookies import extract_cookies_from_browser
            jar = extract_cookies_from_browser(browser)
        except Exception as error:
            hint = "\n\nOn Windows, Chrome and Edge usually block this. Firefox works."
            window.create_confirmation_dialog(
                f"Couldn't read {name} cookies", f"{error}{hint if sys.platform == 'win32' else ''}")
            return False
        if not any(cookie.name == "LOGIN_INFO" for cookie in jar):
            window.create_confirmation_dialog(
                "No YouTube sign-in found", f"Sign in to YouTube in {name} for these cookies to help there.")
        return True

    def choose(browser):
        if browser and not approve(browser):
            return
        BROWSER_FILE.write_text(browser)
        window.set_title(title())
        with lock:
            if server:  # queued downloads resume after the restart
                window.load_html("<p>Restarting MeTube...</p>")
                stop(server.pid)
                start_server()

    def action(label, browser):
        return MenuAction(label, lambda: threading.Thread(target=choose, args=(browser,), daemon=True).start())

    items = [action("Off", "")]
    items += [action("Firefox (most reliable)" if b == "firefox" else b.title(), b) for b in BROWSERS]
    try:
        # private_mode=False keeps the UI's saved settings between launches.
        webview.start(boot, menu=[Menu("Cookies from browser", items)],
                      private_mode=False, storage_path=str(DATA / "webview"))
    finally:
        if server:
            stop(server.pid)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    run()
