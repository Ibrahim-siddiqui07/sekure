---
name: onboard
description: Use when the session says sekure is not configured, or when asked to set up, configure, or retune sekure for this repo. Runs a short interview and writes the project profile. Not for general project setup.
metadata:
  triggers: "retune sekure, set up sekure, configure sekure, onboard, sekure profile"
---

# onboard

1. **Detect.** Run `sekure detect` to get the stack and any extra critical paths.
2. **Interview.** Ask the user, pre-filling the detected answers. Use AskUserQuestion when it's available, with at most 4 questions per call.
   1. Rank the priorities: security, speed, performance, readability, cost.
   2. Pick a preset: ship-fast, balanced (the default), fortress, perf-first, prototype or regulated.
   3. Confirm extra critical paths. Show the detected ones; the built-in defaults always apply.
   4. Is this a solo or team project?
   5. Keep a project vault in `docs/brain/`? (default: yes)
   6. Does the project have a UI to check in a browser?
3. **Save the answers** to `.sekure/answers.json` with the keys `preset`, `priorities`, `critical_paths`, `team`, `vault`, `browser` and `stack`.
4. **Show the diff.** Run `sekure init --answers .sekure/answers.json` and show the user the output.
5. **Apply after approval.** Once the user approves, run `sekure init --answers .sekure/answers.json --apply`, then delete `.sekure/answers.json`.
6. **Check tools.** Run `sekure doctor`. If tools are missing, offer `sekure setup`, which only installs with `--yes` after the user agrees.
7. **Summarize** the preset, the priorities, the critical paths and any disabled skills.

Next: continue with the user's original request.
