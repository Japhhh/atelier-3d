---
name: atelier
description: Build and revise 3D models as named, measured, checked parts using a parametric Sculta script. Use whenever the user asks to make, change or export a 3D model, part, object, enclosure or printable (STL/GLB/STEP/3MF/OBJ/Blender/CAD), or gives feedback on one.
argument-hint: <object to model, or feedback on the current model>
---

# Atelier, opened in its own folder

Claude Code finds this file by itself when it's started in the Atelier project, so nobody has to
install the skill. The instructions are kept in one place only: `skill/SKILL.md`, in the top folder
of this project.

1. Do **First time on this computer** below, if it's needed.
2. Read all of `skill/SKILL.md` (full path: `${CLAUDE_SKILL_DIR}/../../../skill/SKILL.md`) and follow
   it for this request. Don't start on a model from this page alone.

Run every command from the top folder of the project, the one that holds `skill/` and `studio/`.
Where the instructions say `<skill dir>`, they mean `skill`: `skill/scripts/check_spec.py`.

## First time on this computer

Skip this if both `studio/node_modules/sculta-3d` and `studio/node_modules/three` exist. The person may never have used a terminal: do
this for them, and tell them what's happening in plain words ("I'm getting Atelier ready. This
happens once and takes about a minute.").

**Check what's needed.** Look at `node --version` (18 or newer) and `python3 --version` (on Windows
`python --version`, or `py --version`; 3.9 or newer). If one is missing or too old, stop and say
which one, where to get it (<https://nodejs.org>, <https://www.python.org/downloads/>), and to
close Claude Code and open it again afterwards. On Windows, Git from <https://git-scm.com> is needed
too: its Git Bash runs the commands in `skill/SKILL.md`.

**Get Studio's parts:**

```bash
npm ci --omit=dev --prefix studio
```

(In PowerShell type `npm.cmd`, since plain `npm` can be refused there.) If this fails, say so in one
line and carry on: models can still be built and shown, but Try sizes and some downloads in Studio
won't work until it succeeds.
