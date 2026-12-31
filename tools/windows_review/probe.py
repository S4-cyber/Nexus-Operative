"""Run the bundled Windows paper portal in a fresh, disposable workspace."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    from nexus import gguf_runtime as rt
    from nexus.local_review import example

    store = rt.bundled_store()
    engine = rt.engine_directory(store)
    if sys.platform != "win32" or rt.engine_digest(engine) != rt.WINDOWS_BUNDLE:
        raise RuntimeError("Expected the verified portable Windows worker")
    print("Windows paper review using", rt.worker_name(engine), flush=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    base = "http://127.0.0.1:" + port
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def council(model=None):
        headers = {"Content-Type": "application/json", "Origin": base}
        if model:
            headers["X-Nexus-Local-Review"] = model
        request = urllib.request.Request(
            base + "/api/paper/council", json.dumps(example()).encode(), headers
        )
        with opener.open(request, timeout=180) as reply:
            return json.load(reply)

    with tempfile.TemporaryDirectory(prefix="Nexus test ") as tmp:
        env = dict(os.environ, NEXUS_HEADLESS_MODE="1", NEXUS_PORTABLE_DATA=tmp, NEXUS_PORT=port)
        for key in ("NEXUS_AUDIT_PATH", "NEXUS_RESERVE_PATH", "NEXUS_STRATEGY_MEMORY_PATH"):
            env.pop(key, None)
        args = [sys.executable, "-E", "-s", "-B", "-X", "utf8", str(ROOT / "portable/desktop.py")]
        with subprocess.Popen(args, cwd=tmp, env=env) as server:
            try:
                deadline = time.monotonic() + 60
                while True:
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError("Bundled server did not start")
                    try:
                        with opener.open(base + "/portal", timeout=5) as response:
                            page = response.read()
                        break
                    except OSError:
                        time.sleep(0.25)
                if not all(name in page for name in (b"local-gemma", b"local-deepseek", b"local-stop")):
                    raise RuntimeError("Missing local review controls")
                original = council()
                if (original["governor_decision"] != "NO_ORDER_AUTHORITY"
                        or original["live_orders_enabled"] is not False
                        or original["automatic_paper_orders_enabled"] is not False
                        or not original["research_queue"] or "local_review" in original):
                    raise RuntimeError("Invalid original Council authority or queue")
                with rt.exclusive(store):
                    blocked = council("deepseek")
                    expected_busy = {
                        "model": "deepseek", "status": "busy",
                        "execution_authorized": False, "highlight": None,
                    }
                    if blocked.pop("local_review") != expected_busy or blocked != original:
                        raise RuntimeError("Contended review changed the queue or lost the busy result")
                print("Windows store contention OK, original checklist preserved", flush=True)
                for model in ("deepseek", "gemma"):
                    actual = council(model)
                    review = actual.pop("local_review")
                    choices = [row["task"] for row in original["research_queue"]]
                    pick = review["highlight"]
                    if (actual != original or review["model"] != model
                            or review["execution_authorized"] is not False
                            or (pick is not None and pick not in choices)):
                        raise RuntimeError("Council result changed")
                    expected = "abstained" if pick is None else "agrees" if pick == choices[0] else "disagrees"
                    if review["status"] != expected:
                        raise RuntimeError(f"Review was {review['status']}")
                    with rt.exclusive(store):
                        print(model, expected, "OK, original queue and authority preserved", flush=True)
            finally:
                if server.poll() is None:
                    server.terminate()
                server.wait(timeout=20)


if __name__ == "__main__":
    main()
