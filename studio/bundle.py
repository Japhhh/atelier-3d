#!/usr/bin/env python3
"""Build a model and write everything Atelier Studio's viewer needs into one folder.

Usage: python3 studio/bundle.py models/<name>/spec.yaml [--out DIR] [--serve [--port N]]

Writes DIR (default exports/<name>/studio/):
  index.html, viewer.css, viewer.js   copied from studio/viewer/
  vendor/                            three.js and the Sculta engine with their licences, so Studio
                                     opens without the internet (from studio/node_modules)
  model.glb                          a fresh Sculta build (--scene, named parts, pivots)
  model.json                         title, version, round, build id, parts, groups, agreed (locked)
                                     values, sources, uncertainty, versions and the check_spec result
  versions.json                      every version so far: a new model that passed its check gets the
                                     next number. builds/ keeps each one's model
  previous.glb                       the last bundle's model, kept when the script has changed,
                                     so the viewer's Before button can show what moved
  photo.<ext>                        the spec's image, for models made from one

It runs the same checks as check_spec.py and records the result (the viewer shows it in the
title bar); a failing check still writes the bundle, so the problem can be looked at.
--serve then serves DIR on 127.0.0.1, read-only. To send feedback to the assistant, use the Studio
server instead: python3 studio/server/studio.py serve <name>.
Exit codes: 0 bundle written and the check passed, 1 written but the check failed, 2 error.
"""
import argparse
import functools
import http.server
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIEWER = Path(__file__).resolve().parent / "viewer"
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import check_spec as cs  # noqa: E402
from decisions import broken, script_settings  # noqa: E402
from feedback import build_id  # noqa: E402
from portable import WINDOWS, replace, temp_folder, utf8_output  # noqa: E402

VIEWER_FILES = ("index.html", "viewer.css", "viewer.js", "live.js", "liveui.js", "export.js", "handles.js", "assistant.js", "end.js",
                "draw.js", "guide.js", "queue.js")
SCULTA_PKG = Path(__file__).resolve().parent / "node_modules" / "sculta-3d"
THREE_PKG = Path(__file__).resolve().parent / "node_modules" / "three"
THREE_VERSION = "0.170.0"
THREE_LOCAL = "./vendor/three/"       # as index.html's import map has it; same folders as the package
THREE_CDN = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}/"
# What viewer.js imports, and what those files import (BufferGeometryUtils, by GLTFLoader too).
THREE_FILES = ("LICENSE", "build/three.module.min.js", "examples/jsm/loaders/GLTFLoader.js",
               "examples/jsm/controls/OrbitControls.js", "examples/jsm/geometries/RoundedBoxGeometry.js",
               "examples/jsm/utils/BufferGeometryUtils.js")
NOT_LIVE = {"chord_tolerance"}        # build quality, not a size a person would try


def read_decisions(spec_dir):
    path = spec_dir / "decisions.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def rounds(decisions):
    """The rounds closed with decisions.py accept, oldest first."""
    out = [h for h in decisions.get("history", []) if isinstance(h, dict) and isinstance(h.get("round"), int)]
    return sorted(out, key=lambda h: h["round"])


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="seconds")


def read_versions(out, decisions, failed=None):
    """[{version, build, at}], oldest first, from versions.json. A model from before that file (or with
    a broken one) gets it from the accepted rounds' builds that weren't kept, then the builds in
    builds/, by age (accepted or not); failed is a build known not to have passed."""
    try:
        kept = json.loads((out / "versions.json").read_text(encoding="utf-8"))
        if isinstance(kept, list) and all(isinstance(v, dict) and type(v.get("version")) is int for v in kept):
            return [{"version": v["version"], "build": v.get("build"), "at": v.get("at")}
                    for v in sorted(kept, key=lambda v: v["version"])]
    except (OSError, ValueError):
        pass
    glbs = {p.stem: p.stat().st_mtime for p in (out / "builds").glob("*.glb")}
    builds = [h.get("build") for h in rounds(decisions) if h.get("build") not in glbs]
    builds += [b for b in sorted(glbs, key=glbs.get) if b != failed]
    return [{"version": n, "build": b, "at": iso(glbs[b]) if b in glbs else None} for n, b in enumerate(builds, 1)]


def number(listed, build, passed):
    """This build's version number, adding it to the list when it's a new model that passed. A failed
    build shows the next number but isn't listed, so the fix takes that number."""
    if listed and listed[-1]["build"] == build:
        return listed[-1]["version"]
    n = listed[-1]["version"] + 1 if listed else 1
    if passed:
        listed.append({"version": n, "build": build, "at": iso(datetime.now().timestamp())})
    return n


def version_rows(listed, decisions, builds):
    """The versions as the viewer shows them: whether each was accepted, and its model if it was kept."""
    closed = {h["build"]: h for h in rounds(decisions) if h.get("build")}
    out = []
    for v in listed:
        h = closed.get(v["build"], {})
        kept = v["build"] and (builds / f"{v['build']}.glb").is_file()
        out.append({**v, "accepted": bool(h.get("accepted")), "edits": h.get("edits", []), "round": h.get("round"),
                    "glb": f"builds/{v['build']}.glb" if kept else None})
    return out


def model_data(spec, decisions, build, check):
    closed = rounds(decisions)
    titles = {g: (v or {}).get("title") for g, v in (spec.get("groups") or {}).items()}
    groups = {g: {"title": str(titles.get(g) or g.replace("_", " ").capitalize()), "parts": members}
              for g, members in cs.group_members(spec).items()}
    return {
        "schema": "atelier.studio-model/1",
        "name": spec.get("name"),
        "title": spec.get("title") or str(spec.get("name", "")).replace("_", " ").capitalize(),
        "units": spec.get("units", "mm"),
        "build": build,
        "version": None,
        "round": (closed[-1]["round"] + 1) if closed else 1,
        "versions": [],
        "parts": spec.get("parts") or {},
        "groups": groups,
        "locked": decisions.get("locked", {}),
        "sources": spec.get("sources") or {},
        "uncertainty": spec.get("uncertainty") or {},
        "check": check,
        "contacts": spec.get("contacts") or [],
        "previous": None,
        "image": None,
        "live": None,
    }


def run_check(spec, script, glb_out):
    """Build with Sculta into glb_out and run check_spec's checks. Returns (check dict, error)."""
    with temp_folder() as tmp:
        glb = Path(tmp) / "model.glb"
        proc = subprocess.run([*cs.SCULTA, "eval", "--json", "--critique", "--scene", "--out", str(glb), str(script)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            result = {}
        if not result.get("parts") or not glb.exists():
            return None, (result.get("error") or proc.stderr.strip() or proc.stdout.strip() or "no GLB written")
        origins = cs.glb_origins(glb, cs.UNIT_PER_M[spec.get("units", "mm")])
        problems = cs.check(spec, result, origins, script)
        if proc.returncode:
            problems.insert(0, f"sculta eval exit {proc.returncode} (3 = strict manifold check failed)")
        shutil.copy(glb, glb_out)
    contacts = [line for line in (result.get("lint") or {}).get("text", "").splitlines() if line.startswith("contacts:")]
    return {"pass": not problems, "problems": problems, "parts": len(result["parts"]),
            "contacts": contacts[0] if contacts else ""}, None


def bundle(spec_path, out=None):
    spec_path = Path(spec_path)
    spec = cs.load_spec(spec_path)
    problems = cs.check_sources(spec, spec_path.parent) + cs.check_groups(spec) + cs.check_faces(spec)
    if problems:
        raise ValueError("; ".join(problems))
    name = spec.get("name")
    script = spec_path.parent / f"{name}.sculta"
    out = Path(out) if out else ROOT / "exports" / str(name) / "studio"
    out.mkdir(parents=True, exist_ok=True)
    build = build_id(script)

    old_json = out / "model.json"
    old = json.loads(old_json.read_text(encoding="utf-8")) if old_json.exists() else None
    new_glb = out / "model.glb.new"
    check, error = run_check(spec, script, new_glb)
    if error:
        raise RuntimeError(f"Sculta build failed: {error}")
    check["problems"] += broken(spec_path)       # agreed values must still hold
    check["pass"] = not check["problems"]

    decisions = read_decisions(spec_path.parent)
    data = model_data(spec, decisions, build, check)
    old_failed = bool(old) and not (old.get("check") or {}).get("pass")
    # before this build joins builds/: that folder may have to say which versions there were
    listed = read_versions(out, decisions, old.get("build") if old_failed else None)
    was = (old.get("version") or next((v["version"] for v in reversed(listed) if v["build"] == old.get("build")), None)) if old else None
    data["version"] = number(listed, build, check["pass"])
    never = old_failed and all(v["build"] != old.get("build") for v in listed)     # (a version can fail later: its spec changed)
    if never and old.get("build") != build and old.get("previous") and (out / "previous.glb").exists():
        # a failed try was never a version: compare its fix with the version before it
        data["previous"] = {"version": None, **old["previous"]} if old["previous"].get("build") != build else None
    elif old and old.get("build") != build and (out / "model.glb").exists():
        replace(out / "model.glb", out / "previous.glb")
        data["previous"] = {"glb": "previous.glb", "build": old.get("build"), "version": was, "round": old.get("round")}
    elif old and old.get("previous") and (out / "previous.glb").exists():
        data["previous"] = {"version": None, **old["previous"]}      # same script as last time: keep its comparison
    replace(new_glb, out / "model.glb")
    builds = out / "builds"                      # every build seen, so earlier versions can be shown
    builds.mkdir(exist_ok=True)
    shutil.copy(out / "model.glb", builds / f"{build}.glb")
    put((json.dumps(listed, indent=2) + "\n").encode(), out / "versions.json")
    data["versions"] = version_rows(listed, decisions, builds)

    image = spec.get("image")
    if image and (spec_path.parent / str(image)).is_file():
        src = spec_path.parent / str(image)
        dest = out / f"photo{src.suffix.lower()}"
        shutil.copy(src, dest)
        data["image"] = {"file": dest.name, "kind": spec.get("image_kind"), "view": spec.get("image_view"),
                         "box": spec.get("image_box")}

    data["live"] = add_live(script, out, data["locked"])
    three_here = add_three(out)
    for f in VIEWER_FILES:
        content = (VIEWER / f).read_bytes()
        if f == "index.html" and not three_here:
            content = content.replace(THREE_LOCAL.encode(), THREE_CDN.encode())
        put(content, out / f)
    tmp = out / "model.json.tmp"                 # viewers reload when model.json changes: never half-written
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    replace(tmp, out / "model.json")
    return out, data


def put(content, dest):
    """Write bytes to dest, unless it holds them already: a page may be loading it right now."""
    if dest.is_file() and dest.read_bytes() == content:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".new")
    tmp.write_bytes(content)
    replace(tmp, dest)


def package_version(folder):
    """An npm package's version, or None if it isn't there."""
    try:
        return json.loads((folder / "package.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


def add_three(out):
    """Copy three.js, which draws the model, into the bundle. Returns False if the right version isn't
    installed (cd studio && npm install): the page then gets it from the internet."""
    if package_version(THREE_PKG) != THREE_VERSION or not all((THREE_PKG / f).is_file() for f in THREE_FILES):
        return False
    vendor = out / "vendor" / "three"
    for f in THREE_FILES:
        put((THREE_PKG / f).read_bytes(), vendor / f)
    put((f"three.js {THREE_VERSION} (npm package three), unmodified; only the files Studio uses.\n"
         "Licence: MIT, see LICENSE in this folder.\n"
         f"Source code: https://github.com/mrdoob/three.js/tree/r{THREE_VERSION.split('.')[1]}\n").encode(), vendor / "SOURCE.txt")
    return True


# The GPL asks for the source of the very version handed over: add the release's commit when the pin
# in portable.py changes (tests/test_live_edit.py fails until then).
SCULTA_COMMITS = {"0.4.7": "72f85d57e766fcaab7cf7d23e638c77cd653566a"}


def add_live(script, out, locked):
    """Copy the Sculta engine and the script into the bundle, for live edits in the page.
    Returns model.json's "live" entry, or None without the engine (cd studio && npm install)."""
    edge, wasm = SCULTA_PKG / "lib" / "edge.mjs", SCULTA_PKG / "wasm" / "sculta.wasm"
    licence = SCULTA_PKG / "LICENSE"             # GPL: the engine never goes into a bundle without it
    if not (edge.is_file() and wasm.is_file() and licence.is_file()):
        return None
    version = package_version(SCULTA_PKG)
    if version not in SCULTA_COMMITS:            # nor without a link to its exact source
        return None
    vendor = out / "vendor" / "sculta"
    for f in (edge, wasm, licence):
        put(f.read_bytes(), vendor / f.name)
    put(script.read_bytes(), out / "model.sculta")
    put((f"Sculta {version} (npm package sculta-3d), unmodified.\n"
         "Licence: GNU General Public License v3.0 or later, see LICENSE in this folder.\n"
         "\nSource code for exactly this version, free to download:\n"
         f"https://github.com/wrong-nebula/sculta/archive/{SCULTA_COMMITS[version]}.tar.gz\n"
         f"(tag v{version}, commit {SCULTA_COMMITS[version]})\n"
         "The Rust libraries it uses are listed, with checksums, in its Cargo.lock: https://crates.io\n").encode(),
        vendor / "SOURCE.txt")
    params = []
    for name, value in script_settings(script.read_text(encoding="utf-8")).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool) and name not in NOT_LIVE:
            params.append({"name": name, "value": value, "step": 1 if isinstance(value, int) else 0.1,
                           "locked": name in locked})
    return {"engine": "vendor/sculta/edge.mjs", "wasm": "vendor/sculta/sculta.wasm", "script": "model.sculta",
            "version": version, "params": params}


# Set here because Windows takes file types from its registry, where .js is often text/plain, and
# browsers refuse to run a module sent as that.
FILE_TYPES = {**http.server.SimpleHTTPRequestHandler.extensions_map,
              ".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript",
              ".json": "application/json", ".wasm": "application/wasm", ".glb": "model/gltf-binary",
              ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


class LocalServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = not WINDOWS     # on Windows it would let two servers share one port
    # Python queues 5 connections; a page opens with a burst of about 20, and one dropped script
    # leaves Studio blank for good
    request_queue_size = 128

    def handle_error(self, request, client_address):
        # a page that reloads or closes drops its connections: not an error worth printing
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def on_free_port(make, port):
    """make(port) for the first free port from `port` (0: any free one)."""
    for p in ([port + i for i in range(20)] if port else []) + [0]:
        try:
            return make(p)
        except OSError:
            continue
    raise OSError(f"no free port from {port}")


def discard_body(handler, limit=8 << 20):
    """Read what a refused request sent, up to a limit: closing with it unread can reset the
    connection, and the page would never see the answer."""
    try:
        left = min(int(handler.headers.get("Content-Length") or 0), limit)
    except ValueError:
        return
    while left > 0:
        got = handler.rfile.read(min(left, 1 << 16))
        if not got:
            return
        left -= len(got)


class ViewerHandler(http.server.SimpleHTTPRequestHandler):
    extensions_map = FILE_TYPES

    def do_POST(self):            # feedback goes through studio/server/studio.py, not this preview
        discard_body(self)
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"error": "Studio is not connected yet"}')

    def log_message(self, *args):
        pass


def main(argv=None):
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--serve", action="store_true", help="serve the bundle on 127.0.0.1 after writing it")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)
    try:
        out, data = bundle(args.spec, args.out)
    except (OSError, ValueError, RuntimeError) as e:
        print(f"ERROR {e}")
        return 2
    check = data["check"]
    print(f"{'PASS' if check['pass'] else 'FAIL'} {data['name']}: bundle in {out} (build {data['build']}, version {data['version']}"
          f"{', previous version ' + str(data['previous']['version']) if (data['previous'] or {}).get('version') else ''})")
    for p in check["problems"]:
        print(f"  - {p}")
    if args.serve:
        handler = functools.partial(ViewerHandler, directory=str(out))
        with on_free_port(lambda p: LocalServer(("127.0.0.1", p), handler), args.port) as httpd:
            print(f"Serving http://127.0.0.1:{httpd.server_address[1]}/  (Ctrl+C to stop)", flush=True)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
    return 0 if check["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
