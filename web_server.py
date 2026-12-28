"""Audit Lite's web server for the React screen (web_ui/, built into web_dist/).

Runs on this PC only (127.0.0.1). Every call is POST /api/<name> with JSON; the page
logic is in web_pages.py and web_audit.py. Long work runs as a job, one at a time, and
the screen asks for its progress. Starlette and uvicorn already ship with the app.

Run:  python\\python.exe web_server.py [--port N] [--no-browser]"""
import mimetypes
import socket
import sys
import threading
import time
import traceback
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import quote

for _s in (sys.stdout, sys.stderr):        # engines print ✅ / ₹; never fail on that
    if _s is not None and hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from starlette.applications import Starlette                         # noqa: E402
from starlette.concurrency import run_in_threadpool                  # noqa: E402
from starlette.responses import FileResponse, JSONResponse, Response  # noqa: E402
from starlette.routing import Mount, Route                           # noqa: E402
from starlette.staticfiles import StaticFiles                        # noqa: E402

import web_audit                                                     # noqa: E402,F401
import web_pages                                                     # noqa: E402
from web_common import API, JOBS, Download, UserError                # noqa: E402

DIST = HERE / "web_dist"
PORT = 8620
# Some PCs map .js to text/plain in the registry, and browsers then refuse to run it.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")


# ── Jobs ─────────────────────────────────────────────────────────────────────
_jobs, _jobs_lock = {}, threading.Lock()


def start_job(name, params):
    if name not in JOBS:
        raise UserError("Unknown action.")
    with _jobs_lock:
        busy = next((j for j in _jobs.values() if j["state"] == "running"), None)
        if busy:
            raise UserError("Another task is still running. Wait for it to finish.")
        for k in list(_jobs)[:-20]:
            del _jobs[k]
        j = {"id": uuid.uuid4().hex, "name": name, "state": "running", "text": "", "frac": None,
             "started": time.time(), "result": None, "error": ""}
        _jobs[j["id"]] = j

    def run():
        def progress(text, frac=None):
            j["text"], j["frac"] = text, frac
        try:
            j["result"] = JOBS[name](params, progress)
            j["state"] = "done"
        except UserError as e:
            j["error"], j["state"] = str(e), "failed"
        except Exception as e:
            traceback.print_exc()
            j["error"], j["state"] = str(e) or type(e).__name__, "failed"
    threading.Thread(target=run, daemon=True).start()
    return {"id": j["id"]}


def job_status(params):
    j = _jobs.get(params.get("id") or "")
    if not j:
        raise UserError("That task is no longer known. Reload the page.")
    return {**{k: j[k] for k in ("state", "text", "frac", "result", "error")},
            "seconds": round(time.time() - j["started"])}


# ── HTTP ─────────────────────────────────────────────────────────────────────
def _fail(msg, status):
    return JSONResponse({"error": msg}, status_code=status)


async def call(request):
    # A web page on another site cannot send this header, so it cannot use the app.
    if request.headers.get("x-audit-lite") != "1":
        return _fail("Not allowed.", 403)
    name = request.path_params["name"]
    try:
        params = await request.json()
    except ValueError:
        return _fail("Bad request.", 400)
    if not isinstance(params, dict):
        return _fail("Bad request.", 400)
    try:
        if name == "job_start":
            return JSONResponse(start_job(params.get("name"), params.get("params") or {}))
        if name == "job_status":
            return JSONResponse(job_status(params))
        fn = API.get(name)
        if not fn:
            return _fail("Unknown request.", 404)
        r = await run_in_threadpool(fn, params)
        if isinstance(r, Download):
            return Response(r.data, media_type=r.mime,
                            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(r.name)}"})
        return JSONResponse(r)
    except UserError as e:
        return _fail(str(e), 400)
    except Exception as e:
        traceback.print_exc()
        return _fail(f"{type(e).__name__}: {e}", 500)


async def index(request):
    f = DIST / "index.html"
    if not f.exists():
        return Response("The screen is not built yet: run  npm run build  in web_ui.",
                        media_type="text/plain")
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


async def health(request):
    return Response("audit-lite", media_type="text/plain")


class LocalOnly:
    """Refuse requests addressed to any other host name (DNS rebinding)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = dict(scope["headers"]).get(b"host", b"").decode("latin-1").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost"):
                await _fail("Not allowed.", 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


routes = [Route("/api/{name}", call, methods=["POST"]), Route("/health", health), Route("/", index)]
if (DIST / "assets").is_dir():
    routes.append(Mount("/assets", StaticFiles(directory=str(DIST / "assets"))))
app = LocalOnly(Starlette(routes=routes))


def _is_ours(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return r.read() == b"audit-lite"
    except Exception:
        return False


def _free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def main():
    import webbrowser
    import uvicorn
    args = sys.argv[1:]
    browser = "--no-browser" not in args
    port = int(args[args.index("--port") + 1]) if "--port" in args else PORT
    if not _free(port):
        if _is_ours(port):                      # already open: just show it
            if browser:
                webbrowser.open(f"http://127.0.0.1:{port}")
            return
        port = next(p for p in range(port + 1, port + 50) if _free(p))
    try:                                        # one-time old-layout migration
        import migrate
        migrate.migrate_all()
    except Exception:
        traceback.print_exc()
    threading.Thread(target=web_pages.startup_update_check, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    print(f"Audit Lite is running at {url}\nKeep this window open while you use the app.")
    if browser:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
