#!/usr/bin/env python3
"""Do what somebody new to Atelier does, with the commands the README prints, and check each one works.

  python tests/new_user.py journey             get Atelier, the skill's first-time setup, check the sample
                                               models, preview one, a whole feedback round with the live
                                               server, export
  python tests/new_user.py blender             SKILL.md's "For Blender" block, then test_make_blend.py
                                               (needs $BLENDER, the path of the Blender program)
  python tests/new_user.py get-blender --to D  download the pinned Blender (Windows and Linux) into D, check
                                               it against its published SHA-256 and unpack it

Everything happens in a copy of the project, in a folder with a space and an accent in its path, with a
made-up home folder: nothing is written into models/ here or into your own ~/.claude.

What a person types runs in Windows PowerShell with its out-of-the-box rule against scripts (bash on Mac
and Linux). What Claude types runs in Git Bash, as Claude Code does. Nothing is ever skipped: a step that
can't run fails. Used by .github/workflows/new-user.yml; not a unittest, so discovery leaves it alone.
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "skill" / "scripts"))
from portable import WINDOWS, alive, utf8_output  # noqa: E402

PYTHON = "python" if WINDOWS else "python3"
MODELS = ["stool", "mug", "enclosure", "bracket", "plant_pot"]
STOOL_PARTS = ["leg_1", "leg_2", "leg_3", "seat"]
PREVIEW_PORT = 8765
JS_TYPES = ("text/javascript", "application/javascript")      # what a browser accepts for a module
JPEG = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2Q=="

# ---------- the commands the README gives a new user ----------
# The same on Windows, Mac and Linux. Claude Code finds .claude/skills/atelier in the folder it's started in,
# so there is nothing to install. `claude` itself isn't run here: it needs somebody to sign in.
URL = "https://github.com/Japhhh/atelier-3d.git"
GET = f"git clone {URL}\ncd atelier-3d"
START = "claude"
CHECK = PYTHON + " skill/scripts/check_spec.py models/{}/spec.yaml"
PREVIEW = PYTHON + " studio/bundle.py models/stool/spec.yaml --serve"

# ---------- the older way in ----------
# The README used to have people link the skill into their home folder. Those links must keep working.
# USERPROFILE, because that is where Claude Code looks; PowerShell's own $HOME can be a network drive.
# A junction, because a symbolic link needs admin rights or Developer Mode on Windows.
LINK = ('mkdir -Force "$env:USERPROFILE\\.claude\\skills" | Out-Null\n'
        'New-Item -ItemType Junction -Path "$env:USERPROFILE\\.claude\\skills\\atelier" -Target "$PWD\\skill"'
        if WINDOWS else
        'mkdir -p ~/.claude/skills\nln -s "$PWD/skill" ~/.claude/skills/atelier')

# ---------- Blender ----------
BLENDER_VERSION = "5.2.6"         # the LTS release; hashes from blender-5.2.6.sha256 beside the downloads
BLENDER_FILES = {
    "win32": ("blender-5.2.6-windows-x64.zip", "005457c5228eb777adadc3587a8d8eef864cac730b92001f6cffd1918c1f033e"),
    "linux": ("blender-5.2.6-linux-x64.tar.xz", "cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e"),
}


def check(ok, what, detail=""):
    if not ok:
        raise AssertionError(f"expected, but not so: {what}" + (f"\n{detail}" if detail else ""))
    print(f"  ok: {what}", flush=True)


def until(ready, seconds, what, detail=lambda: ""):
    end = time.monotonic() + seconds
    while True:
        got = ready()
        if got:
            return got
        if time.monotonic() >= end:
            raise AssertionError(f"waited {seconds} s for {what}\n{detail()}")
        time.sleep(0.2)


# ---------- running commands ----------
def git_bash():
    """The Git Bash Claude Code uses. Not whichever bash is first: System32's starts Linux (WSL)."""
    git = shutil.which("git")
    for folder in Path(git).resolve().parents if git else []:
        if (folder / "bin" / "bash.exe").is_file() and (folder / "usr").is_dir():
            return str(folder / "bin" / "bash.exe")
    raise AssertionError(f"Git Bash not found beside git ({git})")


class Command:
    """One command line running in a shell, its output kept in a file (a pipe would hang on Windows
    when a grandchild outlives the shell)."""
    count = 0

    def __init__(self, ctx, text, claude=False, env=None, cwd=None):
        Command.count += 1
        self.log = ctx.work / f"log-{Command.count}.txt"
        if WINDOWS and not claude:
            shell = "PowerShell"
            args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Restricted", "-Command",
                    f"$ErrorActionPreference = 'Stop'\n{text}\nexit $LASTEXITCODE"]
        else:
            shell = "Git Bash" if WINDOWS else "bash"
            script = ctx.work / f"command-{Command.count}.sh"
            script.write_bytes(f"set -e\n{text}\n".encode())      # not write_text: bash needs LF
            args = [git_bash() if WINDOWS else "bash", str(script)]
        print(f"\n[{shell}] " + text.replace("\n", "\n    "), flush=True)
        self.text, self.started = text, time.monotonic()
        full = {**os.environ, **(env or {})}
        if WINDOWS:           # GitHub starts us from PowerShell 7, whose module list breaks Windows' own PowerShell
            full = {k: v for k, v in full.items() if k.upper() != "PSMODULEPATH"}
        with open(self.log, "wb") as out:
            self.proc = subprocess.Popen(args, cwd=cwd or ctx.project, stdin=subprocess.DEVNULL, stdout=out,
                                         stderr=subprocess.STDOUT, env=full,
                                         **({} if WINDOWS else {"start_new_session": True}))
        ctx.running.append(self)

    def output(self):
        return self.log.read_bytes().decode("utf-8", errors="replace").replace("\r\n", "\n")

    def finish(self, seconds):
        """Wait for it to end by itself; returns its exit code."""
        try:
            code = self.proc.wait(seconds)
        except subprocess.TimeoutExpired:
            self.stop()
            raise AssertionError(f"still running after {seconds} s: {self.text}\n--- output\n{self.output()}") from None
        print(f"  exit {code} after {time.monotonic() - self.started:.1f} s", flush=True)
        return code

    def stop(self):
        """Stop it and everything it started."""
        if self.proc.poll() is not None:
            return
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
        else:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(10)
            except ProcessLookupError:
                pass
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc.wait(20)


class Context:
    def __init__(self, work, port):
        self.work, self.port = work, port
        self.project = work / "Atelier é test" / "atelier-3d"
        self.home = work / "Zoë Home"
        self.pointer = self.project / ".claude" / "skills" / "atelier" / "SKILL.md"
        self.link = self.home / ".claude" / "skills" / "atelier"
        self.running = []

    def run(self, text, seconds=300, claude=False, env=None, code=0, cwd=None):
        """Run a command to its end and return its output; the wrong exit code fails, showing the output."""
        cmd = Command(self, text, claude, env, cwd)
        got = cmd.finish(seconds)
        out = cmd.output()
        if got != code:
            raise AssertionError(f"exit {got}, expected {code}: {text}\n--- output\n{out}")
        shown = out.strip().splitlines()
        print("\n".join(f"  | {line}" for line in shown[-15:]), flush=True)
        return out

    def studio(self, args, **kw):
        """A studio.py command, as Claude runs it."""
        return self.run(f"{PYTHON} studio/server/studio.py {args}", claude=True, **kw)


def copy_project(ctx):
    """What a fresh clone holds: the files git knows, as they are now, and none of the ignored ones."""
    names = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    for name in filter(None, names):
        if (REPO / name).is_file():
            (ctx.project / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, ctx.project / name)
    check((ctx.project / "skill" / "SKILL.md").is_file(), f"copied the project to {ctx.project}")
    ctx.home.mkdir()


# ---------- the steps ----------
def compare_readme(ctx):
    """Warn when the README words a command differently from what is run here."""
    readme = (ctx.project / "README.md").read_text(encoding="utf-8")
    missing = [line for text in (GET, START, CHECK.format("stool"), PREVIEW) for line in text.split("\n")
               if line not in readme.splitlines()]
    for line in missing:
        print(f"{'::warning::' if os.environ.get('GITHUB_ACTIONS') else 'WARNING '}not in README.md: {line}", flush=True)
    if not missing:
        print("  ok: README.md gives these same commands", flush=True)


def get_atelier(ctx):
    """The README's own commands, in a folder of their own. Git is told to fetch this checkout when it's
    asked for the GitHub address, so what's tested is this version, not the published one."""
    compare_readme(ctx)
    if WINDOWS:
        policy = ctx.run("Get-ExecutionPolicy").strip()
        check(policy == "Restricted", f"PowerShell refuses scripts, as on a new Windows PC ({policy})")
    folder = ctx.work / "Téléchargements new"
    folder.mkdir()
    ctx.run(f"{GET}\ngit status --short", cwd=folder, env={
        "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{REPO.as_posix()}.insteadOf", "GIT_CONFIG_VALUE_0": URL})
    pointer = folder / "atelier-3d" / ".claude" / "skills" / "atelier" / "SKILL.md"
    check(pointer.is_file() and not pointer.is_symlink(), "the download has the skill where Claude Code looks for it")
    check(pointer.read_bytes().startswith(b"---\nname: atelier\n"), "and it reads as a skill called atelier")


def first_time(ctx):
    """What Claude does the first time: follow .claude/skills/atelier/SKILL.md."""
    text = ctx.pointer.read_text(encoding="utf-8")
    target = re.search(r"\$\{CLAUDE_SKILL_DIR\}/([^`\s]+)", text)
    check(target and os.path.samefile(ctx.pointer.parent / target.group(1), ctx.project / "skill" / "SKILL.md"),
          "it leads to skill/SKILL.md")
    blocks = re.findall(r"```bash\n(.*?)```", text, re.S)
    check(len(blocks) == 1, "it has one block of commands")
    lock = ctx.project / "studio" / "package-lock.json"
    before = lock.read_bytes()
    ctx.run(blocks[0].strip(), 600, claude=True)
    for f in ("lib/edge.mjs", "wasm/sculta.wasm", "LICENSE"):
        check((ctx.project / "studio" / "node_modules" / "sculta-3d" / f).is_file(), f"installed sculta-3d/{f}")
    check(lock.read_bytes() == before, "it changed none of the project's own files, so updating with git still works")


def link_skill(ctx):
    """Somebody who linked the skill the older way: Claude Code then uses the link, which is the same skill."""
    skill = ctx.project / "skill"
    ctx.run(LINK, 60, env={"USERPROFILE": str(ctx.home)} if WINDOWS else {"HOME": str(ctx.home)})
    check(ctx.link.is_dir(), f"{ctx.link} is there")
    check(os.path.samefile(ctx.link, skill) and os.path.realpath(ctx.link) != os.path.abspath(ctx.link),
          "it is a link to the project's skill folder, not a copy")
    check((ctx.link / "SKILL.md").read_text(encoding="utf-8").startswith("---\nname: atelier\n"),
          "SKILL.md reads through the link")
    script = shlex.quote((ctx.link / "scripts" / "check_spec.py").as_posix())
    out = ctx.run(f"{PYTHON} {script} models/stool/spec.yaml", claude=True)
    check("PASS" in out, "check_spec.py runs through the link, imports and all")
    new = skill / "added-later.txt"
    new.write_text("first", encoding="utf-8")
    first = (ctx.link / new.name).read_text(encoding="utf-8")
    new.write_text("edited", encoding="utf-8")
    second = (ctx.link / new.name).read_text(encoding="utf-8")
    new.unlink()
    check((first, second) == ("first", "edited") and not (ctx.link / new.name).exists(),
          "files added, edited and removed in the project show through the link")


def check_models(ctx):
    failed = []
    for name in MODELS:
        try:
            check("PASS" in ctx.run(CHECK.format(name)), f"{name} passes its build check")
        except AssertionError as e:
            print(f"  FAILED {name}: {e}", flush=True)
            failed.append(name)
    check(not failed, "all five sample models pass", f"failed: {', '.join(failed)}")


def request(port, method, path, body=None):
    """One request, sent the way the page sends it. Returns (status, content type, bytes)."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    headers = {"Origin": f"http://127.0.0.1:{port}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        c.request(method, path, data, headers)
        r = c.getresponse()
        return r.status, (r.getheader("Content-Type") or "").split(";")[0], r.read()
    finally:
        c.close()


def api(port, method, path, body=None):
    status, _, raw = request(port, method, path, body)
    if status != 200:
        raise AssertionError(f"{method} {path} answered {status}: {raw[:2000]!r}")
    return json.loads(raw)


def answers(port):
    try:
        request(port, "GET", "/")
        return True
    except OSError:
        return False


def look_at_page(port):
    """Load the page and every script it imports, as a browser would; returns model.json."""
    status, kind, page = request(port, "GET", "/")
    check((status, kind) == (200, "text/html"), f"the page opens ({status} {kind})")
    html = page.decode("utf-8")
    todo = re.findall(r'<script[^>]*\ssrc="([^":]+)"', html)
    check(todo, "the page names its script")
    seen = []
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.append(name)
        status, kind, body = request(port, "GET", f"/{name}")
        check(status == 200 and kind in JS_TYPES, f"{name} is served as a script ({status} {kind})")
        todo += re.findall(r'^import .*? from "\./([^"]+)"', body.decode("utf-8"), re.M)
    check(len(seen) > 3, f"found the page's {len(seen)} scripts")
    status, kind, _ = request(port, "GET", "/viewer.css")
    check((status, kind) == (200, "text/css"), f"viewer.css ({status} {kind})")
    status, kind, body = request(port, "GET", "/model.json")
    check((status, kind) == (200, "application/json"), f"model.json ({status} {kind})")
    model = json.loads(body)
    check(model["name"] == "stool" and model["check"]["pass"], "model.json is the stool, with its checks passed",
          json.dumps(model["check"]))
    check(model["live"], "Try sizes has its engine")
    status, kind, _ = request(port, "GET", "/" + model["live"]["engine"])
    check(status == 200 and kind in JS_TYPES, f"the engine's script ({status} {kind})")
    status, kind, body = request(port, "GET", "/" + model["live"]["wasm"])
    check((status, kind, body[:4]) == (200, "application/wasm", b"\0asm"), f"the engine ({status} {kind})")
    status, _, body = request(port, "GET", "/model.glb")
    check(status == 200 and glb_names(body) == STOOL_PARTS, "model.glb holds the four named parts")
    return model


def preview(ctx):
    check(not answers(ctx.port), f"port {ctx.port} is free")
    cmd = Command(ctx, PREVIEW + ("" if ctx.port == PREVIEW_PORT else f" --port {ctx.port}"))
    try:
        until(lambda: "Serving http" in cmd.output() or cmd.proc.poll() is not None, 180, "the preview to start", cmd.output)
        check(cmd.proc.poll() is None and f"Serving http://127.0.0.1:{ctx.port}/" in cmd.output(),
              "it prints the address to open", cmd.output())
        look_at_page(ctx.port)
    finally:
        cmd.stop()
        print("  --- the preview's output\n" + cmd.output(), flush=True)
    until(lambda: not answers(ctx.port), 10, "the preview to stop")


def comment(model, text):
    """A comment on the seat, as viewer.js sends it."""
    return {"schema": "atelier.feedback/1", "model": "stool", "build": model["build"], "round": model["round"],
            "kind": "comment", "part": "seat", "group": None, "face": "top", "point_mm": [0, 120, 300],
            "normal": [0, 0, 1], "camera": None, "text": text, "edit": None, "measure": None, "screenshot": None,
            "created": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "picture": JPEG}


def live_round(ctx):
    session = ctx.project / "exports" / "stool" / "session"
    wait = f"{PYTHON} studio/server/studio.py wait stool"
    serve = Command(ctx, f"{PYTHON} studio/server/studio.py serve stool --no-open", claude=True)
    pid = None
    try:
        until(lambda: "Ctrl+C to stop" in serve.output() or serve.proc.poll() is not None, 180, "Studio to start", serve.output)
        found = re.search(r"Studio for stool: http://127\.0\.0\.1:(\d+)/", serve.output())
        check(found, "Studio starts and prints its address", serve.output())
        port = int(found.group(1))
        pid = json.loads((session / "server.json").read_text(encoding="utf-8"))["pid"]
        model = look_at_page(port)
        check(f"http://127.0.0.1:{port}/" in ctx.studio("status stool"), "status gives the address")

        def poll(since=0):
            return api(port, "GET", f"/api/session?since={since}")

        def listening(cmd):
            until(lambda: cmd.proc.poll() is not None or poll()["state"] == "listening", 60, "the page to say Claude is listening", cmd.output)
            check(cmd.proc.poll() is None, "wait blocks, and the page shows that Claude is listening", cmd.output())

        waiting = Command(ctx, wait, claude=True)
        listening(waiting)
        text = "a bit rounder at the edge, café × 2 → softer"
        sent = api(port, "POST", "/api/feedback", comment(model, text))
        code, out = waiting.finish(30), waiting.output()
        check(code == 0 and f"[{sent['id']}] comment on seat" in out and text in out,
              "wait hands over the comment, accents and all", out)
        folder = ctx.project / "models" / "stool" / "feedback"
        saved = json.loads((folder / f"{sent['id']}.json").read_text(encoding="utf-8"))
        check(saved["text"] == text and (folder / saved["screenshot"]).is_file(), "the comment and its picture are saved")

        answer = "I'd round it 8 mm (4 → 8 é). Go ahead?"
        ctx.studio(f"reply stool {shlex.quote(answer)} --ask --about {sent['id']}")
        said = [e for e in poll()["events"] if e["type"] == "reply"][-1]
        check((said["text"], said["options"]) == (answer, ["Yes", "Not now"]), "the reply reaches the page with its buttons", repr(said))
        api(port, "POST", "/api/answer", {"to": said["id"], "choice": "Yes"})
        check("'Yes'" in ctx.studio("wait stool --timeout 30"), "wait hands over the answer")

        script = ctx.project / "models" / "stool" / "stool.sculta"
        source = script.read_bytes()
        edited = source.replace(b"color=(0.72, 0.52, 0.32)", b"color=(0.52, 0.52, 0.72)")
        check(edited != source, "edited the stool's script")
        script.write_bytes(edited)
        before = poll()
        check("PASS stool" in ctx.studio("rebuild stool"), "rebuild passes its checks")
        after = poll()
        check(after["build"] != model["build"] and after["stamp"] != before["stamp"], "open pages are told to reload")
        rebuilt = json.loads(request(port, "GET", "/model.json")[2])
        check(rebuilt["build"] == after["build"] and (rebuilt["previous"] or {}).get("build") == model["build"],
              "the page gets the new build, with the old one for Before")
        check(request(port, "GET", "/previous.glb")[0] == 200, "the old build is served")
        out = ctx.studio("status stool")
        check("open questions: none" in out and "not yet read by wait: 0" in out and "assistant: busy" in out, "status agrees", out)

        waiting = Command(ctx, wait, claude=True)
        listening(waiting)
        api(port, "POST", "/api/end", {"model": "stool"})
        code, out = waiting.finish(30), waiting.output()
        check(code == 0 and "SESSION ENDED" in out, "End session reaches Claude", out)
        code = serve.finish(30)
        check(code == 0 and "closed" in serve.output(), "the server stops by itself", serve.output())
        until(lambda: not alive(pid), 10, f"the server's process ({pid}) to be gone")
        check(not answers(port), "nothing answers at its address")
        check("not running (the person ended the session)" in ctx.studio("status stool"), "status says it ended")
    finally:
        serve.stop()
        if WINDOWS and pid and alive(pid):          # Git Bash can leave the program behind its own process
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        print("  --- the server's output\n" + serve.output(), flush=True)


def glb_names(data):
    """The names of a GLB's parts (the nodes that have a mesh)."""
    if data[:4] != b"glTF" or struct.unpack("<I", data[8:12])[0] != len(data):
        return None
    gltf = json.loads(data[20:20 + struct.unpack("<I", data[12:16])[0]])
    return sorted(n.get("name") for n in gltf["nodes"] if "mesh" in n)


def exports(ctx):
    sculta = re.search(r"sculta-3d@[\d.]+", (ctx.project / "skill" / "SKILL.md").read_text(encoding="utf-8")).group(0)
    outs = [ctx.project / "exports" / "stool" / f"stool.{ext}" for ext in ("glb", "step", "3mf", "obj")]
    for f in outs:
        if f.exists():
            f.unlink()
    ctx.run("mkdir -p exports/stool && \\\n"
            f"npx -y -p {sculta} sculta eval --strict --critique --scene \\\n"
            "  --out exports/stool/stool.glb,exports/stool/stool.step,exports/stool/stool.3mf,exports/stool/stool.obj \\\n"
            "  models/stool/stool.sculta", claude=True)
    glb, step, tmf, obj = outs
    for f in outs:
        check(f.is_file() and f.stat().st_size > 1000, f"wrote {f.name}")
    check(glb_names(glb.read_bytes()) == STOOL_PARTS, "the GLB has the four named parts")
    text = step.read_text(encoding="utf-8")
    check(text.startswith("ISO-10303-21") and sorted(re.findall(r"MANIFOLD_SOLID_BREP\('([^']*)'", text)) == STOOL_PARTS,
          "the STEP file has a solid for each part")
    with zipfile.ZipFile(tmf) as z:
        text = z.read("3D/3dmodel.model").decode("utf-8")
    check('unit="millimeter"' in text and sorted(re.findall(r'<object [^>]*name="([^"]*)"', text)) == STOOL_PARTS,
          "the 3MF file has the four named parts, in mm")
    check(sorted(re.findall(r"^o (.+?)\s*$", obj.read_text(encoding="utf-8"), re.M)) == STOOL_PARTS,
          "the OBJ has the four named parts")


# ---------- Blender ----------
def blender_program():
    path = os.environ.get("BLENDER")
    if not path or not Path(path).is_file():
        raise AssertionError(f"set BLENDER to the path of the Blender program (it is {path!r})")
    return path


def skill_blend_block(ctx):
    """SKILL.md's own "For Blender" block, filled in for the stool."""
    blender = blender_program()
    text = (ctx.project / "skill" / "SKILL.md").read_text(encoding="utf-8")
    block = re.search(r"\*\*For Blender\*\*.*?```bash\n(.*?)```", text, re.S)
    check(block and "make_blend.py" in block.group(1), "found the block in SKILL.md")
    command = (block.group(1).strip().replace("<name>", "stool").replace("<skill dir>", "skill")
               .replace("<blender>", shlex.quote(Path(blender).as_posix())))
    check("<" not in command, "every blank in it is filled in", command)
    out = ctx.run(command, 600, claude=True)
    check(out.count("origin=GLB") == 4 and "WARNING" not in out, "four parts, each with its own origin, and no warnings", out)
    blend = ctx.project / "exports" / "stool" / "stool.blend"
    check(blend.is_file(), f"wrote {blend.name}")
    look = ctx.work / "look.py"
    look.write_text("import bpy, json\nprint('LOOK ' + json.dumps([sorted(o.name for o in bpy.data.objects if o.type == 'MESH'),"
                    " bpy.context.scene.unit_settings.length_unit, max(o.dimensions.x for o in bpy.data.objects)]))\n", encoding="utf-8")
    out = ctx.run(" ".join(shlex.quote(p) for p in (Path(blender).as_posix(), "-b", blend.as_posix(), "--factory-startup",
                                                    "--python-exit-code", "1", "--python", look.as_posix())), claude=True)
    line = next((x for x in out.splitlines() if x.startswith("LOOK ")), None)
    check(line, "Blender opens the file again", out)
    names, unit, width = json.loads(line[5:])
    check(names == STOOL_PARTS and unit == "MILLIMETERS" and abs(width - 0.3) < 1e-4,
          "it holds the four named parts, in mm, 300 mm across", line)


def blend_tests(ctx):
    blender_program()
    out = ctx.run(f"{PYTHON} -m unittest discover -v -s tests -p test_make_blend.py", 1500, claude=True)
    ran = re.search(r"^Ran (\d+) tests?", out, re.M)
    check(ran and int(ran.group(1)) > 0 and "skipped" not in out, "test_make_blend.py ran, with nothing skipped", out)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            h.update(piece)
    return h.hexdigest()


def get_blender(to):
    if sys.platform not in BLENDER_FILES:
        raise AssertionError("get-blender is for Windows and Linux: install Blender and set BLENDER to its path")
    name, want = BLENDER_FILES[sys.platform]
    to.mkdir(parents=True, exist_ok=True)
    archive = to / name
    url = f"https://download.blender.org/release/Blender{BLENDER_VERSION.rsplit('.', 1)[0]}/{name}"
    for attempt in range(1, 5):
        if archive.is_file():
            got = sha256(archive)
            if got == want:
                break
            print(f"{archive} has SHA-256 {got}, not {want}: downloading it again", flush=True)
            archive.unlink()
        print(f"Downloading {url} (try {attempt})", flush=True)
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(archive, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
        except OSError as e:
            print(f"  {e!r}", flush=True)
            if archive.exists():
                archive.unlink()
            time.sleep(5 * attempt)
    check(archive.is_file() and sha256(archive) == want, f"{name} matches its published SHA-256 ({want})")
    unpacked = to.parent / f"blender-{BLENDER_VERSION}-unpacked"
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(unpacked)
    else:
        with tarfile.open(archive) as t:
            t.extractall(unpacked, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    program = unpacked / re.sub(r"\.(zip|tar\.xz)$", "", name) / ("blender.exe" if WINDOWS else "blender")
    check(program.is_file(), f"unpacked {program}")
    out = subprocess.run([str(program), "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    check(out.returncode == 0 and f"Blender {BLENDER_VERSION}" in out.stdout, "it runs", out.stdout + out.stderr)
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as f:
            f.write(f"BLENDER={program}\n")


# ---------- running the steps ----------
JOURNEY = [("Get Atelier", get_atelier), ("The skill's first-time setup", first_time),
           ("A skill linked the older way still works", link_skill),
           ("Check the five sample models", check_models), ("Preview the stool without Claude", preview),
           ("A feedback round with the live server", live_round), ("Export GLB, STEP, 3MF and OBJ", exports)]
BLENDER = [("Make a .blend as SKILL.md says", skill_blend_block), ("test_make_blend.py", blend_tests)]


def run_steps(ctx, steps):
    """Run every step, even after one fails, so one run shows everything that's wrong."""
    ci = bool(os.environ.get("GITHUB_ACTIONS"))
    results = []
    copy_project(ctx)
    for title, step in steps:
        print(f"::group::{title}" if ci else f"\n===== {title} =====", flush=True)
        start, error = time.monotonic(), None
        try:
            step(ctx)
        except Exception as e:  # noqa: BLE001 - reported below, then the next step runs
            error = e
            if not isinstance(e, AssertionError):
                traceback.print_exc(file=sys.stdout)
        finally:
            for cmd in ctx.running:
                cmd.stop()
        if ci:
            print("::endgroup::", flush=True)
        if error:                                   # outside the group: a failure is never folded away
            print(f"FAILED {title}\n{error}", flush=True)
            if ci:
                print(f"::error title={title}::{(str(error).strip().splitlines() or [repr(error)])[0]}", flush=True)
        results.append((title, not error, time.monotonic() - start))
    print("\n" + "\n".join(f"{'PASS' if ok else 'FAIL'}  {title} ({secs:.0f} s)" for title, ok, secs in results), flush=True)
    return 0 if all(ok for _, ok, _ in results) else 1


def main():
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("what", choices=["journey", "blender", "get-blender"])
    ap.add_argument("--work", type=Path, help="folder to work in (default: a new temporary one)")
    ap.add_argument("--port", type=int, default=PREVIEW_PORT, help="for the preview, if 8765 is in use here")
    ap.add_argument("--keep", action="store_true", help="leave the copy of the project behind")
    ap.add_argument("--to", type=Path, help="get-blender: where the download is kept")
    args = ap.parse_args()
    if args.what == "get-blender":
        if not args.to:
            ap.error("get-blender needs --to")
        get_blender(args.to.resolve())
        return 0
    if args.work:
        args.work.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="new-user-", dir=args.work)).resolve()
    ctx = Context(work, args.port)
    models = ["git", "-C", str(REPO), "status", "--porcelain", "models"]
    before = subprocess.run(models, check=True, capture_output=True).stdout
    try:
        code = run_steps(ctx, JOURNEY if args.what == "journey" else BLENDER)
    finally:
        if args.keep:
            print(f"Kept {work}")
        else:
            if os.path.lexists(ctx.link):           # the link itself, never what it points at
                os.rmdir(ctx.link) if WINDOWS else os.unlink(ctx.link)
            shutil.rmtree(work, ignore_errors=True)
    if subprocess.run(models, check=True, capture_output=True).stdout != before:
        print("FAILED this run changed models/ in the project itself")
        return 1
    return code


if __name__ == "__main__":
    sys.exit(main())
