---
name: wrapped
description: Make the user's Claude Wrapped, a year-in-review story of how they used Claude, in the style of a music-streaming Wrapped. It covers hours, prompts, the clock, top words, top projects as trading cards, a Claude personality, a twin, two truths and a lie, the energy and water footprint, and a letter from Claude. Reads Claude Code and Cowork history on this machine, an optional claude.ai export zip and optional git repos. Everything stays local. Use when the user says "wrapped", "claude wrapped", "my year with Claude", "year in review", "how much did I use Claude".
license: MIT
---

# Claude Wrapped

Make a beautiful, funny and true year-in-review of how this person used Claude.

**Privacy rules hold everywhere:**
- Nothing leaves the machine. The scripts make no network calls. The finished page blocks all network requests with a Content-Security-Policy. In zero-step mode the page may talk only to the one 127.0.0.1 address serve.py started, and nothing else.
- Git is read from local repos only (commit counts and README first lines). The GitHub API is never called.
- The raw history is never copied. Only counts, top words and a few short prompt quotes go into `summary.json`, and `--clean` (or the end of serve.py) deletes that after the build.
- Every number comes from the extractor.
- Every joke rests on one of those numbers.

## 1. Default path: run serve.py (zero steps, no export needed)

Ask nothing first. Run this in the background so the browser opens at once:

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/serve.py" --year 2026 --out ~/claude-wrapped
```

- Use the current year unless the user asks for another.
- It starts a server on 127.0.0.1 (random port) and opens the default browser on a loading screen: "Reading your Claude history…" with live counters for files read, prompts found and hours counted.
- It runs `extract.py` itself. It uses `--export auto`, so the newest `data-*.zip` in `~/Downloads` is added if one is there. Pass `--export none` to skip it, or `--export PATH` for a specific zip.
- The loading screen has a small drop zone, "Got a claude.ai export zip?". If the user drops a zip there, the extract runs again with their chats. It is optional and never a required step. If the server prints `summary updated with chats`, read `summary.json` again before you write the copy.
- Add `--git --git-roots ~/code ~/Documents` only if the user says you may scan for git repos (commit counts and README first lines only). Add `--safe` if they mention sharing publicly.
- Add `--no-open` if no browser can open (for example on claude.ai or over SSH). Then give the user the printed `wrapped: http://127.0.0.1:PORT` address.

**What you do while it runs:**
1. Wait for the line `summary ready: PATH` in the server output. Do not read the raw history.
2. Read `summary.json` once and write `copy.json` next to it (section 3 below).
3. The page shows "Claude is reading your year…" until `copy.json` exists, then it moves into the tap-through story on its own.
   If `copy.json` does not come within 3 minutes (`--copy-timeout`), the page shows the story without the copy cards.
4. Then tell the user the short block from the end of section 4 (cards, personality, the Hide names button, where files live) and stop. Do not wait for the server. It stops by itself 10 minutes after the last request, or soon after the page closes.

**Sharing:** the story has a "Share this story" button (bottom centre, and on the final card).
- The sheet offers "Share the best 10" first (a hand-picked set: intro, hours, top words, clock, biggest day, #1 project, tokens, model mix, status, summary) and "All cards" second. Missing cards are filled from the next best, up to 10.
- Branding: the 3D props are themed (a pearl orb with our own terracotta spark, cursor, token coins, speech bubble, chip, hourglass, context window, rubber duck, orb fleet). They are not Anthropic's logo. Keep the line "Unofficial fan project, not made by Anthropic" on the intro and summary cards.
- Shape: "Story (9:16)", 1080x1920, for Stories and Reels. "Carousel (3:4)", 1080x1440, for Instagram carousel posts. The 3:4 cards are laid out again, not cropped.
- Cards follow the shield. If names are visible the sheet says "Names are visible on these cards" with a one-tap "Hide names" that rebuilds safe cards. A switch hides swear words (f***). It is off by default.
- On a phone, or any browser that can share files, it shares the PNGs through the system share sheet. On a desktop it offers "Save this card", "Save all cards" (one zip) and "Save reel" (silent MP4 of the best 10, about 26 s, under 60 s).
- The PNGs are made in the background by `build.py --png --carousel --reel`, then `--only-all --carousel`. The sheet says how many are done.
- When the page is opened as a plain file, the same sheet explains where the PNGs are (`cards/`, `cards-3x4/`, `cards-all/`).
- No social SDK and no outside link is involved. Everything is served from your own computer.

**When serve.py ends** it deletes `summary.json`, `copy.json` and `art/` (they stay while the page is open so "Hide names" can rebuild). It keeps `wrapped.html`, `cards/`, `cards-3x4/`, `cards-all/` and the reel in `~/claude-wrapped` (add `--keep` to keep the JSON files too).

## 1b. Fallback: manual extract and build

Use this when no browser can open, when a server cannot run, or when the user wants to re-edit the copy.

**Sources:**
- **Claude Code and Cowork history** are read automatically when this runs on the user's computer.
- **claude.ai, Desktop and mobile chats** live on Anthropic's servers, and no skill can read them directly. The user exports their data once (claude.ai → Settings → Privacy → Export data). The zip arrives by email. They download it, and `--export auto` picks the newest `data-*.zip` in `~/Downloads`. Tell them this in one line if no zip is there: their chats often change the story more than their code does.
- **Git repos** are optional. They add commits, "Co-Authored-By: Claude" counts and project cards with images. Ask before scanning: "Can I scan your code folders for git repos? I only count commits and read README first lines."

If the user is on claude.ai with only the export, run with `--export` alone. The chat cards carry the story.

Ask about **safe mode** only if they mention sharing publicly. Safe mode hides project names, prompt text, file names and chat titles. The finished page also has a "Hide names" button that toggles it.

## 2. Extract (manual path only; cheap: a plain script, no model tokens)

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/extract.py" --year 2026 --out ~/claude-wrapped \
  [--export auto | --export ~/Downloads/data-XXXX.zip] [--git --git-roots ~/code ~/Documents] [--safe]
```

- Use the current year unless the user asks for another.
- On claude.ai, `CLAUDE_SKILL_DIR` is the skill folder in the sandbox, and the upload path is under `/mnt/user-data/uploads/`.
- It streams gigabytes in under a minute.
- It writes `summary.json` and an `art/` folder. `--progress FILE` makes it write live progress JSON (serve.py uses this).

## 3. Read the summary, then write copy.json (the only part that uses Claude; both paths)

- Read `~/claude-wrapped/summary.json` once. Do not open the raw history files: that is slow and costs tokens.
- Write `~/claude-wrapped/copy.json` in exactly the schema in `references/summary-schema.md` (section "copy.json").

**How to write it:**
- **Warm, specific, surprising.** Every line uses one real number and lands a small twist. Examples: "You said 'please' 172 times. Claude noticed." and "3 PM is when most people hit the afternoon slump. You hit Enter." Read `summary.facts` too (one-word prompt, spiciest hour, politest day, "again" counter) for material nobody else has.
- **Banned:** generic lines like "You were busy!", "What a year!", "Great job!" and any line that could fit any user. If a line works without a number from summary.json, rewrite it.
- **Kind.** Roast behaviour, never the person. The user should smile and want to post it.
- **Specific beats generic.** Use their real numbers, real top words and real busiest day. "400 prompts on December 7, mostly in command-center" beats "you were busy".
- **Roast behaviour, never skill or identity.** Self-roast energy. No jokes about race, religion, gender, nationality, health or body. They will post this.
- **Short.** Roasts are at most 1 sentence of about 14 words. The letter is 40 to 70 words.
- **Facts only.** Before you write a number, find it in summary.json. If a fact is not there, do not use it.
- **personality:**
  - A two- to four-word title, like a Wrapped "listening personality".
  - Pick it from their strongest signal. Examples:
    - many subagents: Fleet Admiral
    - mostly after midnight: Night Shift Architect
    - huge prompts: The Novelist
    - many "again" or "wrong": The Perfectionist
    - one dominant project: The Monogamist
    - many projects: The Serial Starter
    - mostly chat with research topics: The Professor
  - Three traits as `[number, short line]`.
- **twin:** an archetype, never a real or private person. For example "The 1 AM Hardware Founder" or "The Thesis-Week Grad Student". Four facts drawn from their data.
- **topics:**
  - Chat export only. Group `chat.titles_sample` into five topics with rough counts.
  - Name the topics in plain words.
  - In safe mode, return `[]`.
- **lies:**
  - Two true statements and one false statement, built by changing one real fact (for example the busiest month).
  - `lie_index` is 0 to 2. `reveal` gives the true fact.
- **book:** a funny title for their year as a book, plus a one-line subtitle.
- **impact:** leave `roasts.impact` empty. The water and energy card shows three published methods side by side with no joke. Sources: `references/impact-methods.md`.
- **letter:**
  - Warm, a little funny, specific, and signed by Claude in the template.
  - Use their first name only if summary or chat context shows it.

## 4. Build (manual path only; serve.py does this for you)

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/build.py" --dir ~/claude-wrapped --png --carousel --reel --clean [--all] [--safe] [--clean-words]
```

**Outputs:**
- `wrapped.html` is the tap-through story. It is one self-contained file (project images are inlined) and works offline.
- `--clean` deletes `summary.json`, `copy.json` and `art/` after the build. Always pass it unless the user wants to re-edit the copy.
- `cards/card-NN.png` are the best 10 cards at 1080x1920. They need Chrome, Chromium or Edge. `--carousel` adds `cards-3x4/` at 1080x1440. `--all` adds `cards-all/` with every card.
- `wrapped-reel.mp4` is a silent H.264 reel of the best 10 (about 26 s, never over 58 s). It needs ffmpeg.
- `--safe` hides names. `--clean-words` shows swear words as f***.

**If Chrome or ffmpeg is missing**, skip those flags and say the page still works.

**On claude.ai,** also show `wrapped.html` as an artifact.

**Then:**
1. Open the page for the user. On macOS run `open`, on Windows `start`, on Linux `xdg-open`.
2. Tell them, in one short block:
   - how many cards they have
   - their personality
   - where the PNGs and the reel are
   - that the "Hide names" button hides project names before they share
   - that everything is in `~/claude-wrapped`, and `rm -rf ~/claude-wrapped` deletes all of it

## Card list

The template skips any card whose data is missing. The best 10 (the share set) are marked with a star.

1. Buckle up *
2. First prompt of the year
3. Guess your hours, with a slider reveal *
4. Where you used Claude (Claude Code, Cowork, claude.ai chats)
5. Top words *
6. Claude clock *
7. Biggest day and streak *
8. Little things (one-word prompt, "again" counter, spiciest hour, politest day, fastest back-and-forth, longest prompt, favourite weekday)
9. First prompt, last prompt
10. Top tools or topics
11. Your model mix *
12. Projects #3, #2 and #1 as trading cards (#1 *)
13. Commits shipped
14. Claude wrote you: tokens of output as a bookshelf of novels *
15. Tokens, energy and water
16. Claude twin
17. Claude status *
18. Two truths and a lie
19. Year as a book
20. Letter from Claude
21. Summary card *

## Notes

- **Active hours:** the sum of gaps between consecutive messages, each gap capped at 5 minutes.
- **Tokens:** deduplicated by request id, because Claude Code writes one reply as several lines.
- **Impact:** three published methods side by side (measured per reply, per token, per token plus power-plant water). Full sources in `references/impact-methods.md`.
- **Old history:** older Claude Code logs may have been cleaned up. `meta.history_starts` says how far back the history goes, and the first-prompt card says "that your computer still remembers".
