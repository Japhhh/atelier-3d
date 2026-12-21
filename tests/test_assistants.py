"""Atelier with an assistant other than Claude Code: AGENTS.md leads to the same skill, Studio uses the
assistant's own name, and `wait` works for one that isn't woken when a background command ends."""
import contextlib
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, STUDIO, remove_tree

import sys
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

    def test_nothing_that_could_change_the_page_is_a_name(self):
        for bad in ("<b>x</b>", 'a" onclick="x', "a\nb", "x" * 31, "{ai}"):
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
            text = text.replace('e.who === "claude" ? "Claude" : null', "")
            self.assertNotRegex(text, r"(?i)claude", name)


if __name__ == "__main__":
    unittest.main()
