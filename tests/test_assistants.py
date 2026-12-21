"""Atelier with an assistant other than Claude Code: AGENTS.md leads to the same skill, Studio uses the
assistant's own name, and `wait` works for one that isn't woken when a background command ends."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from support import HAVE_BROWSER, HAVE_ENGINE, ROOT, STUDIO, last_json, remove_tree, run_node
from test_studio import copy_stool

sys.path.insert(0, str(STUDIO / "server"))
import bundle  # noqa: E402
import session  # noqa: E402
import studio  # noqa: E402

AGENTS = ROOT / "AGENTS.md"


class AgentsPage(unittest.TestCase):
    def test_what_it_names_exists(self):
        text = AGENTS.read_text(encoding="utf-8")
        for name in ("skill/SKILL.md", "CLAUDE.md", ".claude/skills/atelier/SKILL.md", "studio/server/studio.py"):
            self.assertIn(name, text)
            self.assertTrue((ROOT / name).is_file(), name)
        self.assertIn("First time on this\ncomputer", text)
        self.assertIn("## First time on this computer", (ROOT / ".claude/skills/atelier/SKILL.md").read_text(encoding="utf-8"))

    def test_its_commands_are_understood(self):
        commands = re.findall(r"^python3 studio/server/studio\.py (.+)$", AGENTS.read_text(encoding="utf-8"), re.M)
        self.assertEqual([c.split()[0] for c in commands], ["serve", "wait"])
        for c in commands:
            args = [a.strip('"') for a in c.replace("<name>", "stool").split()]
            with mock.patch.object(studio, "serve") as serve, mock.patch.object(studio, "wait", return_value=3) as wait:
                studio.main(args)
            called = serve if args[0] == "serve" else wait
            self.assertEqual(called.call_args.kwargs["assistant"], "Codex")


class Names(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.tmp)
        self.model = mock.Mock(root=self.tmp)
        self.model.name = "stool"

    def wait(self, **kw):
        return studio.wait(self.model, timeout=0.1, out=io.StringIO(), **kw)

    def test_claude_code_needs_no_name_and_a_given_name_wins(self):
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            self.assertEqual((studio.own_name(), studio.own_name("Codex")), ("Claude", "Codex"))
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDECODE", None)
            self.assertIsNone(studio.own_name())

    def test_the_name_is_kept_and_goes_on_each_reply(self):
        self.assertIsNone(session.assistant("stool", self.tmp))
        self.assertIsNone(studio.reply(self.model, "Hello")["by"])
        self.assertEqual(self.wait(assistant="Gemini CLI"), 3)
        self.assertEqual(self.wait(), 3)                       # a later wait that doesn't say keeps it
        event = studio.reply(self.model, "Hello again")
        self.assertEqual((event["who"], event["by"]), ("assistant", "Gemini CLI"))
        self.assertIn("busy (Gemini CLI)", studio.status(self.model))

    def test_a_name_that_was_given_beats_the_guess(self):
        session.set_assistant("stool", "Codex", self.tmp)
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1"}), mock.patch.object(studio, "Model", return_value=self.model), \
                mock.patch.object(studio, "wait", return_value=3) as wait:
            studio.main(["wait", "stool"])
            self.assertEqual(wait.call_args.kwargs["assistant"], "Codex")
            studio.main(["wait", "stool", "--as", "Cursor"])
            self.assertEqual(wait.call_args.kwargs["assistant"], "Cursor")

    def test_two_programs_saying_the_name_at_once(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import session\n"
                "for i in range(300): session.set_assistant('stool', sys.argv[3] + str(i % 2), sys.argv[2])")
        running = [subprocess.Popen([sys.executable, "-c", code, str(STUDIO / "server"), str(self.tmp), n],
                                    stderr=subprocess.PIPE, text=True) for n in ("Codex", "Claude")]
        for p in running:
            err = p.communicate(timeout=60)[1]
            self.assertEqual(p.returncode, 0, err)
        self.assertRegex(session.assistant("stool", self.tmp), r"^(Codex|Claude)[01]$")

    def test_nothing_that_could_change_the_page_is_a_name(self):
        for bad in ("<b>x</b>", 'a" onclick="x', "a\nb", "x" * 21, "{ai}"):
            with self.assertRaises(ValueError, msg=bad):
                session.set_assistant("stool", bad, self.tmp)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(studio.main(["wait", "stool", "--as", "<b>"]), 2)
        self.assertIn("ERROR", out.getvalue())

    def test_short_waits_one_after_another_miss_nothing(self):
        """Without being woken: time out, come back, and still get what was sent in between."""
        self.assertEqual(self.wait(), 3)
        self.assertEqual(session.assistant_state("stool", self.tmp), "busy")      # not "away" between two waits
        session.mark_away("stool", self.tmp)
        session.mark_away("stool", self.tmp)                                       # twice does no harm
        self.assertEqual(session.assistant_state("stool", self.tmp), "away")
        session.append("stool", {"who": "person", "type": "end"}, self.tmp)
        out = io.StringIO()
        self.assertEqual(studio.wait(self.model, timeout=0.1, out=out), 0)
        self.assertIn("SESSION ENDED", out.getvalue())


class OnScreen(unittest.TestCase):
    def test_the_viewer_names_no_assistant(self):
        """The name comes from the server. Only comments, and replies kept from old sessions, say Claude."""
        for name in bundle.VIEWER_FILES:
            text = (STUDIO / "viewer" / name).read_text(encoding="utf-8")
            text = re.sub(r"(?m)(^|\s)//.*$|/\*.*?\*/|<!--.*?-->", "", text)
            text = text.replace('e.who === "claude" ? "Claude"', "")
            self.assertNotRegex(text, r"(?i)claude", name)


LONG = "Long Assistant Mk 10"       # 20 characters, the most a name can have


@unittest.skipUnless(HAVE_BROWSER and HAVE_ENGINE, "needs node, studio/node_modules and Chrome")
class InTheBrowser(unittest.TestCase):
    """The name everywhere a person can see it (studio/tests/assistant.e2e.mjs)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(remove_tree, cls.tmp)
        built = studio.Model(copy_stool(cls.tmp / "named" / "models" / "stool"))
        studio.do_bundle(built)
        args = {"python": sys.executable, "studio": str(STUDIO / "server" / "studio.py"), "long": LONG}
        for case in ("named", "unnamed", "changing"):
            if case != "named":
                shutil.copytree(cls.tmp / "named", cls.tmp / case)
            model = studio.Model(cls.tmp / case / "models" / "stool" / "spec.yaml")
            if case == "changing":             # its session began before other assistants were supported
                session.append("stool", {"who": "claude", "type": "reply", "text": "Hello from long ago", "options": []}, model.root)
            args[case] = {"url": cls.serve(model, "Codex" if case == "named" else None), "spec": str(model.spec)}
        cls.proc = run_node("tests/assistant.e2e.mjs", json.dumps(args), timeout=600)
        cls.r = last_json(cls.proc)

    @classmethod
    def serve(cls, model, name):
        ready, box = threading.Event(), []
        with contextlib.redirect_stdout(io.StringIO()):
            threading.Thread(target=studio.serve, args=(model, 0, False, lambda httpd: (box.append(httpd), ready.set()), False, name), daemon=True).start()
            if not ready.wait(10):
                raise RuntimeError("Studio didn't start")
        cls.addClassCleanup(box[0].shutdown)
        return f"http://127.0.0.1:{box[0].server_address[1]}/"

    def setUp(self):
        self.assertEqual(self.r["errors"], [], self.proc.stderr)

    def check_session(self, r, ai):
        """Every place that names the assistant; `ai` as it reads inside a sentence."""
        start = ai[0].upper() + ai[1:]
        self.assertEqual(r["away"], [f"{start} is away", f"Comments are saved. {start} will reply when it's back.",
                                     f"{start} is away. What you send is saved, and answered when it's back."])
        self.assertEqual(r["connected"], [f"Connected to {ai}", f"{start} reads what you send.", f"{start} gets your comments when you press Send."])
        self.assertEqual(r["guide"]["away"][0], f"{start} answers here")
        self.assertTrue(r["guide"]["away"][1].startswith(f"{start} isn't connected right now."), r["guide"])
        self.assertEqual(r["guide"]["connected"][0], f"{start} answers here")
        self.assertTrue(r["guide"]["connected"][1].startswith(f"{start} asks before changing anything."), r["guide"])
        self.assertIn(f"Nothing goes to {ai} until you press Send.", r["guide"]["send"][1])
        self.assertEqual((r["add"], r["ask"]), ("Add to queue", "Add to queue"))
        self.assertEqual((r["nothing"], r["send"]), (f"Send to {ai}", f"Send 1 comment to {ai}"))
        self.assertEqual(r["agreed"], f"You agreed this size earlier. {start} will check with you before changing it.")
        self.assertEqual(r["tried"], f"This changes a size you agreed. {start} will check with you before making it.")
        self.assertEqual(r["hint"], f"You're trying sizes. Nothing is saved until {ai} makes the change.")
        self.assertEqual((r["typing"], r["thread"][-1]), (start, [start, "Shall I make the legs 32 mm?"]))
        self.assertEqual(r["notes"], [f"The sizes you're trying haven't been sent to {ai}, so they won't be kept.",
                                      f"{start}'s last question is still waiting for your answer."])
        self.assertIn(f"Everything you sent is saved, and {ai} knows you've finished.", r["ended"])
        self.assertIn(f"To carry on later, tell {ai}: “open the stool in Studio”.", r["ended"])
        self.assertIn(f"Happy with a size? Click Agree, and {ai} won't change it without asking you.", r["words"])
        for said in r["words"]:                # text, tooltips and labels, in every state the page was in
            self.assertNotRegex(said, r"(?i)claude|\{ai\}|\bnull\b|\bundefined\b")

    def test_named(self):
        self.check_session(self.r["named"], "Codex")
        for said in self.r["named"]["words"]:
            self.assertNotRegex(said, "(?i)your assistant")

    def test_without_a_name(self):
        self.check_session(self.r["unnamed"], "your assistant")
        for said in self.r["unnamed"]["words"]:
            self.assertNotRegex(said, r"(^|[.!?] )your assistant|[^.!?] Your assistant")

    def test_the_name_changes_while_the_page_is_open(self):
        r = self.r["changing"]
        self.assertEqual(r["unnamed"], "Your assistant is away")
        for when, name in (("before", "Codex"), ("after", LONG)):
            self.assertEqual({k: r[when][k] for k in ("connection", "tooltip", "below", "send")},
                             {"connection": f"Connected to {name}", "tooltip": f"{name} reads what you send.",
                              "below": f"{name} gets your comments when you press Send.", "send": f"Send 1 comment to {name}"})
        self.assertTrue(r["samePage"])
        said = [["Claude", "Hello from long ago"], ["Your assistant", "Hello from nobody in particular"],
                ["Codex", "Hello from the first"], [LONG, "Hello from the second"]]
        self.assertEqual(r["thread"], said)
        self.assertEqual([m for m in r["reloaded"] if "nobody" not in m[1]], [m for m in said if "nobody" not in m[1]])

    def test_a_nameless_reply_stays_nameless_after_a_reload(self):
        self.assertIn(["Your assistant", "Hello from nobody in particular"], self.r["changing"]["reloaded"])

    def test_a_reply_from_an_old_session_is_still_claudes(self):
        self.assertEqual(self.r["changing"]["old"], [["Claude", "Hello from long ago"]])

    def test_open_messages_follow_the_name(self):
        for where, said in self.r["changing"]["afterOpen"].items():
            with self.subTest(where):
                self.assertIn("Codex", self.r["changing"]["before"][where])
                self.assertIn(LONG, said)
                self.assertNotIn("Codex", said)

    def test_everything_fits(self):
        for case in ("named", "unnamed", "changing"):
            for window in ("misfits", "misfitsSmall", *(["misfitsQueue"] if case != "changing" else [])):
                with self.subTest(f"{case}, {window}"):
                    self.assertEqual(self.r[case][window], [])


if __name__ == "__main__":
    unittest.main()
