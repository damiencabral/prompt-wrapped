# Claude Wrapped

> Unofficial fan project. Not made by or affiliated with Anthropic or Spotify.

Your year with Claude, as a tap-through story like a music-streaming Wrapped. It covers:
- hours, prompts and your clock
- your top words, swear words included
- your projects as trading cards
- a Claude personality and a twin
- two truths and a lie
- a letter from Claude

It saves the best 10 cards as images (9:16 for Stories, 3:4 for carousel posts), every card on request, and a 26 second reel.

## Private by design

- A local Python script reads your history. It makes no network calls.
- Claude only sees a small summary: counts, top words and a few short quotes. That is a few thousand tokens.
- Git is read from repos on your disk. The GitHub API is never called.
- The finished page blocks every network request (Content-Security-Policy), so it cannot phone home.
- After the build, the summary is deleted. You keep one HTML file, the PNG cards and the reel, all in `~/claude-wrapped`. Delete that folder and nothing is left.

## Install (Claude Code)

```
/plugin marketplace add damiencabral/prompt-wrapped
/plugin install prompt-wrapped@prompt-wrapped
```

Then type `/wrapped` or say "make my Claude Wrapped".

## What it reads

| You use | Where it lives | Included |
|---|---|---|
| Claude Code (terminal, IDE, Desktop Code tab) | `~/.claude/projects` | Automatically |
| Cowork (Claude Desktop) | the Claude app folder | Automatically |
| claude.ai, Desktop chat, mobile | Anthropic's servers | Export it once: Settings → Privacy → Export data. Download the zip from the email. It is found in `~/Downloads` automatically |
| Code | your git repos | If you say yes |

## claude.ai only?

1. Add this skill in claude.ai under Settings → Capabilities → Skills, using the zip of `skills/wrapped`.
2. Upload your export zip.
3. Say "make my Claude Wrapped".

## Share safely

The "Hide names" button, or `--safe`, hides project names, prompt text, file names and chat titles on every card, in the story and in the PNGs. The share sheet also has a "Hide swear words (f***)" switch (`--clean-words`), off by default.

Run `python3 skills/wrapped/scripts/test_normalize.py` to self-check the project-name cleaner.

## The little 3D objects

The cards carry small glossy 3D props drawn live in WebGL with no libraries: a pearl orb with a hand-drawn terracotta spark (our own shape, not Anthropic's logo), a blinking prompt cursor, a coin stack stamped T for tokens, a speech bubble, a chip, an hourglass, a context-window frame, a rubber duck and a small fleet of orbs. Tap one and it squishes. Wrapped is an unofficial fan project, not made by Anthropic, and the intro and summary cards say so.

## Make a reel

Tap **Share this story**, pick your cards, and press **Make video**. The page draws every frame and encodes an MP4 right in the tab, with sound effects. It works in Safari and Chrome, and nothing is uploaded. On a phone, **Share video** opens the share sheet so you can post it to Instagram. You can add your own song, or add one later in Instagram.

## Credits

- MP4 packing: [mp4-muxer](https://github.com/Vanilagy/mp4-muxer) 5.2.2 by Vanilagy, MIT License, embedded in `skills/wrapped/assets/template.html`.
- Fallback font: Poppins by Indian Type Foundry, SIL Open Font License 1.1, embedded in `skills/wrapped/assets/template.html`. If you have GT America Expanded installed, the page uses it instead.
- The spark mark is drawn in code for this project. It is not Anthropic's logo file.

## License

MIT for the code. Fonts keep their own licence.
