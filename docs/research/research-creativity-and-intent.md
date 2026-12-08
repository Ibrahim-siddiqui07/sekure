# Research: creativity, mode collapse and vague prompts

Date: 2026-12-08. Question: how can Sekure make the agent produce less generic work, and good results from weak prompts, using only prompting and harness steps? Claude Code does not let us set sampling parameters.

Evidence tags: **[PR]** peer-reviewed, **[Pre]** preprint, **[TR]** vendor technical report, **[V]** vendor guidance with no published numbers. "Unclear" means we could not confirm it from a primary source.

## (a) Top findings, ranked

**1. Homogeneity is real, measured, and holds across models, including for UI.**
- RLHF reduces output diversity compared with SFT, across several measures ([Kirk et al., ICLR 2024](https://arxiv.org/abs/2310.06452)) [PR].
- Different models converge on the same ideas, not just one model repeating itself. LLM judges and reward models also fail to reward diverse answers ([Jiang et al., "Artificial Hivemind", NeurIPS 2025 D&B best paper](https://arxiv.org/abs/2510.22954)) [PR].
- Larger models in a family are often *less* diverse ([NoveltyBench](https://arxiv.org/abs/2504.05228)) [Pre].
- Scaled-up idea generation saturates: of 4,000 seed ideas, only 200 (5%) were non-duplicates ([Si et al., ICLR 2025](https://arxiv.org/abs/2409.04109)) [PR].
- With up to five AI ideas, stories were 8.1% more novel. With one AI idea, stories were 10.7% more similar to each other than in the no-AI group, by embedding similarity ([Doshi & Hauser, Science Advances 2024](https://www.science.org/doi/10.1126/sciadv.adn5290), numbers from the [press release](https://www.eurekalert.org/news-releases/1050888)) [PR].
- **UI specifically:**
  - On [Design Creativity Bench](https://arxiv.org/abs/2610.11539) [Pre; hosted by a UI-tool vendor; no diversity prompting tried], model-vs-model originality (higher = more distinct) was 0.592 against 0.764 for human-vs-model. Creative range was 0.581 against 0.902 for humans. Yet every model met over 90% of the brief's acceptance criteria. The models are correct but repetitive.
  - [Design Theater](https://arxiv.org/abs/2607.22928) [PR, AIES per arXiv listing] found five generative-UI tools converging in visual appearance and layout. Over 25% of their stated design rationales were never implemented.

**2. The cause is partly in the data, which explains why "on-distribution" looks generic.**
- Human annotators prefer the more typical text. On HelpSteer the typicality weight was estimated at α≈0.57–0.65, p<10⁻¹⁴. RLHF then sharpens the model towards the mode ([Zhang et al., Verbalized Sampling, ICML 2026](https://arxiv.org/abs/2510.01171)) [PR].
- Anthropic calls the same effect "distributional convergence" in frontend design ([Anthropic, Nov 2025](https://claude.com/resources/articles/improving-frontend-design-through-skills)) [V].

**3. Asking for a *distribution* restores diversity through prompting alone (Verbalized Sampling, VS).**
- In creative writing, diversity rose 1.6–2.1× over direct prompting.
- Human-rated diversity rose 25.7%.
- VS recovers 66.8% of the base model's diversity.
- Quality stays comparable, and stronger models gain more ([paper](https://arxiv.org/abs/2510.01171)) [PR]. Details are in (b).

**4. Anthropic's own guidance matches this, and rules out the temperature route.** Source: [Prompting Claude Sonnet 5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5) [V].
- On Sonnet 5, setting `temperature`, `top_p` or `top_k` returns a 400 error. This claim is scoped to Sonnet 5.
- Generic bans ("don't use that colour", "make it clean") "shift the model to a different fixed palette rather than producing variety".
- Two things "work reliably": a concrete spec, or proposing 4 distinct visual directions (bg hex, accent hex, typeface, a one-line rationale) and letting the user pick. The doc calls the second "the recommended way to produce meaningfully different design directions across runs".
- Anthropic's blog admits that even after bans, Claude converges on the next default (Space Grotesk).

**5. Underspecification is the real damage, and a full brief given up front beats drip-feeding.**
- Requirements spread over several turns cost 39% on average across 15 models. Giving the same content in one turn kept 95.1% of performance ([Laban et al., ICLR 2026](https://arxiv.org/abs/2505.06120)) [PR].
- Prompt expansion works in image generation:
  - DALL·E 3 "upsamples" short user prompts with GPT-4 ([Betker et al.](https://cdn.openai.com/papers/dall-e-3.pdf)) [TR].
  - Expanded prompts gave images that humans rated more aesthetic *and* more diverse ([Datta et al.](https://arxiv.org/abs/2312.16720)) [Pre].
- Current Claude models follow prompts literally and "do not infer requests you didn't make" ([Anthropic](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-sonnet-5)) [V]. A vague prompt therefore gets a literal, average result.

**6. Clarifying questions pay off only when they are targeted and triggered by evidence.**
- ClarifyGPT asks only when sampled solutions disagree. It raised GPT-4 pass@1 on MBPP-sanitized from 70.96% to 80.80% in a human study, and from 68.02% to 75.75% averaged over four benchmarks. The authors call GPT-Engineer's always-ask approach detrimental ([Mu et al., FSE 2024](https://arxiv.org/abs/2310.10996)) [PR].
- Interaction improves underspecified SWE tasks by up to 74%. But models "struggle to distinguish between well-specified and underspecified instructions" ([Ambig-SWE, ICLR 2026](https://arxiv.org/abs/2502.13069)) [PR].
- A separate detection step reached a 69.40% resolve rate on that set and "closed the gap" with fully specified tasks ([Edwards & Schuster, EMNLP 2026](https://arxiv.org/abs/2603.26233)) [PR].
- Single-turn preference labels penalise clarifying questions, which is why models under-ask ([Zhang et al., ICLR 2025](https://arxiv.org/abs/2410.13788)) [PR].

**7. Thinking helps for structured enumeration, not as blanket long reasoning.**
- CoT gives large gains mainly on math and symbolic tasks ([Sprague et al., ICLR 2025](https://arxiv.org/abs/2409.12183)) [PR].
- CoT can hurt: on tasks where verbal thinking also hurts humans, o1-preview scored up to 36.3% lower than GPT-4o zero-shot ([Liu et al., ICML 2025](https://proceedings.mlr.press/v267/liu25t.html)) [PR].
- Claude models showed inverse scaling with reasoning length on distractor tasks ([Gema et al., TMLR 2025](https://arxiv.org/abs/2507.14417)) [PR].
- For ideation, though, step-by-step prompting gave GPT-4 its most diverse idea pool: mean cosine similarity (lower = more diverse) 0.255 against 0.243 for human groups ([Meincke, Mollick & Terwiesch](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4708466)) [Pre; plain-prompt baseline unclear]. VS-CoT also had the best diversity–quality trade-off in the VS paper.

**8. Refinement needs an external signal, and diversity only counts among good outputs.**
- Self-Refine reports about 20% absolute gains on average ([Madaan et al.](https://arxiv.org/abs/2303.17651)) [Pre; venue not confirmed here].
- But intrinsic self-correction on reasoning, with no outside feedback, fails and can degrade results ([Huang et al., ICLR 2024](https://arxiv.org/abs/2310.01798)) [PR].
- Measured among outputs that pass a quality bar, preference-tuned models are *more* diverse than base models ([Shypula et al., COLM 2025](https://arxiv.org/abs/2504.12522)) [PR].
- Temperature is a weak lever: it correlates weakly with novelty and moderately with incoherence ([Peeperkorn et al., ICCC 2024](https://arxiv.org/abs/2405.00492)) [PR].

## (b) Verbalized Sampling in detail

- **Identity.** "Verbalized Sampling: How to Mitigate Mode Collapse and Unlock LLM Diversity".
  - Authors: Zhang, Yu, Chong, Sicilia, Tomz, Manning and Shi (CHATS-lab).
  - arXiv [2510.01171](https://arxiv.org/abs/2510.01171), v4 of July 2026; an [ICML 2026 poster](https://icml.cc/virtual/2026/poster/60489).
  - It was also [submitted to ICLR 2026](https://openreview.net/forum?id=9jQkmGunGo); the outcome is unclear.
  - This is the commonly cited "make the model pick uncommon options" library: [github.com/CHATS-lab/verbalized-sampling](https://github.com/CHATS-lab/verbalized-sampling). (The arXiv comment misspells it as "verbalize-sampling".)
- **Licences.** The code is Apache-2.0 (`pip install verbalized-sampling`). The paper is CC BY-NC-ND 4.0, so paraphrase its prompts rather than copying them.
- **Mechanism.**
  - Asking for one answer returns the mode of a sharpened distribution.
  - Asking for several answers *with their probabilities* makes the model describe a distribution, which sits closer to its pre-training one. On one task, the KL divergence to a pre-training proxy was 0.12.
  - Asking for items below a probability threshold pushes sampling into the tails.
- **Template shape** (paraphrased):
  - A system or user instruction asks for k=5 responses.
  - Each response is wrapped in a tag holding the text and a numeric probability.
  - The instruction says to sample from the tails, with each probability under about 0.10.
  - The task follows. "Five more" continues the set in the same chat.
  - The README says the system-prompt form works better.
- **Variants.**
  - **VS-Standard:** a single call.
  - **VS-CoT:** reason first, then list the responses with probabilities. It gave the best diversity–quality Pareto front.
  - **VS-Multi:** "five more" over several turns. On larger models, VS-CoT and VS-Multi even raised quality.
- **Results** (beyond finding 3).
  - Human ratings on a 1–4 scale, Direct vs VS: poems 1.90 → 2.39, stories 2.74 → 3.06, jokes 1.83 → 3.01.
  - Synthetic math training data: downstream accuracy 30.6 (direct) vs 36.1–37.5 (VS).
  - Models tested included Claude 3.7 Sonnet and Claude 4 Sonnet.
- **Caveats.**
  - Quality drops when k is too large, and small models pay a quality cost.
  - The threshold-tuning result is shown on Gemini-2.5-Flash only.
  - All evidence comes from writing, dialogue, QA and synthetic data, **not UI**.
  - The verbalised probabilities are best treated as a typicality *ranking*, not calibrated numbers.
  - An independent use (a simulator-collapse study, [arXiv 2608.12253](https://arxiv.org/html/2608.12253v2), EMNLP 2026) found that VS slows collapse but does not stop it.
- **Hype gap.** The README claims "2–3×". The paper says 1.6–2.1×.

## (c) Adoption proposals for Sekure

None of these proposals adds always-on tokens. All of them are on-demand skill steps.

**P1. A "directions" step in UI-3 brief and polish modes.**
- **Where:** `library/ui/references/directions.md`, called from `library/ui/SKILL.md`.
- **Always-on cost:** 0. The step costs roughly 500–900 tokens per run, on demand (an estimate).
- **Steps:**
  1. **Ground in the subject.** Name the product, audience and primary job. Look for existing brand assets and tokens in the repo first. (This follows frontend-design's grounding step.)
  2. **Generate 5 directions, VS-CoT style.** Each direction gives a background and accent colour, a type pairing, a layout idea, one signature detail, a one-line rationale and a stated probability of being the typical answer.
  3. **Drop typical directions.** Drop any direction that matches a maintained list of current defaults, kept as data and dated. Seed the list from frontend-design's five clusters: cream with terracotta, dark with acid green, broadsheet hairlines, the SaaS card kit and template chrome.
  4. **Choose:**
     - **Interactive runs:** show 3–4 surviving directions and stop for the user's pick. (Anthropic's Sonnet 5 guide, unslop and frontend-design all do this.)
     - **Autonomous runs:** filter the directions by brief fit, then take the lowest-probability survivor.
  5. **Polish mode:** constrain the directions to the existing real brand. (This is unslop's "light slop" rule.)
  6. **Record** the chosen and rejected directions in the run directory. Later runs avoid repeats (finding 1).
- **Evidence:** findings 2–4 and 7.
- **Caveat:** whether VS-style probabilities help *UI* on current Claude models is untested. Evaluate it under (e).

**P2. A brief-expansion step: turn a vague request into an explicit brief with listed assumptions.**
- **Where:** UI brief mode first, then the `build` skill's understand step, then the spec's planned Phase 5 "prompt nudge" (`docs/specs/2026-12-06-sekure-design.md`, which already requires a held-out eval).
- **Always-on cost:** 0 as a skill step. As a hook line it would be a per-prompt UserPromptSubmit cost (about 30–40 tokens by chars/4), outside the always-on table, firing only on a routed match.
- **Contents of the brief:**
  - goal, audience and subject
  - a content inventory
  - constraints retrieved from the repo: stack, existing tokens and components, brand assets
  - **checkable acceptance criteria**, which map onto the gates and close the rationale gap Design Theater found
  - a numbered **Assumptions** list the user can veto
- **Show it in one turn.** Then proceed: in interactive mode after a short pause for vetoes, in autonomous mode straight away.
- **Evidence:** finding 5.

**P3. A one-question rule with a structural trigger.**
- **The rule:** ask at most one question, and only when both conditions hold:
  - the P1 directions or P2 assumptions split on a dimension the brief leaves open (subject, audience or brand);
  - repo context cannot settle it.
- **Otherwise:** proceed and list the assumption.
- **In autonomous mode:** never block. Record the assumption instead.
- **Why a structural trigger:** an "ask if unclear" line relies on the model detecting ambiguity, which it does poorly (Ambig-SWE). Disagreement among candidates is the trigger that worked (ClarifyGPT). Anthropic also advises using tools "to discover any missing details instead of guessing".
- **Where:** inside P1 and P2. Cost: 0 always-on.

**P4 (small). Add a template check to the visual judge's rubric.**
- **The check:** "if this product's name were swapped for another product's, would the screen still fit?" (taken from [unslop](https://heydamir.design/unslop)).
- **Why:** adds a genericness question to the judge; its verdict stays separate from the measured score.
- **Cost:** a few lines in `library/ui/references/loop.md`.

**Tools to adopt or learn from.** Anything adapted into `library/ui/references/` (frontend-design's default clusters, unslop's template check) needs an "Adapted from…" header and a `NOTICE.md` entry, per `AGENTS.md` and the UI spec's Packaging section.

| Tool | Licence | What to reuse | What is hype |
|---|---|---|---|
| Verbalized Sampling | Code Apache-2.0; paper CC BY-NC-ND | The *idea*: k options with probabilities, tail threshold, the VS-CoT variant. The prompt is a few lines, so we need no package dependency (runtime is stdlib only). | "2–3×" in the README; untested on UI |
| Anthropic frontend-design ([anthropics/skills](https://github.com/anthropics/skills/tree/main/skills/frontend-design) copy; the claude-code copy may differ) | Apache-2.0 | Subject grounding, plan tokens then critique, the dated list of default clusters | No quantitative evaluation was published; the evidence is before/after screenshots |
| [unslop](https://heydamir.design/unslop) (Damir Sokolovsky) | CC BY 4.0 (attribution required) | Stop after choosing a direction; brand-first polish; the template check | Unclear; no published evaluation |

## (d) What NOT to do

- **Rely on ban lists alone.** The model moves to the next default (Anthropic's blog and Sonnet 5 guide). Keep the list, but date it and pair it with P1.
- **Rely on a "be creative" line.** Anthropic's own frontend snippet ends with a "think outside the box" reminder, but its newer guide says generic instructions shift the model to another fixed palette. On its own the line is not enough; its marginal effect is unclear.
- **Rely on temperature.** Weak (Peeperkorn); a 400 error on Sonnet 5.
- **Brainstorm large N in one go.** Saturates (Si et al.); quality falls at large k (VS). Use k≈5 and continue with "five more" if needed.
- **Always ask questions.** Detrimental (ClarifyGPT); models can't tell when to ask (Ambig-SWE).
- **Drip-feed requirements over turns.** Costs 39% (Laban); show one brief.
- **Add blanket "think longer" instructions.** Helps mainly on math (Sprague); can hurt (Liu; Gema). Use short structured enumeration.
- **Refine with self-critique alone** (Huang). Keep the measured gates as the signal.
- **Optimise raw diversity.** Count it only among outputs passing the gates (Shypula).
- **Put any of this in AGENTS.md.** Anthropic made frontend-design a skill to avoid that context cost.

## (e) Open questions and evaluation

**Open questions**
1. Does VS-style elicitation increase *UI* diversity on current Claude models (Opus 5.5, Sonnet 5)? The paper tested only Claude 3.7 Sonnet and Claude 4 Sonnet, and only on text.
2. Do the stated probabilities track real typicality? Compare them with how often each direction actually appears across baseline runs.
3. Does picking the tail cost brand fit or acceptance-criteria pass rate?
4. Do users accept a pause in interactive mode to pick a direction? Should autonomous mode pick the tail or the best fit?

**Evaluation**
- **Held-out set:** about 30 vague prompts ("build a landing page for X", "make it look better") across 10 product domains, with 3 phrasings each. These are never used for tuning.
- **Conditions:** baseline, P2 only, P1 (list directions without probabilities), P1 with VS probabilities, and P1+P2. Run 5 times per prompt per condition.
- **Quality:** the share of masters passing the existing deterministic gates; acceptance-criteria pass rate; the judge's score; and blind pairwise human preference on a subsample.
- **Effective diversity** (Shypula's definition), measured only among masters that pass the gates:
  - pairwise distance on `tokens.css`: palette ΔE in OKLCH, Jaccard distance on font families, and the radius and spacing scales;
  - screenshot distance (SSIM, which UI-2 already computes);
  - originality and creative range, adapted from Design Creativity Bench.
- **Asking (P3):** the question rate on clear vs vague prompts (target: about 0 on clear prompts), and the gain in outcome when a question was asked.
- **Pass bar for shipping:** effective diversity up, with no drop in gate pass rate or human preference.
