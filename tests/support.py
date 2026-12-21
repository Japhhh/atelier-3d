"""What the tests share: which Chrome to drive, running node, and clearing temporary folders.

`python tests/support.py` checks that nothing will be skipped for want of node, the npm packages or
Chrome, and runs Sculta once each way (Studio's copy, and npx, which downloads it) so both are ready;
CI runs it before the tests.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDIO = ROOT / "studio"
sys.path.insert(0, str(STUDIO))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
from check_spec import SCULTA  # noqa: E402
from portable import sculta, utf8_output  # noqa: E402

utf8_output()              # what the tests print holds "→" too


def find_chrome():
    """$CHROME if it's set, otherwise Chrome where it's normally installed; None if there isn't one."""
    if os.environ.get("CHROME"):
        found = os.environ["CHROME"]
        return found if Path(found).exists() else None
    places = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    places += [Path(os.environ[v]) / "Google" / "Chrome" / "Application" / "chrome.exe"
               for v in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if os.environ.get(v)]
    places += [shutil.which(name) for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")]
    return next((str(p) for p in places if p and Path(p).exists()), None)


CHROME = find_chrome()
HAVE_NODE = bool(shutil.which("node"))
HAVE_ENGINE = HAVE_NODE and (bundle.SCULTA_PKG / "wasm" / "sculta.wasm").is_file()
HAVE_PLAYWRIGHT = (STUDIO / "node_modules" / "playwright-core").exists()
HAVE_BROWSER = HAVE_NODE and HAVE_PLAYWRIGHT and CHROME is not None


def run_node(*args, timeout):
    """Run node in studio/, telling the browser scripts which Chrome to use."""
    env = {**os.environ, "CHROME": CHROME} if CHROME else None
    proc = subprocess.run(["node", *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                          timeout=timeout, cwd=STUDIO, env=env)
    if os.environ.get("CI") and proc.stderr:
        print(f"[{Path(str(args[0])).name}] {proc.stderr.strip()}", flush=True)      # how long pages took to open
    return proc


def last_json(proc):
    """The result line a node script prints last."""
    return json.loads(proc.stdout.strip().splitlines()[-1])


def remove_tree(folder, seconds=10):
    """Delete a temporary folder. A server thread may still be finishing with a file in it, which
    Windows won't delete while it's open, so keep trying for a while; still failing after that is
    an error. Windows also won't delete read-only files, which is what git's objects are."""
    def writable_then_retry(function, path, _):
        os.chmod(path, stat.S_IWRITE)
        function(path)

    end = time.monotonic() + seconds
    while True:
        try:
            shutil.rmtree(folder, onerror=writable_then_retry if os.name == "nt" else None)
            return
        except FileNotFoundError:
            if not Path(folder).exists():
                return
        except OSError:
            if time.monotonic() >= end:
                raise
        time.sleep(0.1)


def main():
    missing = [what for ok, what in (
        (HAVE_NODE, "node isn't on the PATH"),
        (HAVE_PLAYWRIGHT and (bundle.SCULTA_PKG / "wasm" / "sculta.wasm").is_file(),
         "studio/node_modules is missing or incomplete: run npm ci in studio"),
        (CHROME, f"Chrome not found (CHROME={os.environ.get('CHROME') or 'not set'}): install it or set CHROME to its path"),
    ) if not ok]
    for what in missing:
        print(f"::error::Browser tests would be skipped: {what}" if os.environ.get("GITHUB_ACTIONS") else f"ERROR {what}")
    if missing:
        return 1
    print(f"Chrome: {CHROME}", flush=True)
    for command in (SCULTA, sculta(STUDIO / "not-installed")):
        print(f"Sculta: {' '.join(command)}", flush=True)
        code = subprocess.run([*command, "spec"], stdout=subprocess.DEVNULL, timeout=600).returncode
        if code:
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
