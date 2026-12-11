#!/usr/bin/env python3
"""Self-check for the project-name normalizer in extract.py. Run: python3 test_normalize.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract as x

HOME = os.path.expanduser("~").replace("\\", "/")
CASES = [
    # (cwd, folder slug, expected)
    ("/Users/sam/Documents/mds-cortex", "-Users-sam-Documents-mds-cortex", "mds-cortex"),
    (None, "-Users-sam-Documents-mds-cortex", "mds-cortex"),                      # no cwd: strip home + Documents
    ("/Users/sam/Documents/mds-cortex/output/quiz", "-Users-sam-Documents-mds-cortex", "mds-cortex"),   # subfolder is not a project
    ("/private/tmp/claude-501/-Users-sam-Documents-mds-cortex/abc/scratchpad", "-Users-sam-Documents-mds-cortex", "mds-cortex"),
    ("/Users/sam/command-center", "-Users-sam-command-center", "command-center"),
    ("/Users/sam/Documents/app/.claude/worktrees/vigilant-vibrant-wozniak", "-Users-sam-Documents-app--claude-worktrees-vigilant-vibrant-wozniak", "app"),
    (None, "-Users-sam-Documents-app--claude-worktrees-vigilant-vibrant-wozniak", "app"),
    ("/Users/sam/.treehouse/meta-ai-ads-1f601e/1/meta-ai-ads", "-Users-sam--treehouse-meta-ai-ads-1f601e-1-meta-ai-ads", "meta-ai-ads"),
    (None, "-Users-sam--treehouse-mds-cortex-38f266-14-mds-cortex", "mds-cortex"),
    ("/sessions/kind-youthful-sagan", "-sessions-kind-youthful-sagan", "Cowork"),
    (None, "-Users-sam-Documents-vigilant-vibrant-wozniak", "Cowork"),            # bare random name, no parent known
    ("/Users/sam/Documents/meta-ai-ads", "-Users-sam-Documents-meta-ai-ads", "meta-ai-ads"),   # real 3-word name stays
    ("C:\\Users\\sam\\Code\\crate", "C--Users-sam-Code-crate", "crate"),
    (None, "C--Users-sam-Code-crate", "crate"),
    ("/Users/sam/Library/Application Support/Claude/scratch-workspaces/a/b/scratch-2026-09-23-4960ae", "-Users-sam-Library-Application-Support-Claude-scratch-workspaces-a-b-scratch-2026-09-23-4960ae", "Claude app"),
    (None, "-Users-sam", "home"),
    (HOME, "-" + HOME.strip("/").replace("/", "-"), "home"),
    (None, "-home-sam-projects-api-server", "api-server"),
]


def main():
    bad = 0
    for cwd, slug, want in CASES:
        got = x.normalize_project(cwd, slug, resolve_git=False)
        if got != want:
            bad += 1
            print("FAIL cwd=%r slug=%r want=%r got=%r" % (cwd, slug, want, got))
    # the same repo reached by different routes must collapse to one name
    names = {x.normalize_project(c, s, resolve_git=False) for c, s, w in CASES if w == "mds-cortex"}
    if len(names) != 1:
        bad += 1
        print("FAIL duplicates not merged:", names)
    assert x.looks_random_name("vigilant-vibrant-wozniak") and not x.looks_random_name("meta-ai-ads")
    print("%d cases, %d failures" % (len(CASES) + 1, bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
