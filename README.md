<h1 align="center">Atelier</h1>

<p align="center">
  <strong>Ask Claude for a 3D model. Get one with real sizes and named parts, checked before you see it.</strong><br>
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

Atelier is a skill for [Claude Code](https://claude.com/claude-code), plus **Atelier Studio**, a 3D
viewer that runs in your browser. You describe an object. Claude builds it, checks the
measurements, and opens it in Studio so you can turn it around and ask for changes.

## Why it's different

Ask an AI for a 3D file and it will often write thousands of raw coordinates without ever seeing
the result. You find the floating leg. You send a screenshot. The fix breaks something else.

| Writing the file blind | With Atelier |
|---|---|
| Sizes are guessed | Sizes are agreed first, in millimetres |
| Parts float or run into each other | Each part is placed by what it touches, and the contacts are checked |
| One solid lump | Named parts: `seat`, `leg_1`, `lid` |
| "No, the *other* edge" | You click the part you mean |
| A fix undoes something you liked | Sizes you've agreed are locked. Claude has to ask before changing one |

## How it works

1. **Ask.** "A low stool, 300 mm high." You can also start from a photo, a sketch or a drawing.
2. **Agree the sizes.** Claude lists the parts and their sizes, and says which ones are guesses.
3. **Claude builds and checks.** Every part is measured against the list. A gap, a clash or a wrong
   size fails the check, and Claude fixes it before showing you.
4. **Point and say.** Click a part in Studio and write what you'd like, in your own words.
5. **Take the file.** Download it for a 3D printer, CAD or Blender.

Step 4 is the one you'll use most. The picture above shows an example conversation, scripted for this page
and run through the real Studio:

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
      <br><strong>Try sizes.</strong> Change a number, or drag a handle on the part, and the model follows. Nothing is saved until you ask Claude for it.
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
      <img src="docs/images/studio-photo.jpg" alt="A photo of a white mug beside its 3D model, which has a blue twisted handle in place of the original.">
      <br><strong>Photo.</strong> Compare the model with the picture it came from. This mug's twisted handle was a change asked for in Studio.
    </td>
  </tr>
</table>

You can also measure between two points, look back at earlier rounds, and switch to dark mode.

## Made with Atelier

These five models are in the repo. Each one is a short script plus a list of agreed sizes.

<table>
  <tr>
    <td align="center" width="33%"><a href="models/stool"><img src="docs/images/model-stool.jpg" alt="Round wooden stool with three dark legs"></a><br><strong>Low stool</strong><br>300 mm high, 4 parts</td>
    <td align="center" width="33%"><a href="models/mug"><img src="docs/images/model-mug.jpg" alt="Pale mug with a handle of two twisted blue strands"></a><br><strong>Coffee mug</strong><br>holds about 350 ml, 3 parts</td>
    <td align="center" width="33%"><a href="models/enclosure"><img src="docs/images/model-enclosure.jpg" alt="Dark box with a light grey lid, four screw holes and a cable opening"></a><br><strong>Electronics box</strong><br>100 × 60 × 35 mm, 6 parts</td>
  </tr>
  <tr>
    <td align="center" width="33%"><a href="models/bracket"><img src="docs/images/model-bracket.jpg" alt="L-shaped shelf bracket with an orange triangular brace and two screw holes"></a><br><strong>Shelf bracket</strong><br>150 mm high, 3 parts</td>
    <td align="center" width="33%"><a href="models/plant_pot"><img src="docs/images/model-plant_pot.jpg" alt="Tapered terracotta-coloured plant pot"></a><br><strong>Plant pot</strong><br>120 mm across, 1 part</td>
    <td align="center" width="33%"><strong>Yours next?</strong><br><a href="#try-it">Try it</a></td>
  </tr>
</table>

## Try it

You need:

- a Windows, Mac or Linux computer
- [Claude Code](https://claude.com/claude-code)
- [Node.js](https://nodejs.org) 18 or newer, and Python 3
- [Git](https://git-scm.com)
- an internet connection
- [Blender](https://www.blender.org), only if you want `.blend` files

On Windows, follow [the Windows steps](#on-windows) instead of steps 1 and 2.

**1. Get Atelier**

```bash
git clone https://github.com/Japhhh/atelier-3d.git
cd atelier-3d
(cd studio && npm install)    # needed for Try sizes and for downloads in Studio
```

**2. Add the skill to Claude Code**

```bash
mkdir -p ~/.claude/skills
ln -s "$PWD/skill" ~/.claude/skills/atelier
```

**3. Ask for something**

Start Claude Code in the `atelier-3d` folder with `claude`, then type:

```
/atelier a desk tidy for pens, 100 mm tall
```

Claude agrees the sizes with you, builds the model, and offers to open Studio. Press **End session**
in Studio when you're finished.

**Just want to look around?** Open one of the sample models without Claude:

```bash
python3 studio/bundle.py models/stool/spec.yaml --serve
```

Then open the address it prints, usually <http://127.0.0.1:8765/>. Comments won't reach Claude in
this preview.

The skill works in any folder, but Studio only works inside this one for now.

### On Windows

Use PowerShell. Get Atelier:

```powershell
git clone https://github.com/Japhhh/atelier-3d.git
cd atelier-3d
cd studio
npm.cmd install
cd ..
```

Then add the skill to Claude Code. This makes a link, so keep the `atelier-3d` folder where it is:

```powershell
mkdir -Force "$env:USERPROFILE\.claude\skills" | Out-Null
New-Item -ItemType Junction -Path "$env:USERPROFILE\.claude\skills\atelier" -Target "$PWD\skill"
```

Check that it works. This should print `PASS stool: 4 parts`:

```powershell
python skill/scripts/check_spec.py models/stool/spec.yaml
```

If `python` isn't found or opens the Microsoft Store, type `py` instead. To look around without
Claude:

```powershell
python studio/bundle.py models/stool/spec.yaml --serve
```

Now carry on from step 3 above.

### In regular Claude chat

You can also try the skill without Claude Code. This hasn't been tested yet, and Studio won't work
there: you'll get pictures and files, and describe changes in words.

1. Download this project (**Code > Download ZIP** on GitHub) and unzip it.
2. Copy the `skill` folder out, rename the copy to `atelier`, and zip it.
3. In Claude, turn on code execution in **Settings > Capabilities**, then upload the ZIP under
   **Customize > Skills**.

## Files you can take away

| For | Format | What you get |
|---|---|---|
| 3D printing | 3MF | Parts kept separate, real units |
| CAD (Fusion, FreeCAD, AutoCAD, SolidWorks) | STEP | A solid for each part |
| Blender | `.blend`, made by Claude if Blender is installed | Named objects, materials, sizes in mm |
| Other 3D apps | GLB | Named parts and colours |
| Older printing tools | STL | Everything merged into one piece |

Studio's download button makes 3MF, STEP, GLB and STL. The model's script stays the master
copy, so ask Claude for changes and download again, rather than editing the file.

## Where it stands

Atelier is an early personal project. It works, but expect rough edges.

- **Windows and Linux are tested automatically,** on GitHub's computers: installing, building the
  sample models, Studio and Blender files. Day-to-day use has been on a Mac.
- **Studio is for laptops and desktops,** not phones.
- **Photos taken at an angle are the weakest starting point.** In a blind re-test on 11 images of
  all kinds, sizes read off the picture were typically 1.5% out, but 4 of 25 were more than 10% out
  and the worst was 27%. Give Claude one real measurement, or a photo taken straight on.
- **The checks cover sizes, contacts, overlaps, walls and holes.** They don't cover everything:
  rounded edges and the width of screw holes that go right through aren't measured, and unusual
  shapes are checked by their outer size only.
- **Nothing here tests strength.** Use your own judgement before a part holds weight.

## Under the hood

Geometry is built by [Sculta](https://github.com/wrong-nebula/sculta), an open-source 3D engine for
AI agents, pinned to version 0.4.7. Claude writes a short script with named settings, and Sculta
turns it into solid parts. The same engine runs inside Studio, which is how Try sizes updates
without going back to Claude.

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

| Folder | What's in it |
|---|---|
| [`skill/`](skill) | The skill: [the workflow Claude follows](skill/SKILL.md), a Sculta guide, and the checking scripts |
| [`studio/`](studio) | Atelier Studio: the viewer, its local server and browser tests |
| [`tests/`](tests) | Tests, including the [photo accuracy results](tests/image_cases/RERUN.md) |

Studio's server listens only on your own computer. Your comments go to the Claude Code session
you're running.

## Licence

Atelier's own code is under the [MIT License](LICENSE).

Atelier builds its models with [Sculta](https://github.com/wrong-nebula/sculta), a separate project
under the GNU General Public License v3.0 or later (GPL-3.0-or-later). Sculta's code is not in this
repository: npm downloads it.

A built Studio folder (`exports/<model>/studio/`) does contain a copy of Sculta's engine, in
`vendor/sculta/`, with its licence and a link to its source. If you give that folder to someone or
host it on a website, follow the GPL for the package as a whole: keep those files in it, and make
the matching source code available.
