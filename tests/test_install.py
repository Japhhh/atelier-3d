"""Opening Claude Code in this folder is the whole install: .claude/skills/atelier/SKILL.md is found by
itself and sends Claude to skill/SKILL.md. These tests keep the two from drifting apart. The commands are
run for real by tests/new_user.py."""
import json
import re
import subprocess
import unittest

from support import ROOT, STUDIO

POINTER = ROOT / ".claude" / "skills" / "atelier" / "SKILL.md"
SKILL = ROOT / "skill" / "SKILL.md"


def split(path):
    """(the settings at the top, the text below them)"""
    _, top, body = path.read_text(encoding="utf-8").split("---\n", 2)
    return top, body


class ProjectSkill(unittest.TestCase):
    def test_same_name_and_description_as_the_skill(self):
        self.assertEqual(split(POINTER)[0], split(SKILL)[0], "copy the top of skill/SKILL.md into " + str(POINTER))

    def test_it_leads_to_the_skill(self):
        body = split(POINTER)[1]
        paths = re.findall(r"\$\{CLAUDE_SKILL_DIR\}(/[^`\s]+)", body)
        self.assertEqual(len(paths), 1)
        self.assertTrue((POINTER.parent / paths[0].lstrip("/")).samefile(SKILL))

    def test_skill_dir_is_right_from_the_top_folder(self):
        self.assertIn("`<skill dir>`, they mean `skill`", split(POINTER)[1])
        used = set(re.findall(r"<skill dir>/([\w/.]+)", SKILL.read_text(encoding="utf-8")))
        self.assertIn("scripts/check_spec.py", used)
        for name in used:
            self.assertTrue((ROOT / "skill" / name).is_file(), name)

    def test_it_holds_no_second_copy_of_the_instructions(self):
        def lines(path):
            return {x.strip() for x in split(path)[1].splitlines() if len(x.strip()) > 40}
        self.assertEqual(lines(POINTER) & lines(SKILL), set())

    def test_git_carries_it_as_a_plain_file(self):
        """Not a symlink (Windows checks those out as a text file holding a path), and not ignored."""
        self.assertFalse(any(p.is_symlink() for p in (POINTER, POINTER.parent, POINTER.parent.parent)))
        try:
            listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard",
                                     ".claude/skills"], capture_output=True, text=True, encoding="utf-8")
        except FileNotFoundError:
            self.skipTest("git isn't installed")
        if listed.returncode:
            self.skipTest("not a git checkout")
        self.assertEqual(listed.stdout.split(), [".claude/skills/atelier/SKILL.md"])

    def test_first_time_command_gets_what_studio_runs_on(self):
        """--omit=dev leaves out what only the tests use, so the engine mustn't move there."""
        self.assertIn("npm ci --omit=dev --prefix studio", split(POINTER)[1])
        package = json.loads((STUDIO / "package.json").read_text(encoding="utf-8"))
        self.assertIn("sculta-3d", package["dependencies"])


if __name__ == "__main__":
    unittest.main()
