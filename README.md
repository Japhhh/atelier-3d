<h1 align="center">Atelier</h1>

<p align="center">
  <strong>Ask an AI for a 3D model. Get one with real sizes and named parts, checked before you see it.</strong><br>
  Then change it by pointing at a part and saying what's wrong.
</p>

<p align="center">
  <a href="#try-it">Try it</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#a-tour-of-studio">Tour</a> ·
  <a href="#made-with-atelier">Models</a> ·
  <a href="#where-it-stands">Limits</a>
</p>

<p align="center">
  <img src="docs/images/studio-feedback.jpg" width="100%" alt="Atelier Studio showing a wooden stool with its legs selected. The person wrote 'The legs look a bit thin' and Claude answers 'The legs are 28 mm, a size you agreed. I'd make all three 32 mm. Go ahead?' with Yes and Not now buttons.">
</p>

Atelier is a skill for AI assistants, plus **Atelier Studio**, a 3D viewer that runs in your browser.
It's made with [Claude Code](https://claude.com/claude-code) and is
[open to others](#with-another-ai-assistant), such as Codex, Gemini CLI and Cursor. You describe an
object. The assistant builds it, checks the measurements, and opens it in Studio so you can turn it around and ask for changes.

## Why it's different

Ask an AI for a 3D file and it will often write thousands of raw coordinates without ever seeing
the result. You find the floating leg. You send a screenshot. The fix breaks something else.

| Writing the file blind | With Atelier |
|---|---|
| Sizes are guessed | Sizes are agreed first, in millimetres |
| Parts float or run into each other | Each part is placed by what it touches, and the contacts are checked |
| One solid lump | Named parts: `seat`, `leg_1`, `lid` |
| "No, the *other* edge" | You click the part you mean |
| A fix undoes something you liked | Sizes you've agreed are locked. The assistant has to ask before changing one |

## How it works

1. **Ask.** "A low stool, 300 mm high." You can also start from a photo, a sketch or a drawing.
2. **Agree the sizes.** The assistant lists the parts and their sizes, and says which ones are guesses.
3. **It builds and checks.** Every part is measured against the list. A gap, a clash or a wrong
   size fails the check, and gets fixed before showing you.
4. **Point and say.** Click a part in Studio and write what you'd like, in your own words.
   Hold Shift to pick several parts for one comment. Comments wait in a queue, where you can edit or
   remove them, until you press **Send**. Then they all go together.
5. **Take the file.** Download it for a 3D printer, CAD or Blender.

Step 4 is the one you'll use most. The picture above shows an example conversation, scripted for this page
and run through the real Studio, here with Claude:

> **You**, with the legs selected: The legs look a bit thin
>
> **Claude:** The legs are 28 mm, a size you agreed. I'd make all three 32 mm. Go ahead?
>
> **You:** Yes

Claude changes that one size, rebuilds and checks again. The new stool appears in the same window,
with the old one in blue so you can see what moved:

<p align="center">
  <img src="docs/images/studio-before.jpg" width="85%" alt="The same stool after the change. The previous, thinner legs are drawn in blue over the new ones, and Claude has replied that the legs are now 32 mm and the build passed its checks.">
</p>

## A tour of Studio

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/studio-try-sizes.jpg" alt="An electronics box in Studio with the Try sizes panel open, listing width, depth, height and wall thickness with plus and minus buttons.">
      <br><strong>Try sizes.</strong> Change a number, or drag a handle on the part, and the model follows. Nothing is saved until you ask for it.
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/studio-cut.jpg" alt="The electronics box cut open from side to side, showing an orange screw post and the cable opening inside.">
      <br><strong>Cut.</strong> Slice the model open to see inside: wall thickness, screw posts, the opening for a cable.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/images/studio-size.jpg" alt="The stool in Studio with a grey hand, labelled 19 cm, beside it for scale.">
      <br><strong>Size.</strong> Put a coin, phone, hand, sheet of A4 or person beside the model to see how big it really is.
    </td>
    <td width="50%" valign="top">
      <img src="docs/images/studio-measure.jpg" alt="The stool in Studio with a line across its seat labelled 296 mm.">
      <br><strong>Measure.</strong> Click two points to see how far apart they are, in millimetres.
    </td>
  </tr>
</table>

Each time the model changes and passes its checks, you get a new version. Earlier ones stay in the
**Versions** tab, so you can look back at them. You can also compare a model with the photo it was made
from, and switch between light and dark.

## Made with Atelier

Each of these is in the repo, as a short script plus a list of agreed sizes.

<table>
  <tr>
    <td align="center" width="25%"><a href="models/stool"><img src="docs/images/model-stool.jpg" width="100%" alt="Round wooden stool with three dark legs"></a><br><strong>Low stool</strong><br>300 mm high, 4 parts</td>
    <td align="center" width="25%"><a href="models/enclosure"><img src="docs/images/model-enclosure.jpg" width="100%" alt="Dark box with a light grey lid, four screw holes and a cable opening"></a><br><strong>Electronics box</strong><br>100 × 60 × 35 mm, 6 parts</td>
    <td align="center" width="25%"><a href="models/bracket"><img src="docs/images/model-bracket.jpg" width="100%" alt="L-shaped shelf bracket with an orange triangular brace and two screw holes"></a><br><strong>Shelf bracket</strong><br>150 mm high, 3 parts</td>
    <td align="center" width="25%"><a href="models/plant_pot"><img src="docs/images/model-plant_pot.jpg" width="100%" alt="Tapered terracotta-coloured plant pot"></a><br><strong>Plant pot</strong><br>120 mm across, 1 part</td>
  </tr>
</table>

## Try it

You need:

- a Windows, Mac or Linux computer
- [Claude Code](https://claude.com/claude-code), or [another AI assistant](#with-another-ai-assistant)
- [Node.js](https://nodejs.org) 18 or newer, and [Python](https://www.python.org/downloads/) 3.9 or newer
- [Git](https://git-scm.com)
- an internet connection to set it up and to talk to your assistant (Studio itself opens without one)
- [Blender](https://www.blender.org), only if you want `.blend` files

**1. Get Atelier and open it.** The same on Windows, Mac and Linux:

```
git clone https://github.com/Japhhh/atelier-3d.git
cd atelier-3d
claude
```

If Claude Code asks whether you trust this folder, say yes. In the Claude desktop app, choose the
`atelier-3d` folder instead of typing `claude`.

**2. Ask for something:**

```
/atelier a desk tidy for pens, 100 mm tall
```

There's nothing to install. The first time, Claude gets Studio ready for you, which takes about a
minute. After that it agrees the sizes with you, builds the model, and opens it in Studio. Press
**End session** in Studio when you're finished.

The first time Studio opens, a short guide shows you around. The **?** button brings it back.

**Just want to look around?** Open one of the sample models without an assistant:

```bash
python3 studio/bundle.py models/stool/spec.yaml --serve
```

Then open the address it prints, usually <http://127.0.0.1:8765/>. Comments won't reach anyone in
this preview, and Try sizes appears once your assistant has done the first-time setup.

Always start your assistant in the `atelier-3d` folder: that's where the skill, Studio and your models are.

### With another AI assistant

Atelier isn't tied to Claude. The instructions are a text file, and the rest are ordinary commands, so
an assistant that can **run commands and edit files on your computer** can use it: Codex, Gemini CLI,
Cursor and others, with whichever model you choose there. Chat websites can't.

**So far, only Claude Code has been used from start to finish.** The others should work but haven't
been tried yet. If you try one, please [say how it went](https://github.com/Japhhh/atelier-3d/issues).

1. Get Atelier as above, and start your assistant in the `atelier-3d` folder instead of `claude`.
2. Ask in plain words, since `/atelier` is for Claude Code:

   ```
   Read AGENTS.md, then make me a desk tidy for pens, 100 mm tall
   ```

Many assistants read `AGENTS.md` by themselves, but saying it does no harm. Studio then uses your
assistant's name in place of Claude's.

- Your assistant may ask before running commands or opening Studio, which runs on your own computer.
- Some assistants can't listen to Studio for long. If yours stops answering there, tell it in the chat
  to look at Studio. What you sent is kept.
- To start from a photo, choose a model that can see images.
- Sizes and contacts are checked the same way whichever model you use, but a smaller model may need
  more tries to get there.

### On Windows

The steps above work in PowerShell. For the other commands on this page, type `python` instead of
`python3` (or `py`, if `python` isn't found or opens the Microsoft Store):

```powershell
python skill/scripts/check_spec.py models/stool/spec.yaml
python studio/bundle.py models/stool/spec.yaml --serve
```

## Files you can take away

| For | Format | What you get |
|---|---|---|
| 3D printing | 3MF | Parts kept separate, real units |
| CAD (Fusion, FreeCAD, AutoCAD, SolidWorks) | STEP | A solid for each part |
| Blender | `.blend`, made by your assistant if Blender is installed | Named objects, materials, sizes in mm |
| Other 3D apps | GLB | Named parts and colours |
| Older printing tools | STL | Everything merged into one piece |

Studio's download button makes 3MF, STEP, GLB and STL. The model's script stays the master
copy, so ask for changes and download again, rather than editing the file.

## Where it stands

Atelier is an early personal project. It works, but expect rough edges.

- **Windows and Linux are tested automatically,** on GitHub's computers: installing, building the
  sample models, Studio and Blender files. Day-to-day use has been on a Mac.
- **Only Claude Code has been used from start to finish.** Other assistants should work, but haven't been
  tried yet.
- **Studio is for laptops and desktops,** not phones.
- **Photos taken at an angle are the weakest starting point.** In a blind re-test on 11 images of
  all kinds, sizes read off the picture were typically 1.5% out, but 4 of 25 were more than 10% out
  and the worst was 27%. Give one real measurement, or a photo taken straight on.
- **Very detailed models have no drag handles** when working them out would hold up the page. You can
  still change their sizes in Try sizes.
- **The checks cover sizes, contacts, overlaps, walls and holes.** They don't cover everything:
  rounded edges and the width of screw holes that go right through aren't measured, and unusual
  shapes are checked by their outer size only.
- **Nothing here tests strength.** Use your own judgement before a part holds weight.

## Under the hood

Geometry is built by [Sculta](https://github.com/wrong-nebula/sculta), an open-source 3D engine for
AI agents, pinned to version 0.4.7. The assistant writes a short script with named settings, and Sculta
turns it into solid parts. The same engine runs inside Studio, which is how Try sizes updates
without going back to the assistant.

Each model is a folder in [`models/`](models):

| File | What it holds |
|---|---|
| `spec.yaml` | The agreed sizes, what touches what, and where each number came from |
| `<name>.sculta` | The model itself, as a script |
| `decisions.json` | Locked sizes and the history of accepted rounds |
| `feedback/` | Your comments from Studio |

Check a model yourself:

```bash
python3 skill/scripts/check_spec.py models/stool/spec.yaml
```

| Where | What's in it |
|---|---|
| [`skill/`](skill) | The skill: [the workflow the assistant follows](skill/SKILL.md), a Sculta guide, and the checking scripts |
| [`AGENTS.md`](AGENTS.md) | Where assistants other than Claude Code start |
| [`studio/`](studio) | Atelier Studio: the viewer, its local server and browser tests |
| [`tests/`](tests) | Tests, including the [photo accuracy results](tests/image_cases/RERUN.md) |

Studio's server listens only on your own computer. Your comments go to the Claude Code session, or
other assistant, you're running.

## Licence

Atelier's own code is under the [MIT License](LICENSE).

Atelier builds its models with [Sculta](https://github.com/wrong-nebula/sculta), a separate project
under the GNU General Public License v3.0 or later (GPL-3.0-or-later). Sculta's code is not in this
repository: npm downloads it. Studio draws with [three.js](https://threejs.org) (MIT), which npm
downloads too.

A built Studio folder (`exports/<model>/studio/`) does contain a copy of Sculta's engine, in
`vendor/sculta/`, with its licence and a link to its source. If you give that folder to someone or
host it on a website, follow the GPL for the package as a whole: keep those files in it, and make
the matching source code available. `vendor/three/` holds the parts of three.js Studio uses, with their
licence.
