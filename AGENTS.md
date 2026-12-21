# Atelier, for any AI assistant

Atelier makes 3D models out of named parts, measured and checked before the person sees them. It
works with any assistant that can run commands and edit files on this computer. Claude Code has its
own way in (`.claude/skills/atelier/SKILL.md`) and doesn't need this page.

**To make, change, export or show a model:** read all of `skill/SKILL.md` and follow it. It is the
only copy of the instructions. `<skill dir>` in it means `skill`, and every command runs from this
folder. What's different for you is below.

**To change Atelier itself** (the scripts, Studio, the skill): read `CLAUDE.md`. Despite its name it
holds the project's rules and layout for everybody.

## The first time on this computer

If `studio/node_modules/sculta-3d` or `studio/node_modules/three` is missing, do "First time on this
computer" in `.claude/skills/atelier/SKILL.md`. Where it says Claude Code, that's you.

## If you can't see images

The skill asks you to look at renders, photos and pictures of the person's view. If you can't open
an image, say so and ask the person to describe it. Never report on a picture you haven't seen.
The build check (`check_spec.py`) needs no pictures, and you still open Studio as the skill says.

## Working in Studio

**Say who you are**, so Studio's buttons and messages use your name ("Send 2 comments to Codex"). Keep it to 20 characters:

```bash
python3 studio/server/studio.py serve <name> --as "Codex"
python3 studio/server/studio.py wait <name> --as "Codex" --timeout 50
```

**`serve` has to keep running** while you do other things. Start it as a background command. If you
can't, or it stops when your command ends, ask the person to run it in a terminal of their own. If
your sandbox refuses it (it opens a port on 127.0.0.1, for this computer only), ask for permission.

**Start the first `wait` straight after `serve`.** Until then Studio says you're away.

**`wait` is how you hear from the person.** The skill runs it in the background, which only works if
you are woken when a background command ends. If you aren't, or you don't know:

1. Run `wait` as an ordinary command, with a `--timeout` in seconds a little under your own limit for
   one command. If your tool cuts it off first, Studio may show you as away;
   nothing is lost, so run it again with a shorter timeout.
   If it says another wait is already running, your last one still is: read its output, or stop it.
2. Exit code 3 and `TIMEOUT` mean nothing has come yet. That isn't an error: run it again.
3. When something arrives it may be several comments sent together: answer them as one set, as the skill
   says, then go back to 1.
4. Stop at `SESSION ENDED`, or after about 10 minutes with nothing new. After those 10 minutes, run
   `python3 studio/server/studio.py away <name>`, so Studio stops saying you're connected, and tell the
   person in the chat: "I've stopped listening to Studio. Send what you like there, then tell me here to look."
   Nothing is lost: the next `wait` picks it all up.

Don't end your turn while the person thinks you're listening, unless you've told them that.
