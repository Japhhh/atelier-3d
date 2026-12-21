"""What differs between Mac, Linux and Windows, in one place (used by the skill's scripts and Studio).

Text files are always read and written as UTF-8 with an explicit encoding: Windows' default is
an older code page that can't hold "→" or "×".
"""
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

WINDOWS = os.name == "nt"
SCULTA_VERSION = "0.4.7"
STUDIO = Path(__file__).resolve().parents[2] / "studio"      # not there when the skill is installed alone
LOCK_AT = 1 << 30           # Windows locks bytes, and locked bytes can't be read: lock one far past the text

if WINDOWS:
    import ctypes
    import msvcrt
    from ctypes import wintypes
else:
    import fcntl


def npx():
    """The start of an npx command. On Windows npx is a .cmd file, which Python can't start by its
    bare name and whose arguments cmd.exe would reinterpret (& and % in a path), so run npx's own
    script with node instead."""
    if not WINDOWS:
        return ["npx"]
    node, cmd = shutil.which("node"), shutil.which("npx.cmd") or shutil.which("npx")
    for folder in [Path(p).parent for p in (cmd, node) if p]:
        cli = folder / "node_modules" / "npm" / "bin" / "npx-cli.js"
        if node and cli.is_file():
            return [node, str(cli)]
    return [shutil.which("npx.exe") or cmd or "npx.cmd"]       # Volta ships an npx.exe


def sculta(studio=STUDIO):
    """The start of a Sculta command: the copy npm installed for Studio when it is complete and exactly
    the pinned version (quicker, and needs no internet), otherwise npx, which downloads it once."""
    package = Path(studio) / "node_modules" / "sculta-3d"
    script = package / "bin" / "sculta.mjs"
    node = shutil.which("node.exe" if WINDOWS else "node")      # not a node.cmd: see npx()
    try:
        version = json.loads((package / "package.json").read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError, AttributeError):
        version = None
    if node and version == SCULTA_VERSION and script.is_file() and (package / "wasm" / "sculta.wasm").is_file():
        return [node, str(script)]
    return [*npx(), "-y", "-p", f"sculta-3d@{SCULTA_VERSION}", "sculta"]


def script_bytes(path):
    """A script's bytes for its build id, the same whichever line endings an editor saved."""
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


def utf8_output():
    """Print UTF-8 whatever the console's code page is. Call first in every main()."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors=stream.errors)


def lock(f, block=True):
    """Lock an open file against other processes. Without block, raises BlockingIOError if it's taken."""
    if not WINDOWS:
        fcntl.flock(f, fcntl.LOCK_EX | (0 if block else fcntl.LOCK_NB))
        return
    while True:
        try:
            _lock_byte(f, msvcrt.LK_NBLCK)
            return
        except PermissionError:          # taken; any other error is a drive that can't lock
            if not block:
                raise BlockingIOError("locked by another process") from None
        time.sleep(0.02)


def unlock(f):
    if WINDOWS:
        _lock_byte(f, msvcrt.LK_UNLCK)
    else:
        fcntl.flock(f, fcntl.LOCK_UN)


def _lock_byte(f, mode):
    fd = f.fileno()
    here = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, LOCK_AT, os.SEEK_SET)
    try:
        msvcrt.locking(fd, mode, 1)
    finally:
        os.lseek(fd, here, os.SEEK_SET)


def alive(pid):
    """Is this process running? (On Windows os.kill(pid, 0) would send it Ctrl+C.)"""
    if pid <= 0:
        return False
    if WINDOWS:
        return _alive_windows(pid)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _alive_windows(pid):
    synchronize, access_denied, wait_timeout = 0x00100000, 5, 0x102
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes, k.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k.OpenProcess(synchronize, False, pid)
    if not handle:
        return ctypes.get_last_error() == access_denied
    try:
        return k.WaitForSingleObject(handle, 0) == wait_timeout      # not signalled: still running
    finally:
        k.CloseHandle(handle)


@contextlib.contextmanager
def temp_folder():
    """A temporary folder. Unlike TemporaryDirectory, a file an antivirus still holds open on
    Windows is left behind instead of failing the build."""
    folder = tempfile.mkdtemp()
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def read_text(path, tries=50):
    """Read a small file that replace() may be swapping at this moment."""
    for left in range(tries - 1, -1, -1):
        try:
            return Path(path).read_text(encoding="utf-8")
        except PermissionError:
            if not WINDOWS or not left:
                raise
            time.sleep(0.02)


def replace(src, dst, tries=50):
    """Move src over dst. Windows refuses while another program is reading dst (the server sending
    it to a page), so try again for a second."""
    for left in range(tries - 1, -1, -1):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if not WINDOWS or not left:
                raise
            time.sleep(0.02)
