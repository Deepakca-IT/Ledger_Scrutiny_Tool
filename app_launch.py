"""Desktop-style launcher for Audit Lite (used by the installed shortcut).

Starts web_server.py hidden, opens the screen in its own Edge/Chrome window and stops
the server when that window is closed, so it behaves like one application. A second
click opens another window of the same running app. Launched by LS_Tool.vbs -> run_app.bat.

The window keeps its own browser profile (window_profile/), so the last company and the
panel choices are remembered. The old Streamlit screen is run_old_ui.bat.
"""
import os
import shutil
import socket
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

CREATE_NO_WINDOW = 0x08000000
PY = os.path.join(HERE, "python", "python.exe")
PROFILE = os.path.join(HERE, "window_profile")
PORT = 8620                     # web_server.PORT; fixed, because the browser remembers per address


def _find_browser():
    """First Chromium browser that supports --app mode, or None."""
    for p in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ):
        if os.path.exists(p):
            return p
    for exe in ("msedge", "chrome"):
        w = shutil.which(exe)
        if w:
            return w
    return None


# Kept here, not imported from web_server: that would load pandas before the window opens.
def _free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _is_ours(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return r.read() == b"audit-lite"
    except Exception:
        return False


def _open_window(browser, url):
    """Show splash.html at once; it moves to the app as soon as the server answers."""
    splash = Path(HERE, "splash.html").as_uri() + "#" + urllib.parse.quote(url, safe="")
    return subprocess.Popen(
        [browser, f"--app={splash}", f"--user-data-dir={PROFILE}", "--no-first-run",
         "--no-default-browser-check", "--disable-background-mode"])


def main():
    browser = _find_browser()
    port = PORT
    while not _free(port):
        if _is_ours(port):              # already open: just another window
            url = f"http://127.0.0.1:{port}"
            if browser:
                _open_window(browser, url)
            else:
                import webbrowser
                webbrowser.open(url)
            return
        port += 1
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([PY, "web_server.py", "--port", str(port), "--no-browser"],
                              cwd=HERE, creationflags=CREATE_NO_WINDOW)
    try:
        if browser:
            _open_window(browser, url).wait()      # until the last window is closed
        else:
            # No Edge or Chrome: use the default browser. The server then runs until sign-out.
            for _ in range(200):
                if _is_ours(port):
                    break
                time.sleep(0.4)
            import webbrowser
            webbrowser.open(url)
            server.wait()
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(server.pid)],
                       creationflags=CREATE_NO_WINDOW,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
