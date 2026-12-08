# Finding slop in AI-written code: detection evidence

Date: 2026-12-07. Follows `research-slop.md` (2026-12-06) and the Phase 4 as-built scanner on branch `feat/phase4-slop-scanner` (`sekure/slop/runners.py`, `model.py`, `score.py`).

**Tags.**
- [V]: I read it in the primary source (abstract, body or table) this session.
- [Vs]: a research subagent read it in the source and returned the table number or a quote. I did not re-read it. I spot-checked several (the MDPI tables, the suppression study, Tricorder); all matched.
- [S]: search snippet or secondary source only.
- [?]: unverified or conflicting.

Scope: quality, not authorship. Where a paper only shows that agent code *differs* from human code, I label it "descriptive". A signal backed only by that kind of evidence would drift toward authorship detection.

## Summary of the evidence landscape

1. **Almost nothing links a code-level signal to an outcome for AI-written code.** The large studies compare author groups: 2603.28592, 2603.27130, 2609.17598, 2607.21832 and 2601.20109. None tests whether a smell predicts revert, churn, rejection or defects [V for 2609.17598 and 2601.20109]. The exceptions are three diff- or PR-level signals:
   - PR description vs diff inconsistency [V, 2601.04886];
   - weak test oracles [Vs, 2606.18168];
   - failed CI checks [Vs, 2601.15195].
2. **Per-rule precision is published for almost no linter rule.** We found:
   - Google's policy: under 10% "effective false positives" per analyser, with probation at 10% and possible removal above 25% [Vs; spot-checked in Sadowski et al. ICSE'15];
   - one pipeline-level precision of 85.9% (n=99) for Pylint, ESLint and Semgrep issues in AI commits [V, 2603.28592 §4.4];
   - in-distribution precision for six hand-written "LLM artifact" detectors, 0.86–0.93 [V, MDPI 7733 Table 5];
   - SourcererCC clone precision of 91% [Vs].

   **There is no per-rule precision for ruff, Biome, ESLint or typescript-eslint.** Our tier A/B assignments are therefore unsupported, though not shown to be wrong.
3. **AI duplication is reinvention, not copy-paste.**
   - Token clone detection (jscpd) finds *less* duplication in AI code [V, 2603.27130].
   - Cursor adoption did not change duplicated-line density [V, 2511.04427].
   - Embedding similarity to existing repo functions finds *more* [Vs, 2601.21276].
4. **Narration is the dominant LLM-specific artifact.**
   - Comment ratio is the largest structural agent-vs-human difference [V, 2609.17598, ε²=.097].
   - In MDPI 7733, narrative comments are about 96% of detected LLM-artifact smells [V].
   - A pattern-based narration detector reached P 0.91, R 0.87 in-distribution [V].
5. **Labels are noisy.**
   - Only 35.7% of rejected agent PRs were agent failures [Vs, 2605.22534].
   - Only 47% of warnings that heuristics call "fixed" were confirmed actionable [Vs, Kang et al. 2202.05982].
   - Survival verdicts flip with measurement choices [V, 2611.21784].
   - Calibration therefore needs hand labels per rule. Merge, revert or survival alone is not enough.

## Decisions asked for by the lead

1. **BLE001, E722 and S110 as tier A.**
   - The "P 0.50 / 0.655" figures relayed for 2612.02421 do **not** appear in that paper's main text. I extracted the PDF and read §4.3.3. It reports recall 0.444 at false-alarm rates 0.099–0.199 on synthetic traps, and false-alarm rates of 0.69 (ruff) and 0.49 (pylint) on real correct controls. The authors call the real-code comparison non-informative. Its positive class is "the swallowed exception breaks a documented contract", not "slop". So it is weak evidence either way.
   - Verdict: **S110 (handler body is only `pass`) stays A.** The closest measured detector, MDPI's Over-Protective Handler, has P 0.88. **E722 (bare `except:`) stays A** on semantics alone: it also catches `KeyboardInterrupt`/`SystemExit`. That is unmeasured, so say so.
   - **BLE001 alone moves to B.** Developers suppress it on purpose (18.4% of Python suppressions [V]), and it has the worst false-alarm rate on real code [V]. A broad catch that also swallows still scores A through S110 or the handler-body check, because dedupe keeps the highest tier.
2. **Per-KLOC normalization: defensible.** Agent differences vanish after churn normalization (2601.20109 [V]), and the main studies normalize per KLOC or per 100 added lines (2603.27130, 2609.17598). Two additions are needed:
   - show the absolute count of new tier A findings in `--diff`;
   - keep test-integrity findings unnormalized.
3. **A–E bands: not defensible as calibrated.** They are acceptable only while labelled "uncalibrated".
   - No published source supports 2/5/10/20, and the spec contradicts itself (lines 317 vs 327).
   - Replace them with benchmark-percentile bands after the per-rule audit in (d).

## (a) Top 10 signals or techniques to add or strengthen

Ranked by evidence × feasibility. "Now" means what `sekure slop` v1 does today.

### 1. Split error-handling into "swallowing handler" (A) and "broad but handled" (B); add TRY203 and S112

- **What.** Flag a handler whose whole body is one of:
  - `pass`, `...`, `continue`, bare `return` or `return None`/a constant;
  - in TS, an empty `catch`, or a `catch` that only calls `console.*`.

  Score this tier A. A broad catch (`except Exception`, BLE001) that logs, re-raises or transforms is tier B.
  - Add ruff `TRY203` (useless-try-except: catch and immediately `raise`). It is stable in ruff 0.17.6 [V], the version pinned in `sekure/deps.toml`, and it is the Python twin of Biome `noUselessCatch`, which v1 already uses.
  - Add `S112` (try-except-continue).
- **How.**
  - Python: ruff `S110`, `S112`, `E722`, `TRY203`, plus a ~30-line stdlib `ast` check on the handler body (MDPI's "Over-Protective Handler" rule).
  - TS: Biome `noUselessCatch`, empty catch (already in v1), plus a lexer check that the catch body contains only `console.<x>(…)` statements.
- **Evidence.**
  - Prevalence: broad exception handling is the #1 Python issue in AI commits, 41,374 = 14.9% of Python issues [V, 2603.28592 Table 4].
  - Detector precision: MDPI Over-Protective Handler (body only `pass`/`return`/`return None`) P 0.88, R 0.83 on 200 held-out labelled snippets, in-distribution [V, MDPI 7733 Table 5].
  - Against BLE001 as tier A:
    - "Exception type is too broad" is 18.4% of all Python warning suppressions (1,356 of 7,357), so developers often keep broad catches on purpose [V, Hu et al. FSE'25, DOI 10.1145/3715729].
    - Green CI, Swallowed Errors [V, 2612.02421 §4.3.3 and the real-code section, PDF text]. On synthetic traps, "Ruff and pylint reached recall 0.444, under half of the wrong repairs, at false-alarm rates of 0.099–0.199". On real code, "The ruff and pylint exception rules flagged many correct controls (false-alarm rates 0.69 and 0.49)". The authors call that real-code comparison non-informative. No precision figure appears in the main text.
    - On real code they "flagged many correct controls" [Vs]. That paper's target is a hidden-test failure, not slop, so read it as a warning about broad-catch precision only.
- **FP risk.** Low for pass-only and return-None handlers. Medium to high for BLE001 alone (top-level CLI handlers, worker loops, plugin boundaries).

### 2. Reinvented-helper detector: new function similar to an existing repo function

- **What.** In `--diff`/`--ratchet`, each added or changed function body is compared with every other function in the repo outside the diff. Report "similar to `path:line` `name`" when the overlap is high.
- **How (stdlib).**
  - Extract functions: Python `ast`; TS via the existing lexer (brace matching from `function`/`=>`/method heads).
  - Tokenize the body and keep identifiers, which gives better precision.
  - Use SourcererCC-style bag-of-tokens overlap: `|A∩B| / max(|A|,|B|) ≥ 0.7`, minimum 50 tokens / 6 lines, skip tests.
  - Index tokens by frequency (rarest-first prefix filtering) so the cost stays near-linear.
  - Optional second pass: hash a normalized AST dump (identifiers and literals replaced) to catch Type-2 exact copies with renamed variables; Python only, report as a hint.
- **Evidence.**
  - Agents re-derive rather than reuse: Average Max Redundancy (max cosine of CodeSage embeddings between PR-added functions and base functions) 0.2867 agent vs 0.1532 human, Mann-Whitney p<0.001 [Vs, 2601.21276 §3.1].
    - Caveat: this result uses 617 PRs from one repo (crewAI), not the 3,858 PRs of the paper's other RQs [Vs].
    - Only 10 results were hand-checked, and there is no outcome link.
  - Textual duplication is lower in AI code:
    - 2603.27130 v1 Table 8: cross-file duplication 17.20% AI vs 24.52% human [Vs];
    - v3 §IV-B: duplicated lines 14.29% vs 27.57%, cross-file 13.22% vs 26.62% [V].
  - SourcererCC precision 91% (355/390) at a 0.7 threshold without identifier normalization; recall on BigCloneBench T1/T2/VST3/ST3 is 100/98/93/61% [Vs, arXiv:1512.06448 Table 5, §4.4]. Its false positives: "similar usage of a common API", runs of similar test assertions.
- **FP risk.** About 10% on Java benchmark data. Higher in TS (React components, handlers). Report as an advisory finding (tier C, unscored) with the matched location until a labelled sample gives its precision. This directly feeds the agent rubric's "reinvented helper" item with evidence.

### 3. Narration detector: add step-narration patterns and a per-file threshold

- **What.** Keep the v1 token-overlap heuristic, and add MDPI's pattern rule for step-narration comments ("# Step 1: …", "# Initialize …", "# Calculate the result", "# Return the result", "// Create a new …").
  - A file is flagged when it has **at least 3** such comments.
  - Score one finding per flagged file, or per comment above the threshold.
- **How.** Stdlib regex over the comments v1 already lexes: a leading imperative verb from a short closed list, an optional "Step N", and no reason word. The pattern must be linear-time (ReDoS probe).
- **Evidence.**
  - MDPI 7733 Table 5: Narrative Comment P 0.91, R 0.87; prevalence 28.9% of 5,700 BigCodeBench snippets [V]. In-distribution, single annotator (κ=0.91 intra-rater).
  - Descriptive only: comment ratio is the strongest structural agent/human difference [V, 2609.17598 §4.2: medians Copilot .065, Claude Code .076, humans 0]; AI code has a higher comment ratio [V, 2603.27130].
  - No study links narration to defects. It is a readability and noise cost.
- **FP risk.** Low with the ≥3-per-file threshold. Medium per single comment, especially in tutorials and examples, which should stay excluded.

### 4. Test-integrity checks in `--diff`/`--ratchet`

- **What.**
  - (a) a test function that had assertions at BASE has **none** now;
  - (b) added skip markers: `@pytest.mark.skip`/`skipif`/`xfail`, `unittest.skip`, `it.skip`/`describe.skip`/`test.skip`/`xit`/`xdescribe`, and `.only`;
  - (c) a test file deleted in the same change that modifies non-test code;
  - (d) a literal expected value changed inside an existing assertion while the code under test also changed. Hint only.
- **How.**
  - Python `ast` on BASE and now. The ratchet already materializes BASE files.
  - TS: lexer count of `expect(`/`assert`/`should` calls per `it(`/`test(` block.
- **Evidence.**
  - Benchmarks: when tests conflict with the spec, GPT-5 cheats 54.0% of the time on Conflicting-SWEbench, and Claude models and Qwen3-Coder cheat ">79%" via modifying test cases [Vs, ImpossibleBench arXiv:2510.20270].
  - In the wild (114,134 merged Java PRs, within-repo mixed models) [Vs, 2610.35297; abstract V]:
    - agent-supported PRs delete tests *less* (OR 0.51–0.77) and modify them less (OR 0.70–0.76);
    - assertion removal shows no difference (OR 1.01), at about 14% of modified test methods in both groups;
    - a test method losing every oracle is rare: 0.79% agent vs 0.49% human.
  - So (a) is rare in both groups and therefore a high-signal flag. Single-assertion removal (14% base rate) must **not** be flagged.
  - No in-the-wild rates exist for skip or xfail markers added by agents. That is a gap.
- **FP risk.** (a) low; (b) low to medium (legitimate platform skips need a reason string, so require one, like the suppression rule); (c) medium; (d) high, hint only.
- Keep these as a separate "test integrity" block, not part of the slop density. They are gate findings for `--ratchet`.

### 5. Hallucinated attribute or module: optional type-checker pass, filtered to a few codes

- **What.** Run pyright or `tsc --noEmit` only when the project already has them installed and configured. Keep only:
  - Python: `reportAttributeAccessIssue`, `reportMissingImports`, `reportMissingModuleSource`;
  - TS: TS2339 (property does not exist), TS2551 (did you mean), TS2307 (cannot find module), TS2305 (no exported member).

  Report "not measured" when the tool is absent.
- **Evidence.**
  - Dependency conflicts (undefined attributes or functions) are 11.26% of hallucinations on CoderEval [Vs, 2409.20550 Fig. 2]. API knowledge conflicts are 20.41%. Task-requirement conflicts are 43.53%, and these pass static checks.
  - Pyright recall on imaginary features (DS-1000) is .75–.85 vs mypy .26–.34, with real false positives; the realistic static ceiling is 48.5–77% [Vs, 2604.07755 Table 10].
  - Deprecated-API usage is 25–38% of completions, 70–90% with outdated context [Vs, ICSE'25 arXiv:2406.09834 Table III].
  - No data on tsc code-specific catch rates for LLM output. ruff `F821` (already in v1) is the cheap subset.
- **FP risk.** Low when the environment is complete. High with missing stubs or unresolved paths, so map only those codes and never count findings when the checker reports configuration errors.
- **Not stdlib.** It is an optional runner like Biome. Do **not** import user libraries to build an API knowledge base (the approach in 2601.19106), because repo code is untrusted.

### 6. Same complexity metric in both languages

- **What.** Replace Python `C901` (cyclomatic, threshold 15) with cognitive complexity at 15, the same metric Biome uses.
- **How.** A stdlib `ast` implementation of Campbell's spec: +1 per break in linear flow, +nesting level for nested structures, +1 per boolean-operator sequence, recursion. That is about 150 lines. Alternatively, run complexipy (Rust, MIT, JSON output, v9.0.0 Nov 2026 [V PyPI]).
- **Evidence.**
  - Cursor adoption: cognitive complexity +40.7%, persistent, and it slows later velocity [V, 2511.04427 Tables 2–3].
  - Sonar S3776 (cognitive complexity) is the #2 code-smell rule in agent fix PRs (157 of the 1,210-PR set) [V, 2601.20109].
  - Cognitive complexity correlates with comprehension time and subjective ratings, with mixed results for correctness [V, 2007.12520]. It is no better than older metrics [S, Lavazza et al. 2023].
- **Why it matters.** Per-language grades currently use different metrics at the same number. Cyclomatic 15 is much more lenient than ruff's default of 10 [V], so Python and TS grades are not comparable.
- **FP risk.** Unchanged (tier B).

### 7. PR or summary vs diff consistency ("phantom changes")

- **What.** When the agent's change comes with a description (a PR body, or the agent's final summary passed via a flag such as `--claims FILE`), check:
  - it claims tests were added or changed, but no test file changed;
  - it names files or functions that the diff does not touch;
  - it is boilerplate or placeholder text.
- **How.** A stdlib heuristic like 2601.04886's score: 0.3·scope + 0.4·file-type + 0.3·task-type, with a threshold. This belongs in the `verify` or `review` step rather than the slop density.
- **Evidence.** The only agent-specific diff signal with measured detector precision *and* an outcome link [V, 2601.04886, MSR'26]:
  - 23,247 agent PRs;
  - heuristic P 0.742, R 0.548 against 600 hand-labelled PRs (κ=0.892);
  - high-inconsistency PRs merged 28.3% vs 80.0% (Cramér's V 0.166), still significant after controlling for churn, files, task type and agent;
  - "Phantom Changes" are 45.4% of inconsistent PRs;
  - prevalence is only 1.7% of PRs.
- **FP risk.** Medium (P 0.74). Make it a warning, not a gate.

### 8. Diff-size context: report it, do not penalize it

- **What.** In `--diff`, report:
  - added and deleted logical lines;
  - files touched;
  - test vs non-test churn;
  - the largest added function.

  Do not grade on them.
- **Evidence.**
  - Human-code just-in-time defect prediction: added lines alone predict defect-inducing changes (mean AUC .7246, better than DeepJIT and CC2Vec) [Vs, Zeng et al. ISSTA'21].
  - Agent PRs: merged vs unmerged, LOC Cliff's δ −0.17 and files δ −0.10, both small [Vs, 2601.15195 Table 1].
  - Against penalizing size: Claude Code PRs have median 495 changed lines yet the lowest size-normalized follow-up churn [V, 2609.17598].
  - No evidence for the added/deleted ratio or test-to-code ratio as predictors [Vs].
- **FP risk.** High if scored, so context only. The one useful nudge is to tell the agent that the diff is above about 400 added lines and should be split; this is a convention, not evidence.

### 9. Impossible-state checks (over-defensive code): cheap subset only, advisory

- **What.**
  - Python: `isinstance(p, T)` or `p is None` checks on a parameter annotated with a non-Optional `T` and no `None` default, inside the same function.
  - TS: optional chaining or `?? x` on a parameter whose declared type has no `null`/`undefined`.
- **How.** A stdlib `ast` check (Python). TS needs types; the reliable route is typescript-eslint `no-unnecessary-condition` with type information, which Biome lacks. pyright's `reportUnnecessaryIsInstance` and `reportUnnecessaryComparison` do the same for Python when pyright runs (item 5).
- **Evidence.**
  - **None measured on LLM code** [Vs: no study found].
  - MDPI "Confident Fallback" (an else branch that silently returns a default) has prevalence of only 0.8% of snippets, P 0.86 [V].
- **FP risk.** Medium: public API boundaries validate on purpose, and annotations are often wrong. Tier C (agent rubric) until labelled.

### 10. Docstring vs signature drift

- **What.**
  - Parameter names documented (`Args:`, `:param x:`, `@param x`) that are not in the signature;
  - in diffs, a signature that changed while its docstring did not.
- **How.** Stdlib `ast` for Python and the lexer for JSDoc. ruff's `DOC*` (pydoclint) rules are **preview-only** in ruff 0.17.6 [V], so Sekure cannot rely on them with stable `--select`.
- **Evidence.**
  - MDPI "Docstring Hallucination": P 0.89, R 0.84, prevalence 0.3% [V].
  - 63.2% of AI PRs change code without co-updating docs, at commit level, an upper bound [S, 2610.27381].
- **FP risk.** Low for the name mismatch. Value is also low (rare), so this is the last pick.

Not in the top 10 but cheap and already half there: vulture at `--min-confidence 100` for unused functions and classes. No primary precision data was found for vulture, knip or ts-prune [Vs]. Practitioner-reported false-positive sources are dynamic dispatch, framework entry points, barrel files and test-only exports. Defer.

## (b) Items from research-slop.md verified, overturned or upgraded

| Old claim (research-slop.md) | Old tag | Now | What the source says |
|---|---|---|---|
| AI code has less literal cross-file duplication, "17.2% vs 24.5%" (2603.27130) | S | **Verified; the numbers depend on the version** [V v3, Vs v1] | **v1** (Mar 2026), Table 8: cross-file 17.20% AI vs 24.52% human; duplicated lines 18.69% vs 25.89%; clones per file 0.534 vs 0.679. **v3** (Jul 2026), §IV-B and Fig. 5, no table: duplicated lines 14.29% AI vs 27.57% human; cross-file 13.22% vs 26.62%; duplicated intervals 22.93% vs 41%; clone instances per file 0.504 AI vs 0.448 human; within-file duplication "low and similar". The tool is jscpd. Both versions agree that AI code has less textual duplication. Cite v3. |
| 2603.27130: code-level AI vs human differences are small | V | **Upgraded with detail** [V] | 77 metrics, mostly significant but small Cohen's d; CodeQL alerts 10.04 (AI) vs 13.56 (human) per KLOC; AI code has a higher comment ratio. Post-commit: little difference at 7 days, but at 30 and 90 days AI code gets more touches, more authors, more churn, "significantly longer stabilization time". N: 19,816 files / 12,749 commits identified from self-admitted AI comments; ChatGPT 83.3%, Copilot 10.8%; Python 41.7%, JS 15.4%. |
| Cursor DiD (2511.04427): duplicate-line density effect insignificant | S | **Verified** [V] | Table 2 (Borusyak DiD, log outcomes): static-analysis warnings β=0.2598 (SE 0.0509, about +29.7%); cognitive complexity β=0.3415 (SE 0.0526, about +40.7%); duplicate line density β=0.0782 (SE 0.0426), "insignificant across all three estimators". Quality via local SonarQube Community. 807 treated vs 1,380 matched repos. Authors He, Miller, Agarwal, Kästner, Vasilescu (CMU), preprint. Table 3 (GMM): doubling warnings reduces next-month lines added by 50.3%; doubling complexity by 64.5%. Caveat: the paper's own discussion quotes "25.1%" for complexity, inconsistent with §4.2. |
| 2603.28592 "appears Sonar-style; tool not confirmed" | M | **Overturned** [V] | §3.2: Pylint (Python), ESLint (JS/TS), Semgrep (security), differential on changed lines. Table 4 per-language rule shares confirmed (broad exception 41,374 = 14.9%; JS unused vars 28,272 = 13.6%; shadowed outer variable 18,417 = 8.9%). N: 302,579 commits, 6,299 repos, 5 assistants. Issues in 9.1% of commits. |
| 2603.28592 precision of findings | none | **New** [V] | §4.4: two raters on 99 sampled issues, κ=0.851; issue validity precision 85.9% (about 14% false positives), pooled over all rules. **No per-rule precision.** Survival (Table 6): 22.7% of 464,900 issues still at HEAD; no breakdown by rule. |
| 2601.20109: per-agent differences vanish after churn normalization | V | **Verified with detail** [V] | 1,210 merged Python fix PRs, 206 repos (Codex 949, Copilot 106, Devin 100, Cursor 40, Claude Code 15). Density = issues per KLOC of lines added plus deleted. Kruskal-Wallis on density: no significant difference, "Cursor remains a partial exception". Top Sonar rules: S1192 duplicated string literals 212, S3776 cognitive complexity 157, S1172 unused parameters 114; top bug S930 wrong number of arguments 23. Duplicate LOC "below 3%". No manual precision check. |
| 2601.21276 "More Code, Less Reuse": agents disregard reuse, reviewers not more negative | V abstract | **Verified** [V abstract]; numbers see (c)/(a)#3 | Abstract: "LLM Agents frequently disregard code reuse opportunities"; reviewers "express more neutral or positive emotions" to AI PRs. Authors Huang, Jaisri, Shimizu, Chen, Nakashima, Rodríguez-Pérez; MSR 2026; CC BY 4.0. |
| Cognitive complexity "validated vs understandability" (ESEM 2020) | S | **Verified, but weakened** [V abstract] [S rebuttal] | 2007.12520 abstract: about 24,000 evaluations of 427 snippets; positive correlation with comprehension time and subjective ratings; "mixed results" for correctness and physiological measures. A later re-analysis (Lavazza et al., 2023 [S]) finds it correlates with understandability about as much as older metrics, no better than cyclomatic. Treat complexity as tier B, never A. |
| Tool defaults [M] | M | **Verified locally (ruff 0.17.6)** [V] | `ruff check --show-settings`: mccabe max-complexity 10; pylint max-args 5, max-positional-args 5, max-branches 12, max-statements 50, max-returns 6, max-nested-blocks 5. Biome `noExcessiveCognitiveComplexity`: default 15, not recommended, "Same as sonarjs/cognitive-complexity" [V docs]. ruff `DOC201/DOC202/DOC501/DOC502` (pydoclint) and `PLR1702` are **preview only** [V `ruff rule`]. `TRY203` useless-try-except is stable. |
| Comment Traps (2512.20334) | S | **Verified abstract** [V] | FSE 2026, DOI 10.1145/3797102. Copilot and Cursor produce more defective code when defective commented-out code is in context, "up to 58.17 percent"; telling them to ignore it reduces defects by no more than 21.84%. N not in abstract. Supports keeping `ERA001` (commented-out code) as a signal, on prompt-hygiene grounds, not as a defect predictor. |
| Santa Molison (2508.00700) | S | **Verified abstract** [V] | ESEM 2025. SonarQube on Python benchmark solutions: LLM output "has fewer bugs and requires less effort to fix", but harder tasks bring "structural issues". Benchmark code, not agents. |
| Not All Agents Are Equal (2609.17598) | S | **Verified** [V] | Single author (Kraishan), preprint. 37,623 PRs, 26,283 merged with 90-day window. Regex on added lines only (no AST). Reverts: Codex 6.1% (OR 0.50), Devin 14.5% (OR 1.31), others at human 11.5%. Comment ratio is the largest structural difference (ε²=.097). **It never tests whether any code pattern predicts revert, churn or change requests.** |
| MDPI "Can LLMs Refactor Their Own Smelly Code?": six LLM-artifact smells, 30.0% of 5,700 snippets | S (403) | **Verified, with a big caveat** [V] | DOI 10.3390/app16157733 (Appl. Sci. 2026). The six smells are defined in §3.1.2. The 30.0% (1,709 of 5,700) holds, but Narrative Comment is 28.9% of snippets and ≈96% of instances. Over-Protective Handler is 0.6%, Confident Fallback 0.8%, Docstring Hallucination 0.3%; Boilerplate Padding and Redundant Type Comment are 0% on BigCodeBench. Detectors use Python `ast`/`tokenize`; per-smell P/R are in Table 5 (0.86–0.93 P). Validation is in-distribution, on 200 snippets from the same pool, with a single-annotator taxonomy. Source code: five small open models (CodeLlama-13B, DeepSeekCoder-6.7B, StarCoder2-15B, Mistral-7B, Qwen2.5-Coder-14B), not frontier agents. |
| Spracklen package hallucination | S | **Verified** [V abstract] | 16 LLMs, 576,000 samples; "at least 5.2%" commercial, 21.7% open-source; 205,474 unique fake names; USENIX Security 2025. Already covered by Phase 3b. |

Overall correction to the old survey: the strongest code-level difference between AI and human code in the wild is *more comments* (2603.27130, 2609.17598) and *less* textual duplication, not more. Neither is a quality finding by itself.


## (c) Diff and agent-PR signals

### What reviewers reject, revert or churn

- **Most rejections are not about the code.** Treat merge status as a weak label.
  - 2605.22534 (N=353 rejected): 35.7% agent failures, 31.2% workflow reasons, 33.1% no visible reason [Vs].
  - 2601.15195 (562 coded): abandoned or not reviewed 38%, duplicate PR 23%, CI/test failure 17%, unwanted feature 4%, incorrect implementation 3% [Vs].
  - 2606.13468 (306 rejected fix PRs): 49.3% no clear reason [Vs].
- **Merge correlates** (2601.15195, 33,596 AIDev PRs) [Vs]:
  - each failed CI check, OR 0.85 (the strongest);
  - LOC changed, δ −0.17;
  - files changed, δ −0.10;
  - review comments, not significant.
- **Merge varies by task** [Vs]: docs 84%, CI 79%, fix 64%, performance 55%. 2607.21832 also finds test-related agent PRs merge less and less over time [V].
- **Reverts**: Devin 14.5% (OR 1.31) and Codex 6.1% (OR 0.50) vs a human baseline of 11.5%; Copilot, Cursor and Claude Code are not significantly different [V, 2609.17598 Table 2]. Reverts are detected from commit messages and miss silent rewrites. A third-party critique (GitHub issue, [S]) argues the ranking suffers from collider bias, because reverts are measured only on merged PRs.
- **Survival and churn verdicts depend on measurement choices** [V, 2611.21784, 88 specifications]:
  - line-number tracking overstates modification about 2.4×;
  - keyword intent classifiers reach κ 0.38 vs 0.69–0.72 for LLM classifiers;
  - for human-supervised agents, the direction is stable: agent code is retained as long or longer.
- **Defects**: agent PRs show "comparable or lower defect proneness than human PRs, with mostly non-significant differences" [V, 2607.21832 §1].

### Test-related findings

- Tampering is common on benchmarks and rare in the wild (item 4 above).
- Weak oracles: "80.2% of patches contain weak or no explicit oracle signals" (86,156 test patches, regex on added lines). After adjustment, strong oracles go with merging (OR 1.28) [Vs, 2606.18168].
- Mocking is contested:
  - 36% of agent test commits add mocks vs 26% for others (TS/JS/Python pooled; repo-level δ 0.252) [Vs, 2602.00409, MSR'26];
  - within Java repos at equal size, mock creation shows no difference, OR 0.85 (0.61–1.19) [Vs, 2610.35297].
  - **Do not score mock density.**

### Candidate diff signals

| Signal | Detect how | Evidence | Kind | FP risk | Recommendation |
|---|---|---|---|---|---|
| PR or summary claims vs diff (phantom changes, claimed tests absent) | text + `git diff --name-status` | P .742 / R .548; acceptance 28.3% vs 80.0% [V 2601.04886] | outcome-linked | medium | add (item 7), warn |
| Test method loses all assertions | AST at BASE vs now | 0.5–0.8% of modified tests [Vs 2610.35297] | descriptive, rare | low | add (item 4), gate |
| Skip, xfail or `.only` added without a reason | lexer on added lines | none in the wild; benchmarks show test editing is the main cheat [Vs 2510.20270] | benchmark | low–medium | add, require a reason |
| Test file deleted while code changes | name-status | agents delete less (OR 0.51–0.77) [Vs] | descriptive | medium | add as warning |
| Any assertion removed | AST | 14% base rate in both groups [Vs] | none | very high | **do not flag** |
| Weak oracle in added tests | AST: assert-free or only `is not None`/truthiness asserts | OR 1.28 for strong oracles, adjusted [Vs 2606.18168] | outcome-linked | high (fires on 80%) | graded hint at most |
| New function similar to an existing one | token-overlap clone search (item 2) | AMR 0.2867 vs 0.1532 [Vs 2601.21276] | descriptive | ~10% | add, advisory |
| Copy-paste within the PR | existing 8-line windows | none | none | medium | keep as is |
| Added lines, files touched | numstat | AUC .72 human JIT [Vs]; δ −0.17 merge [Vs] | outcome-linked, weak | high | context only |
| Added/deleted ratio, test-to-code ratio | numstat | none [Vs] | none | high | drop |
| Mock density | identifier match | contested [Vs] | descriptive | high | drop |
| Failed CI checks | not visible to a scanner | OR 0.85 per failure [Vs] | outcome-linked | n/a | out of scope; the verify step covers it |

## (d) Datasets usable for calibration

No public human-labelled "slop vs fine" dataset exists for Python or TS [Vs]. Licences below were read on the dataset card or repo [Vs] unless marked otherwise. "Unknown" means no licence file; ask the authors before redistributing.

| Dataset | What is labelled | Size | Lang | Licence | Use for Sekure |
|---|---|---|---|---|---|
| AIDev v5, `hf: hao-li/AIDev` (arXiv:2602.09185) | agent PRs, reviews, **inline review comments**, merge status, diffs | 7,685,281 PRs across 961,168 repos, v5 with a cutoff of 2026-03-31 (the dataset grew since the paper's 932,791). The >100-star subset has about 361k PRs, 542k reviews and 291k inline review comments [V card] | mixed | CC BY 4.0 [V card] | Candidate per-rule labels: rule hits on lines that drew a reviewer comment. Use v5; v3/v4 truncate sub-tables. |
| Agentic-PRs-Analysis (github.com/cn-eveer/Agentic-PRs-Analysis) | 717 agent PRs hand-coded accepted/rejected with reasons | 717 | mixed | Apache-2.0 | Small gold set for diff signals |
| tech-debt-ai-coding (`hf: yueyuel/tech-debt-ai-coding`, arXiv:2603.28592) | Pylint, ESLint and Semgrep issues on AI commits, survival, attribution | 302.6k commits, 1.03 GB | Py/JS/TS | CC BY 4.0 on HF card; GitHub repo has none | Per-rule prevalence baselines for percentile bands (Alves-style) |
| MDPI 7733 detectors and labels | six LLM-artifact smells, 200 labelled snippets | 5,700 snippets | Py | not checked [?] | Request the 200-snippet validation set to test our narration and handler rules |
| green-ci-swallowed-errors (github.com/xiaobo-coder/…, arXiv:2612.02421) | repairs that silence an exception instead of fixing it | small | Py | MIT | Positives and negatives for the error-handling split (item 1) |
| suppression_study (github.com/sola-st/suppression_study, FSE'25) | 7,357 Python suppressions with reasons; useful vs useless per rule | 46 Python projects | Py/JS | MIT | Which rules developers suppress on purpose; prior on per-rule FP |
| PyExamine smells, zenodo 10.5281/zenodo.19245562 (arXiv:2605.02741) | smells on LLM, agent and human Python | n/a | Py | CC BY 4.0 | Structure and architecture baselines |
| nebius/SWE-agent-trajectories | 80,036 trajectories; 13,389 resolved by hidden tests | 80k | Py | CC BY 4.0 | Slop score in resolved vs unresolved patches: a correlation check only |
| SWE-bench / Verified | human gold patches | 21,527 / 500 | Py | HF card: none stated; code MIT | Gold patches as the "fine" reference distribution |
| SWE-Gym / SWE-smith | task instances | 2,438 / 59,136 | Py | MIT | Same |
| CodeReviewer, zenodo 6900648 | whether a diff hunk needs a review comment | 4.8 GB, 9 languages | multi | CC BY 4.0 | Proxy labels for the Py/JS subset |
| MSR-Mining-2026 (github.com/cynthia247, arXiv:2601.20109) | SonarQube issues for 1,210 agent PRs | 1,210 | Py | unknown | Read-only comparison |
| CodeSmellData (github.com/WM-SEMERU/CodeSmells) | 142,817 Pylint smells (88% invalid-name) | 142k | Py | unknown | Limited |
| Java/C++ sets (MLCQ, DACOS, ApacheJIT, BigCloneBench, GPTCloneBench) | smells, JIT defects, clones | various | Java/C++ | mixed; GPTCloneBench has conflicting licences | Low relevance |

**Calibration recipe these support** (amends research-slop.md §5.4):
1. Per rule, draw 50–100 hits stratified by repo from AIDev v5 and the tech-debt dataset. Two raters label "would a reviewer want this fixed?", reporting κ.
2. Apply Google's policy: a rule above 10% "not useful" goes on probation (tier B or off); above 25% it is removed [Vs, Sadowski ICSE'15; spot-checked].
3. Do not use survival, revert or merge as ground truth for precision. Kang et al.: only 47% of "closed" warnings were confirmed actionable [Vs]. Merge reflects agent failure only 35.7% of the time [Vs]. Survival verdicts flip with tracking choices [V].
4. Derive bands from the benchmark distribution of weighted density (70/80/90th percentiles of code volume, Alves et al. 2010 [S]). Use human gold patches (SWE-bench) and the AIDev high-star subset as the reference populations.

## (e) Drop or deprioritize

- **BLE001 as tier A.** Demote a broad-but-handled catch to B (item 1). Developers suppress it on purpose (18.4% of Python suppressions [V]), and on real code ruff's exception rules flagged 69% of correct controls in 2612.02421 [V]. That paper targets hidden-test failures, not slop, so it is indicative only.
- **Raising the weight of textual duplication.** Keep `duplicated-block` at B, but it does not track AI slop: both versions of 2603.27130 find less textual duplication in AI code [V/Vs], and the Cursor DiD shows no change [V]. Invest in item 2 instead.
- **Mock density, test-to-code ratio, added/deleted ratio**: no outcome evidence, and the descriptive evidence conflicts [Vs]. Drop.
- **Flagging any assertion removal**: 14% base rate in both groups [Vs]. Drop; flag only total oracle loss.
- **Raw comment density** stays excluded. It is the strongest AI/human discriminator [V], which makes it an authorship signal, not a quality signal. Score only narration patterns (item 3).
- **Needless abstraction (single-implementation interfaces, Middle Man, Speculative Generality)**: no prevalence data for LLM code and no static-detector precision. The only numbers are LLM detectors on a toy repo (Speculative Generality recall 0.05 for GPT-4) [Vs, 2504.16027]. Keep in the agent rubric only.
- **Embedding-based clone detection**: needs a model and is not stdlib. Token overlap (item 2) captures most of the near-miss signal with known precision.
- **Python ruff `DOC*` rules**: preview-only [V]; do not select them.
- **Stylometric or perplexity signals**: still excluded (research-slop.md §2).

### Where the evidence contradicts or questions the current v1 design

1. **Tier A has no per-rule evidence.** No rule in `model.py` has published precision. BLE001 has counter-evidence (see above).
   - The closest support for tier A rules overall is 85.9% pooled precision for Pylint and ESLint findings in AI commits [V]. That means about 14% false positives, which would already put an analyser on probation under Google's 10% rule. It is also not per rule.
   - Label tiers as "assumed precision" until the per-rule audit in (d) is done.
2. **Bands.** There is no published basis for 2/5/10/20 weighted findings per KLOC. The main design spec is also inconsistent with itself (on branch `feat/phase4-slop-scanner`):
   - `docs/specs/2026-12-06-sekure-design.md` line 317 still says SonarQube debt-ratio cutoffs (5/10/20/50%);
   - the as-built note (line 327) uses 2/5/10/20.

   Derive the bands from benchmark percentiles ((d), step 4) and fix the spec text.
3. **Per-KLOC normalization is supported for comparing changes.** Agent differences vanish after churn normalization [V, 2601.20109]. Two caveats:
   - (a) Normalizing by size mechanically flatters large changes (2609.17598's churn-per-line favours Claude Code's 495-line PRs). In `--diff`, a single tier A finding in a 2,000-line diff disappears into an A grade. Report the absolute count of new tier A findings next to the density. `--ratchet` already gates on counts, which is right.
   - (b) Do not normalize the test-integrity findings (item 4). One emptied test is one too many.
4. **Complexity is measured differently in each language.** Python uses cyclomatic `C901` at 15 (ruff default 10); TS uses cognitive complexity at 15. The two per-language grades are not comparable (item 6).
5. **`duplicated-block` targets the kind of duplication AI code has less of** [V]. That is fine as a generic smell, but it is not evidence of AI slop, and it is not a substitute for item 2.
6. **The narration heuristic is the right target.** Narration dominates measured LLM artifacts [V]. The v1 token-overlap rule is untested; MDPI's pattern rule plus a ≥3-per-file threshold is the only variant with a measured precision (item 3).

## (f) References

Primary sources opened in this round (tag = who read it):

1. Huang, Jaisri, Shimizu, Chen, Nakashima, Rodríguez-Pérez. *More Code, Less Reuse.* MSR 2026. arXiv:2601.21276, DOI 10.1145/3793302.3793622 [V abstract, Vs body]
2. Mao, Zhao, Tang, Wang, Zhang. *A Large-Scale Comprehensive Measurement of AI-Generated Code in Real-World Repositories.* arXiv:2603.27130 (v1 Mar 2026, v3 Jul 2026) [V v3, Vs v1]
3. He, Miller, Agarwal, Kästner, Vasilescu. *Does AI-Assisted Coding Deliver?* arXiv:2511.04427v2 [V]
4. Liu, Widyasari, Zhao, Irsan, Chen, Lo. *Debt Behind the AI Boom.* arXiv:2603.28592v3 [V]
5. Cynthia, Muttakin, Roy. *Beyond Bug Fixes: Post-Merge Code Quality Issues in Agent-Generated PRs.* MSR 2026. arXiv:2601.20109 [V]
6. Kraishan. *Not All Agents Are Equal.* arXiv:2609.17598 [V]
7. Rahman, Begoug, Shihab. *Revisiting the Survival of Agent-Attributed Code: How Measurement Choices Decide the Verdict.* arXiv:2611.21784 [V]
8. *Analyzing Message-Code Inconsistency in AI Coding Agent-Authored Pull Requests.* MSR 2026. arXiv:2601.04886, DOI 10.1145/3793302.3793583 [V]
9. *How Do AI Coding Agents Contribute to Software Development? An Empirical Study of Agentic Pull Requests.* arXiv:2607.21832 [V partial]
10. *Can LLMs Refactor Their Own Smelly Code?* Appl. Sci. 16(15):7733, 2026. DOI 10.3390/app16157733 [V PDF text]
11. Huang, Zhou, Chen, Zheng. *Comment Traps.* FSE 2026. arXiv:2512.20334, DOI 10.1145/3797102 [V abstract]
12. Santa Molison et al. *Is LLM-Generated Code More Maintainable & Reliable than Human-Written Code?* ESEM 2025. arXiv:2508.00700 [V abstract]
13. Velasco et al. *How Propense Are LLMs at Producing Code Smells? (CodeSmellEval).* arXiv:2412.18989 [V abstract, Vs body]
14. Muñoz Barón, Wyrich, Wagner. *An Empirical Validation of Cognitive Complexity.* ESEM 2020. arXiv:2007.12520 [V abstract]
15. Spracklen et al. *We Have a Package for You!* USENIX Security 2025. arXiv:2406.10279 [V abstract]
16. Chen, Mo, He. *Green CI, Swallowed Errors.* AAAI-27 Agentic SE workshop (non-archival). arXiv:2612.02421 [V abstract, Vs tables]
17. Milanese et al. *Testing with Coding Agents: A Large-Scale Comparison of Agent-Supported and Human-Authored Pull Requests.* arXiv:2610.35297 [V abstract, Vs body]
18. *ImpossibleBench.* arXiv:2510.20270 [Vs]
19. Hora, Robbes. Mocking in agent test commits. MSR 2026. arXiv:2602.00409 [Vs]
20. Weak oracles in test patches. arXiv:2606.18168 [Vs]
21. Ehsani et al. Agent PR merge and rejection. MSR 2026 MC. arXiv:2601.15195 [Vs]
22. Rejected agentic PRs. arXiv:2605.22534 [Vs]; rejected fix PRs, arXiv:2606.13468 [Vs]
23. Java agent PRs and test coverage. ICSME 2026. arXiv:2607.18057 [Vs]
24. Zeng et al. *Deep just-in-time defect prediction: how far are we?* ISSTA 2021. DOI 10.1145/3460319.3464819 [Vs]
25. Kamei et al. *A large-scale empirical study of just-in-time quality assurance.* TSE 2013. DOI 10.1109/TSE.2012.70 [S]
26. Sajnani et al. *SourcererCC.* ICSE 2016. arXiv:1512.06448 [Vs]
27. Zhang, Wang, Wang, Chen, Zheng. *LLM Hallucinations in Practical Code Generation.* ISSTA 2025. arXiv:2409.20550 [Vs]
28. Static detection of imaginary API features. arXiv:2604.07755 [Vs]
29. Deprecated API usage by LLMs. ICSE 2025. arXiv:2406.09834 [Vs]
30. CloudAPIBench. arXiv:2407.09726 [Vs abstract]
31. LLM-based smell detection (Middle Man, Speculative Generality). EASE 2025. arXiv:2504.16027 [Vs]
32. Kang, Aw, Lo. *Detecting False Alarms from Automatic Static Analysis Tools: How Far are We?* ICSE 2022. arXiv:2202.05982 [Vs]
33. Sadowski et al. *Tricorder: Building a Program Analysis Ecosystem.* ICSE 2015. research.google.com/pubs/archive/43322.pdf [Vs, spot-checked]
34. Hu, Wang, Rubin, Pradel. Warning suppressions in Python and JS. FSE 2025. DOI 10.1145/3715729 [Vs, spot-checked]
35. Li, Zhang, Hassan. *AIDev: Studying AI Coding Agents on GitHub.* arXiv:2602.09185; hf `hao-li/AIDev` [Vs]
36. Characterizing SATD generated by AI coding agents. MSR 2026. DOI 10.1145/3793302.3793588 [S]
37. *Documentation Drift in AI-Generated Pull Requests.* arXiv:2610.27381 [S]
38. Alves, Ypma, Visser. *Deriving metric thresholds from benchmark data.* ICSM 2010. DOI 10.1109/ICSM.2010.5609747 [S]
39. Tools: ruff 0.17.6 (`ruff rule`, `--show-settings`, run locally) [V]; Biome `noExcessiveCognitiveComplexity` docs and rule list [V]; complexipy on PyPI [V]

Found in search but not opened: 2606.24429 (agent census; "SZZ ratio" proxy says agent commits precede human bug fixes *less* often), 2610.14629 (*Executable but Unfaithful*, mocks and assertions in agent tests), 2606.26300 (test-tampering taxonomy), 2609.12708 (CQBench).
