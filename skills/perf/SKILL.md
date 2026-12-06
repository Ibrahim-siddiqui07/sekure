---
name: perf
description: Use when something is slow, uses too much memory, or needs to be optimized. Measures first, fixes natively, and only then considers porting a hot path. Not for wrong results (use debug).
metadata:
  triggers: "slow, too slow, optimize, performance, latency, speed up, memory leak, profiling"
---

# perf

Run `sekure step perf`.

1. **Set a target.** Name the operation, its current time or memory, and the goal.
2. **Measure; never guess.**
   - Python: `python -m cProfile -o out.prof` or `py-spy`.
   - Node: `node --cpu-prof`.
   - Web: the browser performance panel (Chrome DevTools MCP `--slim`, if the profile enables it).
3. **Fix the biggest cost in the native language first.** Look at the algorithm and data structures, N+1 queries, missing indexes or caches, blocking I/O, and repeated work inside loops.
4. **Re-measure.** Keep only the changes that moved the number.
5. **Last resort: port the hot function.** Only if a hot function is still CPU-bound and the profile sets `perf.fast_anything = true`. Propose fast-anything, which ports that one function to Rust and checks it by replaying real recorded calls. Run the `panel` skill first, because this adds a toolchain.

Next: use the `verify` skill, and include the before and after numbers.
