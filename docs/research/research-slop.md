# Slop score for AI-generated code: research findings

Date: 2026-12-06. Method: web search plus fetch of abstracts and HTML. Status tags: [V] = I read the primary source (abstract or body) this session; [S] = from search-engine summary only, not opened; [M] = from my own memory, unverified; [?] = conflicting or uncertain.

## 0. Headline design implications

1. Measure code quality, not authorship. Real-world AI-vs-human differences on code-level metrics are small [V: arXiv 2603.27130 abstract says "rather small instead of more pronounced"]. After normalizing by churn, per-agent issue-count differences largely disappear [V: arXiv 2601.20109]. The score should answer "how much avoidable low-value code is here per unit of code", and never "was this written by AI".
2. Volume is the strongest single predictor of degradation. Total LOC correlated with architectural smells at rho=0.94 (small sample, 20-ish systems) [V: arXiv 2605.02741]. A score must normalize by size, and also report absolute size/bloat as its own signal.
3. Most LLM issues are code smells, not bugs: 89.3% of 484,366 AI-introduced issues were smells [V: arXiv 2603.28592]. Smell-type signals are the right backbone.
4. AI duplication is semantic, not textual. Agents produce more Type-4 (semantic) clones and re-derive utilities instead of reusing them [S: arXiv 2601.21276 via search summary; abstract says agents "disregard code reuse"]. One study found AI code had LESS literal cross-file duplication (17.2% vs 24.5%) [S, via a GitHub issue citing arXiv 2603.27130, not verified in the paper]. Implication: jscpd (token-level clones) will under-detect AI duplication. Pair it with a "reinvented helper" check done by the agent reviewer.
5. Hand-written "slop linters" exist but none is validated against defects or maintenance outcomes (section 3.4). Our edge is a defensible, calibrated weighting.

## 1. Empirical studies of LLM-code quality and smells

### 1.1 Studies with findings I verified [V]

- **Investigating the Smells of LLM Generated Code.** Debalina Ghosh Paul, Hong Zhu, Ian Bayley. arXiv:2510.03029 (v1 Oct 2025, revised 2026). https://arxiv.org/abs/2510.03029
  Java, 4 LLMs vs professional reference solutions. Smells +63.34% on average (implementation smells +73.35%, design smells +21.42%). Worse for complex tasks and OO topics. Caveat: Java, benchmark-style tasks, not agents.
- **AI-Generated Smells: An Analysis of Code and Architecture in LLM- and Agent-Driven Development.** Yue Cai Zhu, Nikolaos Tsantalis, Peter C. Rigby. arXiv:2605.02741 (May 2026). https://arxiv.org/html/2605.02741v1
  Single-file tasks show procedural bloat (Long Method). Agent-built systems shift to architectural smells (God Class, high coupling, unstable dependencies). "Volume-Quality Inverse Law": TLoC vs code-level smells rho=0.53, structural smells rho=0.59, architectural smells rho=0.94. Functional correctness and detailed prompting do not mitigate it. They argue SonarQube issue counts mix lint noise (whitespace, missing docstrings) with real structural smells. Caveat: small sample of systems, Spearman on few points.
- **Debt Behind the AI Boom: A Large-Scale Empirical Study of AI-Generated Code in the Wild.** Yue Liu, Ratnadira Widyasari, Yanjie Zhao, Ivana Clairine Irsan, Junkai Chen, David Lo. arXiv:2603.28592 (v3 Oct 2026). https://arxiv.org/abs/2603.28592
  302.6k AI-authored commits, 6,299 repos, 5 assistants. 484,366 introduced issues; 89.3% code smells; 7.5-14.8% of each assistant's commits introduce at least one issue; 22.7% of introduced issues still exist at HEAD. Top rules (Table 3, [V]):
  - Python: broad exception handling 14.9%, unused argument 8.8%, undefined variable/reference 8.6%, access to protected member 7.1%, unused import 6.3%.
  - JS/TS: unused variables/parameters 13.6%, shadowed outer variable 8.9%, block-scoped variable misuse 5.6%, "no sequences" 4.5%, path traversal via path.join/resolve 4.2%.
  This is the best single source for ranking signals by frequency per language. Caveat: the tool is a general analyzer (appears Sonar-style; I did not confirm which), and AI attribution comes from commit markers.
- **Beyond Bug Fixes: Post-Merge Code Quality Issues in Agent-Generated Pull Requests.** Shamse Tasnim Cynthia, Al Muttakin, Banani Roy. arXiv:2601.20109 (Jan 2026). https://arxiv.org/abs/2601.20109
  1,210 merged agent bug-fix PRs, Python, SonarQube differential analysis. Code smells dominate (esp. critical/major). Differences between agents vanish after normalizing by churn. This supports per-KLOC / per-changed-line normalization.
- **A Large-Scale Comprehensive Measurement of AI-Generated Code in Real-World Repositories.** Tianhao Mao, Dongfang Zhao, Haixu Tang, Xiaofeng Wang, Hang Zhang. arXiv:2603.27130 (v3 Jul 2026). https://arxiv.org/abs/2603.27130
  Real-world code-level AI-vs-human differences are small; also covers duplication rate, commit size, post-commit stability. See caveat in section 0.
- **Does AI-Assisted Coding Deliver? A Difference-in-Differences Study of Cursor's Impact on Software Projects.** Hao He, Courtney Miller, Shyam Agarwal, Christian Kästner, Bogdan Vasilescu. arXiv:2511.04427 (v2 Nov 2025). https://arxiv.org/html/2511.04427v2 [author list from memory [M]; rest [S]]
  807 Cursor adopters vs 1,380 matched controls. Transient velocity gain; persistent increase in static-analysis warnings and code complexity, which in turn slows later velocity. Duplicate-line density effect insignificant. Observational; cannot exclude other AI tools in controls.
- **How Propense Are LLMs at Producing Code Smells? (CodeSmellEval).** Alejandro Velasco et al. arXiv:2412.18989 (Dec 2024). https://arxiv.org/abs/2412.18989
  Pylint-based "Propensity Smelly Score". CodeLlama and Mistral tend to produce simplifiable-condition and consider-merging-isinstance smells. Only 2 models; Python methods. The follow-up "A Causal Perspective on Measuring, Explaining and Mitigating Smells in LLM-Generated Code" arXiv:2511.15817 [S] says model size has limited effect, prompt and architecture matter.
- **Specification and Detection of LLM Code Smells / LLM Code Smells: A Taxonomy and Detection Approach.** Chenail-Larcher, Mahmoudi, Moha, Stiévenart, Avellaneda. arXiv:2512.18020 and arXiv:2605.22976. NOTE: this is about smells in code that INTEGRATES LLMs (e.g. missing timeouts, unvalidated outputs), NOT smells in LLM-written code. Useful only as a possible "LLM-integration hygiene" signal for repos that call LLM APIs. 73.5% of 692 projects affected; precision 91.3%, recall 71.8% [V from abstract].

### 1.2 Industry reports (vendor-interested; treat as directional)

- **AI Copilot Code Quality: 2025 Look Back at 12 Months of Data.** GitClear (Bill Harding et al.), Feb 2025. https://www.gitclear.com/ai_assistant_code_quality_2025_research [V for the 211M changed lines / 2020-2024 scope, "4x more code cloning", copy/paste exceeding moved code for first time].
  Details from secondary summaries [S]: moved (refactored) lines from ~25% (2021) to under 10% (2024); copy/pasted lines 8.3% to 12.3%; blocks of 5+ duplicated lines ~8x more common in 2024; 2-week churn up. Secondary sources disagree on the churn numbers [?]. GitClear's methodology is proprietary and not peer reviewed; the report does not attribute individual lines to AI.
- **State of AI vs Human Code Generation Report.** David Loker et al., CodeRabbit, 17 Dec 2025. https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report [V blog headings and limitations; numbers from search summary [S]].
  470 OSS PRs (320 AI-coauthored, 150 human). ~10.83 vs 6.45 issues per PR (1.7x). Logic/correctness +75%; readability 3.15x; formatting 2.66x; naming inconsistency ~1.87x; error-handling/exception-path gaps "nearly 2x"; security up to 2.74x; humans had 1.32x more testability issues. Limitation (stated by authors [V]): AI authorship inferred from signals, "human" PRs may include AI. Vendor study; classification by their own reviewer tool.
- **2025 DORA Report: State of AI-assisted Software Development.** Google Cloud DORA, Sept 2025. https://cloud.google.com/blog/products/ai-machine-learning/announcing-the-2025-dora-report [S]
  ~5,000 respondents; AI adoption ~90%; now associated with higher throughput but still with lower delivery stability (more change failures, rework). Survey-based. Useful as motivation only, not for signal weights.

### 1.3 Other relevant studies (not opened; [S] unless noted)

- More Code, Less Reuse (MSR 2026): Haoming Huang, Pongchai Jaisri, Shota Shimizu, Lingfeng Chen, Sota Nakashima, Gema Rodríguez-Pérez. arXiv:2601.21276, DOI 10.1145/3793302.3793622. https://arxiv.org/abs/2601.21276. Agent PRs have significantly more redundancy via embedding-based Type-4 clone detection (3,858 Python PRs; 0.2867 vs 0.1532 average max redundancy, from secondary summary [?]). Reviewers were not more negative.
- AIDev: Studying AI Coding Agents on GitHub (MSR 2026 mining challenge dataset): arXiv:2602.09185, DOI 10.1145/3793302.3797249. 932,791 agentic PRs, 5 agents.
- Not All Agents Are Equal: Code Quality and Post-Merge Maintenance Across Five Autonomous Coding Agents (arXiv:2609.17598): differences between agents exceed agent-vs-human differences on several measures [S].
- Is LLM-Generated Code More Maintainable & Reliable than Human-Written Code? (Santa Molison et al., arXiv:2508.00700): contradicts the "worse" narrative; fewer high-severity Sonar issues but more minor smells [S]. 2605.02741 argues Sonar counts are confounded by lint noise.
- Security and Quality in LLM-Generated Code: Multi-Language, Multi-Model (arXiv:2502.01853) [S]; Assessing Quality and Security of AI-Generated Code (arXiv:2508.14727, Java) [S].
- A Taxonomy of Inefficiencies in LLM-Generated Python Code (arXiv:2503.06327) [S].
- Beyond Passing Tests: systematic review of techniques to improve LLM-code quality (arXiv:2610.38977) [S]; quote relayed by search: LLMs "tend to produce code that is shorter yet more complicated" [S, unverified].
- Can LLMs Refactor Their Own Smelly Code? (MDPI Applied Sciences 2026, 16(15):7733). https://www.mdpi.com/2076-3417/16/15/7733 [S; fetch returned 403]. Proposes six "LLM Generation Artifact" smells: Narrative Comment (comment restates self-evident code), Docstring Hallucination (docstring contradicts code), Boilerplate Padding, Redundant Type Comment, Confident Fallback, Over-Protective Handler. Reports 30.0% of 5,700 BigCodeBench snippets contain at least one, and the default Pylint set does not flag them. This is the closest peer-reviewed taxonomy to what we want; I could not verify it directly. Verify before citing numbers.
- Comment Traps: How Defective Commented-Out Code Augments Defects in AI-Assisted Code Generation (arXiv:2512.20334) [S, not read]. Relevant to a commented-out-code signal.

### 1.4 Which smells are frequent vs which predict defects

Frequent in LLM code (evidence strength in brackets):
- Unused code: unused vars/args/imports are top-5 in both Python and JS/TS [V, 2603.28592].
- Broad exception handling: #1 Python rule, 14.9% [V, 2603.28592]. Over-protective handlers and confident fallbacks [S, MDPI]. Error-handling gaps ~2x [S, CodeRabbit] (note: a gap in handling and over-broad handling are opposite smells; both appear).
- Long methods and God classes/high coupling, scaling with volume [V, 2605.02741].
- Duplication/semantic redundancy and reduced reuse [V abstract 2601.21276 direction; numbers S; GitClear S].
- Readability/naming/formatting inconsistencies relative to local conventions [S, CodeRabbit; vendor].
- Hallucinated packages/APIs (section 2.4).

Correlation with defects/maintenance cost (general SE literature, mostly human code):
- Code smells vs defects: systematic reviews report positive but inconclusive association; no evidence smells directly cause defects; design-level smells (God Class, Shotgun Surgery) associate more consistently with fault- and change-proneness than method-level smells [S: Piotrowski & Madeyski 2020 SLR "Software defect prediction using bad code smells", https://madeyski.e-informatyka.pl/download/PiotrowskiMadeyski20LNDECT.pdf; MDPI Information 2018 SLR https://www.mdpi.com/2078-2489/9/11/273].
- Code Health (CodeScene) low-quality files had ~15x more defects and ~124% longer resolution time than healthy files across 39 proprietary codebases. Tornhill & Borg, "Code Red: The Business Impact of Code Quality", arXiv:2203.04374 (2022), https://arxiv.org/pdf/2203.04374 [S for numbers, headline repeated in several summaries]. Code Health is a proprietary composite metric; caution on causality.
- Cognitive Complexity correlates with comprehension time and subjective understandability (moderate): Muñoz Barón, Wyrich, Wagner, ESEM 2020, https://arxiv.org/pdf/2007.12520, DOI 10.1145/3382494.3410636 [S]. Meta-analysis of 427 snippets, ~24,000 evaluations. Evidence for readability, not directly for defects.
- Cyclomatic complexity vs LOC: Landman, Serebrenik, Bouwers, Vinju, JSEP 2016, DOI 10.1002/smr.1760, https://aserebre.win.tue.nl/Landman2015-ccsloc-jsep2015-preprint.pdf [S]: at method level CC is not strongly linearly correlated with SLOC, so they are not redundant; aggregation to file level inflates correlation. Implication: do not sum CC and LOC and treat both as independent evidence at file level.
- Comment-to-code ratio: weak, mixed evidence on defects (a large escape-testing study reports a small effect size, |0.147|, for comment ratio [S: arXiv:2604.26672]). Do NOT put raw comment density in the score as a defect predictor; use it only for redundancy-style comment detection (see 4.x signals).
- Maintainability: "Increasing, not Diminishing: Investigating the Returns of Highly Maintainable Code" (arXiv:2401.13407) [S, not read].

Gap: I found no study that ties specific LLM-generated smells (e.g. narrative comments, over-defensive checks) to defect rates or maintenance cost. Weights for those must be calibrated, not cited (see section 5).

## 2. Detecting AI-generated code and stylometric markers

- **An Empirical Study on Automatically Detecting AI-Generated Source Code: How Far Are We?** H. Suh, M. Tafreshipour, J. Li, A. Bhattiprolu, I. Ahmed. ICSE 2025, pp. 859-871, DOI 10.1109/ICSE55347.2025.00064; arXiv:2411.04299 (ID from a secondary citation [?]). [S]. Evaluates existing detectors; overall conclusion in the literature is that detection is hard and brittle.
- **Distinguishing LLM-generated from Human-written Code by Contrastive Learning (CodeGPTSensor).** arXiv:2411.04704. https://arxiv.org/pdf/2411.04704 [S]. Reports DetectGPT4Code (Yang et al. 2023) has low accuracy on their HMCorp set and that commercial/zero-shot detectors struggle.
- **Whodunit: Classifying Code as Human Authored or GPT-4 generated.** arXiv:2403.04013 (2024). [S]. XGBoost on 140 stylometry features, Python, CodeChef problems.
- **Is This You, LLM? Recognizing AI-written Programs with Multilingual Code.** arXiv:2412.14611. [S]. Transformer classifier, H-AIRosettaMP (121,247 snippets, 10 languages), ~84.1% average accuracy.
- **Detection of LLM-Paraphrased Code and Identification of the Responsible LLM Using Coding Style Features.** arXiv:2502.17749 (LPcodedec). [S]. 10-dim style vector; differences in naming consistency, structure, readability.
- **Detection of LLM-Generated Java Code Using Discretized Nested Bigrams.** arXiv:2502.15740. [S]. >96% accuracy on GPT-3.5/4 in-distribution.
- **AIGCodeSet** arXiv:2412.16594; **CoDet-M4** arXiv:2503.13733; **I Know Which LLM Wrote Your Code Last Summer** arXiv:2506.17323; **Code Fingerprints** arXiv:2603.04212; SemEval-2026 Task 13 stylometric system arXiv:2605.04157 (macro-F1 67.35) [all S].
- **Automatic Detection of LLM-Generated Code: Comparative Case Study...Function and Class Granularities.** arXiv:2409.01382. [S]. Comment-density features dominate classifiers, but the direction flips by granularity and model (fewer comments per function for the LLM in one setting, more at class level for another). Different versions of the paper make different claims [?]. So "AI over-comments" is NOT a settled finding; do not treat comment density as an AI marker.

Takeaways for us: (a) stylometric detectors are in-distribution and fragile across models and prompts, so they are unsuitable as score inputs; (b) the features they find useful (naming consistency, comment ratio, structure uniformity) are weak, model-dependent quality proxies; (c) practical "tells" used by linters (section 3.4) are artifacts like "rest of code unchanged" elisions and chat residue, which are model-agnostic and high-precision.

### 2.4 Hallucinated APIs and packages
- **We Have a Package for You! A Comprehensive Analysis of Package Hallucinations by Code Generating LLMs.** Joseph Spracklen et al. USENIX Security 2025; arXiv:2406.10279. https://arxiv.org/abs/2406.10279 [S]. 16 models, Python and JavaScript, 576,000 samples; hallucinated package rate averaged 5.2% (commercial) and 21.7% (open-source); 205,474 unique fake names. Newer-model re-evaluation: arXiv:2605.17062 ("The Range Shrinks, the Threat Remains") [S]. Directly measurable: import resolution against the manifest/lockfile and registry.
- **LLM Hallucinations in Practical Code Generation: Phenomena, Mechanism, and Mitigation.** Ziyao Zhang, Yanlin Wang, Chong Wang, Jiachi Chen, Zibin Zheng. ISSTA 2025; arXiv:2409.20550. https://arxiv.org/abs/2409.20550 [S]. Taxonomy: task-requirement conflicts, factual knowledge conflicts (library/API/background), project-context conflicts (environment, dependency, non-code resources). Static checks catch only part (undefined names, unresolved imports, wrong kwargs via type checker).
- **Beyond Functional Correctness: Exploring Hallucinations in LLM-Generated Code.** arXiv:2404.00971 [S]; categories include Dead Code and Repetition.

## 3. Existing tools and metrics usable as signals

### 3.1 Duplication
- **jscpd** [S: https://jscpd.dev/]. Token-based clone detection, many languages, threshold gate. Newer version claims dead-code mode (unused files/exports/imports for JS/TS/Python) [S, version-dependent; verify]. Detects Type-1/2 clones only. Per 2601.21276 and the cross-file finding, will under-detect AI semantic duplication.
- Pylint `duplicate-code` (R0801) for Python [S]. PMD CPD for Java (not needed).
- Embedding-based semantic clone detection (as used in arXiv:2601.21276) is not a deterministic scanner signal; leave to the agent review stage.

### 3.2 Dead code and unused
- **knip** (JS/TS): unused files, exports, dependencies; needs correct entry-point config or it gives false positives [S]. Accurate when configured; framework magic is a risk.
- **vulture** (Python): unused functions, classes, variables, unreachable code, confidence 60-100 with whitelist [S]. Dynamic features cause false positives; use `--min-confidence 80` for scoring.
- **ruff**: F401 unused import, F841 unused variable, F811 redefinition, ARG* unused arguments [F401/F841/F811 from S; ARG family from memory [M]].
- **Biome**: `noUnusedVariables` (correctness), `noUnusedImports` [M], `noExplicitAny` (suspicious) [S: https://biomejs.dev/linter/javascript/rules/].
- TypeScript compiler `noUnusedLocals`/`noUnusedParameters` as a cheap alternative [M].

### 3.3 Complexity and size
- **Cognitive Complexity** (SonarSource, G. Ann Campbell; whitepaper "Cognitive Complexity: A new way of measuring understandability", 2017, URL not verified [?]). Implementations: Biome `noExcessiveCognitiveComplexity` (default max 15 [M]); eslint-plugin-sonarjs `cognitive-complexity` (default 15 [M]); Python: `complexipy` or `cognitive_complexity` package [M]. Validated against comprehension time (ESEM 2020, section 1.4).
- **Cyclomatic complexity** (McCabe): ruff `C901` (mccabe; default max 10), `PLR0912` too-many-branches (default 12 [M]), `PLR0915` too-many-statements [M]; eslint core `complexity` [S]; `radon` for Python [M]. Landman et al. caution on CC vs LOC (section 1.4).
- Function length / nesting depth / parameter count: ruff `PLR0913` too-many-args [M]; eslint `max-lines-per-function`, `max-depth`, `max-params` [M]; Biome `noExcessiveLinesPerFunction` (nursery/newer [M], verify).
- File LOC and total LOC: tokei / cloc / scc (counting tools) [M].

### 3.4 Error handling, defensive code, comments, style
- **ruff**: `BLE001` blind-except, `S110` try-except-pass, `SIM105` suppressible-exception (use contextlib.suppress), `E722` bare-except [M], `TRY*` tryceratops family for exception style [M], `ERA001` commented-out-code (eradicate), `PLR*`/`C901` complexity [S: https://docs.astral.sh/ruff/rules/]. Pylint `W0718` broad-exception-caught, `W0702` bare-except (CodeSmellEval notes W0718 propensity) [S].
- **ESLint/typescript-eslint**: `no-empty` (empty catch blocks), `no-useless-catch`, `@typescript-eslint/no-explicit-any`, `no-unnecessary-condition` (flags always-truthy/falsy checks, i.e. over-defensive code under strict types), `@typescript-eslint/no-non-null-assertion`, `no-console`, `no-unused-vars`, `no-shadow` [all M except as noted; verify exact names]. Biome equivalents: `noUselessCatch` (complexity), `noExplicitAny`, `noConsole` [M], `noUselessTernary` [S].
- **Type-escape signals** (TS): count of `any`, `as unknown as`, `@ts-ignore`/`@ts-expect-error`, `!` non-null assertions. Python: `Any`, `# type: ignore`, `cast(`. Measurable with grep/AST; justification: "escaped types" is a listed slop category in stopslop [V], and `any` is top-severity in flamehaven's TS rules [V].
- **Comment redundancy**: no standard linter. Heuristics used by tools: comment tokens overlap with the next statement's identifiers (e.g. `# increment x` above `x += 1`) [V: sloppylint README]. Need our own deterministic matcher (token-overlap above a threshold).
- **Dependency existence**: `deptry` (Python unused/missing/transitive deps) [S, listed by slopforge], `depcheck`/knip dependencies (JS) [S].
- **Type checking as hallucination proxy**: `tsc --noEmit`, `pyright`/`mypy` unresolved import/attribute errors [M]. Raw error counts depend on project config; use only "unresolved import / undefined name" classes.
- **Security-adjacent** (optional, separate axis): ruff `S*` (bandit), semgrep, eslint-plugin-security [M]. CodeRabbit and 2603.28592 both show security issues; keep out of the slop score or put under a separate "risk" axis to avoid conflating.

### 3.5 Existing "slop" detectors and anti-slop linters (all GitHub, unreviewed by peers, authors self-reported claims)
- **flamehaven01/AI-SLOP-Detector** https://github.com/flamehaven01/ai-slop-detector [V README]. `pip install ai-slop-detector`. Python AST (39 rules incl. LDR logic density ratio, ICR inflation, DDC dependency, "purity"), JS/TS 8 rules via tree-sitter (`js_any_type` HIGH, `js_console_log`, `js_empty_arrow`, `js_double_equals`, `js_god_function` >50 lines or CC>10, `js_dead_code`, `js_callback_hell` depth >4, `js_var_usage`), plus Go and Rust. File score 0-100 higher = worse; bands <30 CLEAN, 30-50 SUSPICIOUS, 50-70 INFLATED_SIGNAL, >=70 CRITICAL_DEFICIT; project score weighted by file LOC; pattern penalty = sum of severity weights capped at 50 [V]. Deterministic. Good architectural precedent for score shape; its thresholds and weights are not empirically derived [V that docs do not cite studies; MATH_MODELS.md not read].
- **mgiovani/stopslop** https://github.com/mgiovani/stopslop [V README and rules.md header]. Rust, no LLM at scan time. 57 rules in 9 groups (artifact, structure, stdlib, rhetoric, verbosity, sourcing, format, provenance, design). Tier A (14 rules, mechanical artifacts, block CI), Tier B (judgment, warn), Tier C (thresholds "not yet scored against a labelled corpus", off). TS and Python code rules include elision comments ("rest unchanged"), AI attribution/chat-export residue in comments, swallowed errors, stubs, speculative abstraction, rebuilding stdlib. The explicit confidence-tier design (precision-first, off-by-default for unvalidated thresholds) is a strong pattern to copy.
- **rsionnach/sloppylint** https://github.com/rsionnach/sloppylint [V README excerpt]. Python. Four axes: Noise (debug prints, redundant comments), Lies (hallucinated imports, placeholder `pass`, mutable defaults), Soul (over-engineering, god functions, deep nesting, hedging comments), Structure (bare except, star imports, single-method classes). Points-based total "SLOPPY INDEX" (example 205 pts), not size-normalized.
- **mmartoccia/grain** https://github.com/mmartoccia/grain [S via search; README fetched, contents not examined]. Python rules include OBVIOUS_COMMENT, NAKED_EXCEPT, GENERIC_VARNAME, silent exception swallowing, docstring padding. Emits JSON work queue for agents.
- **dabit3/deslop** [S]: diff-scoped, 0-100 slop score, flags obvious comments, excessive try/catch, verbose variable names, defensive overkill.
- **skew202/antislop** [S]: placeholders (TODO/FIXME/HACK), deferrals ("for now"), hedging ("hopefully", "should work").
- **naz3eh/slopforge** [S]: orchestrates Knip, Biome/Prettier, jscpd, Ruff, Vulture, deptry into one report with tiered autofix, and warns that dead-code tools can be wrong with dynamic imports and framework magic.
- **peakoss/anti-slop** [S]: GitHub Action that closes low-quality PRs (about PR spam, not code metrics). **misbahsy/anti-ai-slop** [S]: mostly prose.
Observation: every one of these uses hand-picked weights and none validates against defect or maintenance data. A defensible score needs at least a small calibration study (section 5.4).

## 4. TypeScript vs Python idioms of slop

Evidence-backed (from 2603.28592 Table 3 [V]):
- Python top issues are exception handling and dynamic-typing problems: broad exception handling (#1), unused argument, undefined variable/reference, protected-member access, unused import.
- JS/TS top issues are scoping/declaration problems: unused variables/parameters, shadowed outer variable, block-scoped variable misuse, comma sequences, path traversal via path.join/resolve.
- Both: unused code is a top-5 category.

Plausible idioms from tool rule sets and practice (not empirically validated; mark as hypothesis):
- Python: `except Exception: pass` or `except Exception as e: print(e)`/return None [rules: BLE001, S110, E722, W0718; tools: sloppylint, grain]; mutable default args; star imports; `pass`/`...` stubs and `raise NotImplementedError` left in [sloppylint, flamehaven]; hallucinated or unused imports (F401, deptry); redundant `isinstance`/None checks on typed params; single-method classes and needless ABC/factory layers [sloppylint "single-method classes"; stopslop "speculative abstraction"]; docstrings that restate the signature [grain, MDPI Docstring Hallucination]; `print` debug leftovers (T201 in ruff [M]); commented-out code (ERA001); `# type: ignore` and `Any` spam; `typing.cast`.
- TypeScript/JS: `any`, `as any`, `as unknown as T`, `@ts-ignore`, `!` non-null assertions [flamehaven `js_any_type` HIGH]; empty `catch {}` or `catch (e) { console.log(e) }`; needless optional chaining and `?? default` on non-nullable types (typescript-eslint `no-unnecessary-condition` [M]); `console.log` leftovers; empty arrow handlers; `==` vs `===` and `var` [flamehaven]; callback/promise nesting depth; over-wrapped `try/catch` around single awaits; re-implemented lodash-style utilities; deep prop-drilling or one-component-per-trivial-div (UI-specific; separate from this score); duplicated types/interfaces; unused exports (knip).
- Cross-language: elision comments ("// ... rest of the code unchanged"), AI attribution comments, chat residue (stopslop SLOP001/SLOP004) [V]; TODO/placeholder stubs; narrative comments that restate code; mismatched docstrings.

Language-specific scanner limits: flamehaven's JS/TS regex fallback cannot measure god functions, dead code, or complexity without tree-sitter [V]; therefore require an AST parser (tree-sitter, or ts-morph/Biome for TS; `ast`/ruff for Python) rather than regex for any structural signal.

## 5. Weighting, normalization, thresholds

### 5.1 Normalization (defensible choices)
- Normalize counts by size, not file count: findings per KLOC (logical or source LOC, excluding blank and comment lines, generated files, vendored, lockfiles, snapshots, test fixtures). Evidence: agent-vs-agent issue differences vanish after normalizing by churn [V 2601.20109]; SonarQube's own technical-debt ratio is remediation cost divided by development-cost-per-line times LOC [V via search of docs.sonarsource.com; cost default 30 min/line].
- Use code-volume-weighted aggregation for complexity-type signals, not simple means: the SIG approach (Alves, Ypma, Visser, "Deriving metric thresholds from benchmark data", ICSM 2010, DOI 10.1109/ICSM.2010.5609747 [S for bibliographic details; the weighting steps are from my memory [M]: weight each function by LOC, pool across benchmark systems, take 70/80/90th percentile cutoffs to define low/moderate/high/very-high risk bands, and report a system's risk profile as % of code volume in each band]). Reason: per-method metrics are heavy-tailed; means mislead; sums inflate correlation with LOC at file level (Landman et al., arXiv:1503.08504 related [S]).
- Report PR/diff mode separately from repo mode: for diffs normalize by changed lines (as in 2601.20109, GitClear churn).
- Add a size-dampening term so a 200-line file with 2 findings is not scored the same as 20 KLOC with 2 findings; use a floor (for example max(LOC, 200)) to prevent tiny-file blowups [design suggestion, not from literature].

### 5.2 Transforms and caps
- Cap each signal's contribution (flamehaven caps pattern penalty at 50 [V]); use a saturating transform such as 1 - exp(-density/k) or percentile-rank against a benchmark corpus so one dominant signal cannot swamp the rest.
- Avoid double counting correlated signals (flamehaven explicitly dedups nested_complexity vs deep_nesting [V]). Group signals into dimensions and take max or capped sum within a dimension; Landman et al. also warn about CC/LOC collinearity.
- Distinguish tiers by precision, as stopslop does [V]: Tier A (near-zero false-positive artifacts) weighted heavily; Tier B judgment items weighted lightly; Tier C (unvalidated thresholds) excluded from the score and surfaced only to the reviewing agent.

### 5.3 Threshold anchors from the literature and tools
- SonarQube maintainability rating on technical-debt ratio: A <=5%, B 5-<10%, C 10-<20%, D 20-<50%, E >=50% [V via search of current Sonar docs, https://docs.sonarsource.com/sonarqube-cloud/digging-deeper/metric-definitions ; older 10.x docs state the same as 0-0.05, 0.06-0.1, 0.11-0.2, 0.21-0.5, 0.51-1]. Reuse these as the A-E letter mapping if we can express slop as a remediation-effort ratio (assign minutes per finding type). That gives an externally recognizable scale. Caveat: the 30-min/line and per-rule remediation estimates are Sonar's, not empirical.
- Cognitive complexity per function: Sonar default 15 [M]; Biome and eslint-plugin-sonarjs default 15 [M]; example Biome config uses 20 [S]. Cyclomatic: McCabe's classic 10; ruff `C901` default 10 [S that rule exists; default value from memory [M]].
- Flamehaven god-function: >50 lines or CC>10; nesting >4 [V]. Thresholds are the tool author's, not derived.
- Code Health bands (CodeScene): Healthy/Warning/Alert with 15x defect gap between ends [S]; thresholds proprietary.
- Slop score bands from flamehaven (<30/30-50/50-70/>=70) [V] are arbitrary; do not adopt without calibration.

### 5.4 Recommended calibration protocol (so the 0-100 is defensible)
1. Build a benchmark corpus: ~50-100 repos per language (mix of high-quality popular repos and AI-generated agent PR repos, possibly via AIDev [S] with sampling), compute each signal density, and set per-signal percentile-to-points curves (SIG-style benchmark ratings, Alves et al. [S]).
2. Validate against outcomes: (a) rank correlation of the score with human expert "slop" ratings on ~100 sampled files (inter-rater agreement via Cohen/Fleiss kappa); (b) post-hoc relation to churn/bug-fix density where repo history exists. Report AUC or Spearman. No published study offers these weights for LLM code, so this is the only way to claim defensibility.
3. Stability tests: determinism (same input same output), insensitivity to formatting (run formatter first), monotonicity (adding a finding never lowers the score), size invariance (concatenating a repo with itself should not change per-KLOC score).
4. Publish rule precision from a labelled sample per rule, as stopslop's tiering implies [V].
5. Keep the agent stage's judgments out of the 0-100 number, or report them as a separate, clearly labelled adjustment; otherwise reproducibility is lost.

## 6. Proposed signal list

Convention: Dim = scoring dimension. Dens = per KLOC (logical LOC, excluding tests unless noted). Tier A = high precision, B = judgment, C = off by default. Evidence: V verified, S search-summary, H = heuristic from existing slop-linter, none validated.

| # | Signal | Dim | Computed by (TS / Python) | Tier | Justification (evidence) |
|---|---|---|---|---|---|
| 1 | Swallowed/empty exception handlers (empty catch, `except: pass`, catch-and-log-only) | Error handling | Biome `noUselessCatch`/eslint `no-empty`, custom AST for catch-with-only-console / ruff `S110`,`BLE001`,`E722`, `SIM105` | A | #1 Python rule is broad exception handling at 14.9% [V 2603.28592]; error-path gaps ~2x [S CodeRabbit]; "Over-Protective Handler"/"Confident Fallback" [S MDPI] |
| 2 | Broad exception catches (`catch (e: any)`, `except Exception`) | Error handling | typescript-eslint/AST / ruff `BLE001`, pylint `W0718` | B | same as above; PSC for W0718 ~0.80 [S CodeSmellEval] |
| 3 | Unused imports/variables/args/params | Dead code | Biome `noUnused*` or `tsc noUnusedLocals`/ruff `F401,F841,ARG` | A | Top-5 in both languages [V 2603.28592] |
| 4 | Unused exports/files/dependencies | Dead code | knip / vulture (confidence>=80), deptry | B | "Dead Code" hallucination category [S 2404.00971]; tools' false-positive risk noted [S slopforge, knip docs] |
| 5 | Unreachable code / empty stubs (`pass`, `...`, empty arrow, `NotImplementedError`, TODO-only bodies) | Dead code / placeholders | AST + Biome / ruff `PIE790`,`F`, custom | A | Placeholders/stubs in all slop linters [V flamehaven, stopslop, sloppylint]; no outcome study [H] |
| 6 | Elision and chat residue comments ("rest unchanged", "as an AI", attribution, "Here's the updated") | Artifacts | custom regex on comment tokens (borrow stopslop SLOP001/004) | A | Mechanical, model-agnostic, zero legitimate reading [V stopslop tier-A definition] |
| 7 | Narrative/redundant comments (comment restates next line) and docstring-restates-signature | Comments | custom token-overlap on comment+next-statement (no off-the-shelf tool) | B | Narrative Comment smell [S MDPI]; OBVIOUS_COMMENT [S grain]; comment-density as defect predictor is weak so score only the redundant comments, not density [S 2604.26672] |
| 8 | Commented-out code | Comments | ruff `ERA001`; ESLint comment-parse custom | B | Defective commented-out code affects AI code gen [S arXiv:2512.20334] (unread) |
| 9 | Long functions / deep nesting / too many params | Structure | Biome/eslint `max-lines-per-function`,`max-depth`,`max-params` or tree-sitter / ruff `PLR0913,PLR0915` | B | Long Method dominant in AI code [V 2605.02741]; thresholds from SIG-style percentiles [S] |
| 10 | Cognitive complexity (volume-weighted share of functions above threshold) | Structure | Biome `noExcessiveCognitiveComplexity` or sonarjs / `complexipy` | A for scoring | Validated vs understandability [S ESEM 2020]; Cursor study shows complexity rise slows velocity [S 2511.04427] |
| 11 | God class / file size / fan-out coupling (LOC per file, imports per file, methods per class) | Architecture | tree-sitter + `madge` (cycles, TS) [M] / `pydeps`/`import-linter` [M] | B | Architectural smells track volume rho=0.94 [V 2605.02741]; Code Health [S] |
| 12 | Total code volume and growth (LOC added per change; total LOC) as a context term, not a penalty | Volume | tokei/scc | context | Volume-Quality Inverse Law [V 2605.02741]; Cursor study +lines [S] |
| 13 | Textual duplication (clone % and clone count) | Redundancy | jscpd (min tokens ~50-70 [M]) | A | GitClear 4x clones [V headline], but AI duplication partly semantic [S] so limited recall |
| 14 | Semantic duplication / reinvented helper (similar function bodies via normalized AST hash or embeddings) | Redundancy | AST-normalized hashing deterministic option (custom); embedding option goes to agent review | C (agent) | 1.87x redundancy, Type-4 clones [S 2601.21276]; cross-file literal duplication LOWER in AI code [S 2603.27130 via secondary] |
| 15 | Hallucinated/unresolvable imports and undefined names | Correctness | `tsc` TS2307/TS2304 or knip unlisted; ruff `F821`, `pyright` reportMissingImports; registry existence check (npm/PyPI HEAD) | A | 5.2%/21.7% package hallucination [S Spracklen]; undefined variable #3 Python rule [V 2603.28592] |
| 16 | Type escapes (`any`, `as any`, `as unknown as`, `@ts-ignore`, `!`; Python `Any`, `# type: ignore`, `cast`) | Typing | Biome `noExplicitAny` / AST; ruff `PGH003` [M], mypy `--warn-unused-ignores` [M] | B | `js_any_type` HIGH in flamehaven [V]; "escaped types" in stopslop `structure` [V]; dynamic typing issues top in Python [V] |
| 17 | Leftover debug output (console.log, print) | Noise | Biome `noConsole`/eslint `no-console` / ruff `T201` | A | Noise axis [V sloppylint, flamehaven] (low severity) |
| 18 | Scoping smells: shadowed vars, `var`, loose equality | Style/Correctness (TS) | Biome / eslint `no-shadow`,`eqeqeq`,`no-var` | B | Shadowed outer variable #2 and block-scoped misuse #3 in JS/TS [V 2603.28592] |
| 19 | Python-specific footguns: mutable default args, star imports, global statement, protected-member access | Correctness (Py) | ruff `B006`, `F403`, `PLW0603`, `SLF001` | B | Protected-member access #4 Python [V]; mutable default and star import marked Critical/High in flamehaven [V] |
| 20 | Over-abstraction: single-method classes, trivial wrapper functions, one-implementation interfaces/ABCs, factory/manager classes with no variation | Design | custom AST heuristics | C | Speculative abstraction [V stopslop group]; single-method classes [V sloppylint]; no outcome evidence, so keep to reviewer or tier C |
| 21 | Naming inconsistency within a file/repo (camel vs snake mix, generic names `data`, `result`, `temp`, `handle*`) | Naming | custom + ruff `N8*` pep8-naming / eslint `naming-convention` | B | Naming inconsistency ~1.87x [S CodeRabbit]; LPcodedec naming-consistency differences [S 2502.17749]; GENERIC_VARNAME [S grain] |
| 22 | Style/format drift relative to repo config (formatter diff) | Format | prettier/biome format --check; ruff format --check | C | Formatting issues 2.66x [S CodeRabbit] but trivially auto-fixable; low weight, mostly gate |
| 23 | Defensive-code density: null/undefined/type guards on values already typed non-nullable; redundant re-validation | Defensiveness | typescript-eslint `no-unnecessary-condition` (needs type info); pyright `reportUnnecessaryComparison`/`reportUnnecessaryIsInstance` | B | Over-protective patterns [S MDPI]; deslop "defensive overkill" [S]. Requires type info; not available in loose projects |
| 24 | Security patterns (path traversal, SQL string concat, secrets) | Risk axis (separate) | semgrep / ruff `S` / eslint-plugin-security | separate | Path traversal in JS top-5 [V]; security 2.74x [S CodeRabbit]. Keep as separate axis to avoid mixing with maintainability |
| 25 | Test-to-code signal (assertion-free tests, mock-only tests) | Tests | custom; coverage tools | C | CodeRabbit reports humans had MORE testability issues [S]; no strong evidence for AI test slop; skip v1 |

Excluded on purpose: raw comment-to-code ratio, raw LOC as a penalty, stylometric AI-likelihood, perplexity-based detectors. Reasons in sections 1.4 and 2.

Suggested scoring skeleton (illustrative only; weights require calibration per 5.4):
- Per signal s: density d_s = findings / max(KLOC, 0.2); points p_s = 100 * (1 - exp(-d_s / k_s)), k_s set at the benchmark 75th percentile (so a typical-bad repo scores ~63 on that signal).
- Dimension score = max-weighted combination: D = 1 - prod(1 - w_s * p_s/100) within a dimension (dedup correlated signals), or capped sum.
- Slop score = 100 * weighted mean over dimensions, with Tier A weights ~2-3x Tier B; Tier C excluded and passed to the agent reviewer along with the top-N hotspots (file, line, signal).
- Report: overall 0-100 (higher worse), per-dimension breakdown, top hotspots by contribution, confidence/coverage flag listing which tools ran (a signal that could not run must show "not measured" rather than 0; flamehaven does this with `not_measured` [V]).
- Optional letter bands mapped to Sonar-style debt-ratio cutoffs (5/10/20/50%) if minutes-per-finding are assigned [S docs].

## 7. Unverified or conflicting items (summary)
- GitClear churn figures differ across secondary sources [?]; "4x clones" vs "8x blocks of 5+ lines" are from different framings; read the PDF before quoting.
- CodeRabbit multipliers read from search summary and blog headings; numbers beyond the 1.7x/ per-category headline were not verified in the PDF; vendor study.
- 2601.21276 numbers (1.87x, 0.2867 vs 0.1532) are from a secondary summary [?].
- The "AI has lower cross-file duplication (17.2% vs 24.5%)" claim comes via a GitHub issue citing 2603.27130; not confirmed in the paper [?].
- arXiv:2411.04299 as ID for Suh et al. ICSE 2025 is from a secondary citation [?].
- Tool defaults (cognitive complexity 15, C901 10, PLR0912 12, Biome rule names beyond those in cited docs) are from memory [M]; check against current docs before encoding.
- jscpd dead-code mode and version claims come from the jscpd site summary [S].
- The ESEM 2020, Landman 2016, Tornhill/Borg 2022, Spracklen 2025, and Alves 2010 details come from search summaries; bibliographic data is consistent across results but I did not open the papers.
- MDPI "LLM Generation Artifact" paper could not be fetched (HTTP 403); its taxonomy and 30% figure are from a search summary.
- No study found that quantifies defect or maintenance cost for LLM-specific smells like narrative comments or over-defensive checks. Weights for those are an open calibration problem.
- Dates: arXiv IDs 26xx.* are 2026 preprints and may have been revised; confirm versions.

## 8. Reference list (title, authors, year, URL)

1. Investigating The Smells of LLM Generated Code. Paul, Zhu, Bayley. 2025/2026. https://arxiv.org/abs/2510.03029
2. AI-Generated Smells: An Analysis of Code and Architecture in LLM- and Agent-Driven Development. Zhu, Tsantalis, Rigby. 2026. https://arxiv.org/html/2605.02741v1
3. Debt Behind the AI Boom. Liu, Widyasari, Zhao, Irsan, Chen, Lo. 2026. https://arxiv.org/abs/2603.28592
4. Beyond Bug Fixes: Post-Merge Code Quality Issues in Agent-Generated PRs. Cynthia, Muttakin, Roy. 2026. https://arxiv.org/abs/2601.20109
5. A Large-Scale Comprehensive Measurement of AI-Generated Code in Real-World Repositories. Mao, Zhao, Tang, Wang, Zhang. 2026. https://arxiv.org/abs/2603.27130
6. Does AI-Assisted Coding Deliver? (Cursor DiD). He et al. 2025. https://arxiv.org/html/2511.04427v2
7. How Propense Are LLMs at Producing Code Smells? Velasco, Rodriguez-Cardenas, Alif, Palacio, Poshyvanyk. 2024/2025. https://arxiv.org/abs/2412.18989
8. A Causal Perspective on Measuring, Explaining and Mitigating Smells in LLM-Generated Code. 2025. https://arxiv.org/html/2511.15817
9. LLM Code Smells: A Taxonomy and Detection Approach. Chenail-Larcher et al. 2026. https://arxiv.org/html/2605.22976v1 (earlier version: arXiv:2512.18020)
10. More Code, Less Reuse. Huang et al. MSR 2026. https://arxiv.org/abs/2601.21276
11. AIDev: Studying AI Coding Agents on GitHub. MSR 2026. https://doi.org/10.1145/3793302.3797249 ; arXiv:2602.09185
12. How AI Coding Agents Modify Code. 2026. https://arxiv.org/html/2601.17581
13. Not All Agents Are Equal. 2026. https://arxiv.org/pdf/2609.17598
14. Is LLM-Generated Code More Maintainable & Reliable than Human-Written Code? Santa Molison et al. 2025. https://arxiv.org/pdf/2508.00700
15. Security and Quality in LLM-Generated Code. 2025. https://arxiv.org/html/2502.01853v2
16. Can LLMs Refactor Their Own Smelly Code? MDPI Appl. Sci. 16(15):7733, 2026. https://www.mdpi.com/2076-3417/16/15/7733
17. A Taxonomy of Inefficiencies in LLM-Generated Python Code. 2025. https://arxiv.org/pdf/2503.06327
18. Comment Traps. 2025. https://arxiv.org/pdf/2512.20334
19. AI Copilot Code Quality: 2025 Look Back at 12 Months of Data. GitClear. 2025. https://www.gitclear.com/ai_assistant_code_quality_2025_research
20. State of AI vs Human Code Generation Report. CodeRabbit (Loker). 2025. https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report
21. 2025 DORA Report: State of AI-assisted Software Development. Google Cloud. 2025. https://cloud.google.com/blog/products/ai-machine-learning/announcing-the-2025-dora-report
22. We Have a Package for You! Spracklen et al. USENIX Security 2025. https://arxiv.org/abs/2406.10279
23. LLM Hallucinations in Practical Code Generation. Zhang, Wang, Wang, Chen, Zheng. ISSTA 2025. https://arxiv.org/abs/2409.20550
24. Beyond Functional Correctness: Exploring Hallucinations in LLM-Generated Code. 2024. https://arxiv.org/pdf/2404.00971
25. An Empirical Study on Automatically Detecting AI-Generated Source Code: How Far Are We? Suh et al. ICSE 2025. https://doi.org/10.1109/ICSE55347.2025.00064
26. Distinguishing LLM-generated from Human-written Code by Contrastive Learning. 2024. https://arxiv.org/pdf/2411.04704
27. Whodunit. 2024. https://arxiv.org/pdf/2403.04013
28. Is This You, LLM? 2024. https://arxiv.org/pdf/2412.14611
29. Detection of LLM-Paraphrased Code and Identification of the Responsible LLM Using Coding Style Features. 2025. https://arxiv.org/html/2502.17749
30. Detection of LLM-Generated Java Code Using Discretized Nested Bigrams. 2025. https://arxiv.org/pdf/2502.15740
31. Automatic Detection of LLM-Generated Code: Function and Class Granularities. 2024. https://arxiv.org/html/2409.01382
32. AIGCodeSet https://arxiv.org/pdf/2412.16594 ; CoDet-M4 https://arxiv.org/pdf/2503.13733 ; Code Fingerprints https://arxiv.org/pdf/2603.04212 ; I Know Which LLM Wrote Your Code Last Summer https://arxiv.org/pdf/2506.17323
33. Code Red: The Business Impact of Code Quality. Tornhill, Borg. 2022. https://arxiv.org/pdf/2203.04374
34. An Empirical Validation of Cognitive Complexity as a Measure of Source Code Understandability. Muñoz Barón, Wyrich, Wagner. ESEM 2020. https://arxiv.org/pdf/2007.12520
35. Empirical analysis of the relationship between CC and SLOC. Landman, Serebrenik, Bouwers, Vinju. JSEP 2016. https://aserebre.win.tue.nl/Landman2015-ccsloc-jsep2015-preprint.pdf
36. Deriving metric thresholds from benchmark data. Alves, Ypma, Visser. ICSM 2010. https://doi.org/10.1109/ICSM.2010.5609747
37. Software defect prediction using bad code smells: SLR. Piotrowski, Madeyski. 2020. https://madeyski.e-informatyka.pl/download/PiotrowskiMadeyski20LNDECT.pdf
38. The Impact of Code Smells on Software Bugs: SLR. MDPI Information 2018. https://www.mdpi.com/2078-2489/9/11/273
39. Increasing, not Diminishing: Investigating the Returns of Highly Maintainable Code. 2024. https://arxiv.org/pdf/2401.13407
40. SonarQube metric definitions (maintainability rating, technical debt ratio). https://docs.sonarsource.com/sonarqube-cloud/digging-deeper/metric-definitions
41. Ruff rules. https://docs.astral.sh/ruff/rules/ ; Biome rules. https://biomejs.dev/linter/javascript/rules/ ; jscpd. https://jscpd.dev/
42. Slop linters: https://github.com/flamehaven01/ai-slop-detector ; https://github.com/mgiovani/stopslop ; https://github.com/rsionnach/sloppylint ; https://github.com/mmartoccia/grain ; https://github.com/dabit3/deslop ; https://github.com/skew202/antislop ; https://github.com/naz3eh/slopforge
