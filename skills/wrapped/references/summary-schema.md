# summary.json schema

`scripts/extract.py` writes this file. `assets/template.html` reads it, together with `copy.json`, which Claude writes.

- Every key is optional. A missing source means the matching cards are skipped.
- Every list is already sorted, largest first.
- Times are in the user's local timezone.

```json
{
  "meta": {
    "year": 2026,
    "generated_at": "ISO",
    "tz": "Australia/Sydney",
    "safe_mode": false,
    "sources": {"code": true, "cowork": true, "chat_export": false, "git": true},
    "history_starts": "YYYY-MM-DD"
  },
  "totals": {
    "prompts": 0, "replies": 0, "sessions": 0, "work_sessions": 0,
    "active_hours": 0.0, "active_days": 0,
    "first_date": "YYYY-MM-DD", "last_date": "YYYY-MM-DD",
    "tokens": {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0, "estimated_chat": 0}
  },
  "by_source": {
    "code": {"prompts": 0, "sessions": 0, "active_hours": 0.0},
    "cowork": {"prompts": 0, "sessions": 0, "active_hours": 0.0},
    "chat": {"conversations": 0, "prompts": 0, "active_hours": 0.0}
  },
  "by_hour": [24 ints, prompts per local hour 0-23],
  "by_weekday": [7 ints, Monday first],
  "by_month": [12 ints],
  "by_day": {"YYYY-MM-DD": 0},
  "biggest_day": {"date": "YYYY-MM-DD", "prompts": 0, "top_project": "name|null"},
  "longest_streak": {"days": 0, "start": "YYYY-MM-DD", "end": "YYYY-MM-DD"},
  "longest_session": {"hours": 0.0, "date": "YYYY-MM-DD", "project": "name|null"},
  "night": {"after_midnight": 0, "share": 0.0, "peak_hour": 15, "quietest_hour": 7},
  "first_prompt": {"ts": "ISO", "text": "first 280 chars, null in safe mode", "source": "code|cowork|chat", "project": "name|null"},
  "words": {
    "top": [["word", 0]],
    "laughs": {"lol": 0, "lmao": 0, "haha": 0},
    "swears": {"word": 0},
    "politeness": {"please": 0, "thanks": 0},
    "corrections": {"no": 0, "again": 0, "shorter": 0, "wrong": 0, "undo": 0, "stop": 0},
    "absolutely_right": 0,
    "interruptions": 0,
    "median_prompt_words": 0,
    "longest_prompt_words": 0
  },
  "facts": {
    "one_word": {"word": "ok", "count": 0, "total": 0},
    "politest_day": {"date": "YYYY-MM-DD", "count": 0},
    "spiciest_hour": {"hour": 3, "count": 0},
    "again": 0,
    "longest_prompt": {"words": 0, "start": "first 8 words, null in safe mode"},
    "last_prompt": {"ts": "ISO", "text": "null in safe mode"},
    "fastest": {"seconds": 0, "date": "YYYY-MM-DD"}
  },
  "code": {
    "tools": [["Bash", 0]], "mcp": [["server", 0]], "skills": [["name", 0]],
    "models": [["claude-opus-5-5", 0]],
    "subagents": 0, "agent_messages": 0,
    "files_edited": 0, "top_files": [["name.ext", 0]], "languages": [["Python", 0]],
    "bash_top": [["git", 0]],
    "projects": [{"name": "x", "prompts": 0, "active_hours": 0.0, "tokens": 0}]
  },
  "chat": {
    "conversations": 0, "messages": 0,
    "longest": {"title": "x", "messages": 0},
    "titles_sample": ["up to 400 titles, empty in safe mode"],
    "attachments": [["pdf", 0]]
  },
  "git": {
    "repos": 0, "commits": 0, "claude_commits": 0,
    "lines_added": 0, "lines_removed": 0,
    "languages": [["Python", 0]],
    "projects": [{"name": "x", "description": "x|null", "commits": 0, "claude_commits": 0,
                  "first_commit": "YYYY-MM-DD", "lang": "Python", "art": "art/x.png|null"}]
  },
  "impact": {
    "kwh": [0, 0, 0], "litres": [0, 0, 0], "kg_co2": [0, 0, 0],
    "weighted_ktokens": [0, 0, 0],
    "compare": {"showers": 0, "fridge_days": 0, "car_km": 0, "netflix_hours": 0}
  }
}
```

# copy.json

Claude writes this file after it reads summary.json. Every line must rest on a number in summary.json. Never invent facts.

```json
{
  "personality": {"name": "The Fleet Admiral", "line": "one sentence", "traits": [["778", "subagents sent on missions."], ["…", "…"], ["…", "…"]]},
  "book": {"title": "Your year as a book title", "subtitle": "one line"},
  "topics": [["Topic", 0]],
  "twin": {"name": "a famous-builder archetype, never a real private person", "line": "why", "facts": [["Usually works", "After dark"], ["Says", "bro"]]},
  "lies": {"statements": ["three short statements, two true and one false"], "lie_index": 1, "reveal": "one line"},
  "roasts": {"first_prompt": "", "hours": "", "words": "", "clock": "", "biggest_day": "", "projects": "", "impact": "", "status": ""},
  "letter": "A short note from Claude to the user about their year, 40-70 words, warm and funny, specific."
}
```
