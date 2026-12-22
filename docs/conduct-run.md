# Conduct run

Rules for running `docs/implementation-plan.md` with `/conduct`. Approved by Ubayd on
25 November 2026 (decision P12). `docs/decisions.md` still wins.

Command, from the main checkout:

```
/loop /conduct docs/implementation-plan.md local 1 cloud 0. Follow docs/conduct-run.md.
```

## Rules

- At most two agents at once: one builder in its own worktree and one reviewer. Run builders
  as subagents. `claude --bg` hangs on this machine.
- Each builder runs at the model and effort listed for its task. A change between tasks does
  not stop the loop.
- Merging follows the autonomy rules in `CLAUDE.md`, with a merge commit. This replaces the
  merge policy and squash merge in the `/conduct` skill. Before a merge: CI is green, the
  conductor has re-run the four checks in a scratch worktree, and a fresh reviewer has seen
  the final head and found no blockers.
- Never merge before the builder's final report has arrived. After a merge, check that
  `git rev-list --count origin/main..origin/<branch>` is 0.
- Stops for Ubayd: a change to method, licence or wording rules, a change to published data,
  a deploy, a post, work in another repo, Earth Engine sign-in, quota readings, Ubayd tasks
  and every review point. Every other stop in `CLAUDE.md` still applies, including
  `data/raw`, secrets, branch protection, DNS changes and making a repo public.
- Pushing branches and opening pull requests is allowed.
- On a usage limit: stop, report the reset time, and resume stopped agents one at a time.
- Builders' worktrees have no `data/` folder. Real data runs happen in the main checkout,
  from merged code only, one at a time.

## Stage A: build ahead, 25 to 30 November

Code and tests only, on synthetic data. No national result is produced. In this order:

| Step | Task | Model, effort | Files | Done when |
|---|---|---|---|---|
| A1 | T1.5 comparison products, code | Opus, medium | `src/wardpop/ee/gridded.py`, `src/wardpop/cli.py`, `tests/ee/` | Fake Earth Engine runs pass, `scale` and `crs` set, output has a schema |
| A2 | T3.2 national model and nested search, code. The search space is fixed here, before any national score | Opus, xhigh | `src/wardpop/models/{gbm,tuning}.py`, `src/wardpop/config.py`, `tests/models/`, `docs/notes/leakage-check.md` | A test proves inner folds never see the test districts. Anything changed since the pilot results is listed (M15) |
| A3 | T3.5 settlement typing and error analysis, code | Opus, high | `src/wardpop/evaluate/{typology,errors}.py`, `tests/evaluate/` | Rules use building features only and are committed before any per-type error table. Moran's I matches hand values |
| A4 | B3 baseline code, after A1 (part of T2.3n, which assumes it exists) | Sonnet, medium | `src/wardpop/models/baselines.py`, `tests/models/` | Synthetic data passes, stale inputs are refused |
| A5 | T3.3 ablations and SHAP, code, after A2 | Opus, high | `src/wardpop/evaluate/{ablation,shap}.py`, `tests/evaluate/` | Synthetic data passes. A new dependency is explained in the PR |

A task's code merging does not make the task done. T1.5, T3.2, T3.3 and T3.5 are done after
their real runs.

## Later stages

| Stage | When | Work | Stops at |
|---|---|---|---|
| B | From 1 December, 02:00 SAST | National extraction by the run order in `docs/ee-setup.md`, then the T1.5 run if it fits under the guard. Ubayd records the reading and signs in first, and reads the counter again after V3 | Cached exports |
| C | After B | T2.1c, T2.3n, real runs of T3.2, T3.3 and T3.5, R2 notes. Ubayd: T3.4, T3.6 | R2 |
| D | After a go from R2 | R2 changes, T4.1, T4.3, T3.5b (January quota), T4.4. Ubayd: T4.2 | R3 |
| E | After a go from R3 | T5.4n, T5.5, drafts of T6.1, T6.2 and T6.4. T5.3 and T5.4 only with MDB permission (replaced by L10 on 22 December). Ubayd: T6.3 | R4 |
| F | After a go from R4 | T6b.2 once Ubayd approves work in that repo. Ubayd: T6.5, deploys, posts | End |

T3.7 stays out unless Ubayd finds usable IEC data. T5.1, T5.2 and T7.x are not part of this
run.

## Stage G: fast finish, from 8 December 2026

Approved by Ubayd on 8 December 2026 (decision P13). The steps are in the "Fast finish"
section of `docs/implementation-plan.md`, in that order. Command:

```
/loop /conduct docs/implementation-plan.md local 1 cloud 0. Follow docs/conduct-run.md, stage G.
```

For stage G, decision P13 sets the stops. In short:

- Reviews R2, R3 and R4 do not stop the run. The conductor starts each one as a fresh Opus
  session or subagent at xhigh with no part in the code, gives it `docs/review-checklist.md` and the
  review notes, and acts on its verdict. A change list is built and then rechecked by
  another fresh Opus reviewer at xhigh against the same checklist sections, who appends to
  `docs/review-notes/<ID>.md`. A no-go that is not a buildable change list stops the run
  for Ubayd.
- The run stops for Ubayd for: the MDB reply and its terms (W12; settled by L10 on 22 December), an Earth Engine
  sign-in or quota reading, a production deploy, removing `noindex`, making the repo
  public, work in another repo, posts, and a verdict that needs a standing decision
  changed. Every other stop in `CLAUDE.md` and above still applies (method, licence and
  framing decisions, `data/raw`, secrets, branch protection, DNS). A stop goes into the hq status file's
  "Needs you" with a link and a time estimate, and the run carries on with any step that
  does not depend on it.
- A preview deploy behind Vercel Authentication is allowed, with the exact command in P15. A production deploy is not.
- Real-data runs stay in the main checkout, from merged code, one at a time.
