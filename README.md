<div align="center">
  <img src="./nexum-hero.svg" alt="Director 2 — verified orchestration and recursive discovery" width="100%" />

  <p><strong>Tell agents where they can work. Take a module back when the decision is yours.</strong></p>

  <p><a href="#five-minute-start">Run the drill</a> · <a href="./docs/module-control.md">Command guide</a> · <a href="#the-discovery-loop">Discovery loop</a> · <a href="https://github.com/NexumCorpus">Nexum Corpus</a></p>
</div>

---

Director 2 is a local Python CLI and dashboard for projects with multiple
agents. It breaks an objective into modules and dependent tasks. At a fork,
you get a **Command Packet** with options, tradeoffs and a recommendation.
You can choose a path or take direct control of the affected modules.

## Five-minute start

From this repository with Python 3.11+ in a fresh virtual environment, run

```bash
python -m pip install .
python -m director drill
python -m director drill --release build
```

The drill uses a temporary project and a deterministic mock. It exercises
the real scheduler, decisions, task runner and file store. It skips provider
discovery and leaves your normal workspace alone. Only installation needs
access to a package index if dependencies aren't already available.

**Try to make Director run work you've taken back.** The drill takes
Research, Build and Validate, then tries both autonomous and forced work.
Change which module you release and the result changes.

| After taking command | What actually runs |
| --- | --- |
| Run autonomously, then force a cycle | Zero tasks. The scheduler reports `module_hold`. |
| Release Research, then advance | One survey task. Build stays under your control. |
| Start over and release Build first | Zero tasks. Build still needs the survey. |

The drill checks the saved project and exits with an error if the handoff
fails. [See the original counterexample, manual steps and limits](docs/module-control.md).

## The command loop

Normal commands persist state under `~/.director2` or `DIRECTOR_HOME`.
They can use configured providers. For a practice session, set
`DIRECTOR_BACKEND=mock` in the shell for **all** commands. In PowerShell use
`$env:DIRECTOR_BACKEND = "mock"`. In Bash use `export DIRECTOR_BACKEND=mock`.
The drill above always uses only its own mock.

```bash
director new "Gallery guide" -o "Plan a gallery tour"
director status
director packets
```

Use the packet and module IDs printed by Director in place of the examples
below. You can use unique prefixes.

```bash
director decide PACKET_ID --take-command -r "I want to check the sources"
director modules
director control release RESEARCH_ID -r "Delegate the survey"
director advance
director tasks --all
director history
```

To choose an option instead, use `director decide PACKET_ID --select A`.
CLI selection can run a work cycle automatically. Taking or releasing a
module never starts work. The [command guide](docs/module-control.md)
explains scoped holds, manual review and the dashboard API.

## Research bench

`director/bench/` and `docs/collab/` carry the live research line built on
this framework: cross-lab grounding experiments (Claude × Grok,
refuse-when-unverifiable replicated across two labs), the provenance test,
the Eden garden experiments (two stateless models sharing a persistent world
— archives included), covert-channel and persistence probes, and the
normative-valence result series under `docs/superpowers/specs/`. These are
experiment artifacts with their preregistrations and RESULTS files — read
the spec before the probe.

## Constitution

1. **Grounding first** — no generated claim is believed until executed or
   deterministically verified.
2. **Correctness decoupling** — generators never grade themselves. Trusted
   Python (evaluators, sandbox oracles, graph validators, sim cores) does.
3. **Problems, not rubrics** — generator feedback carries failing cases and
   causal diagnoses, never thresholds, weights, or winning idioms.
4. **Declared semantics** — every verdict comes from a declared, recorded
   rule; knife-edge results are labeled `fragile`, never rounded up.
5. **Human command at branch points** — consequential decisions surface as
   Command Packets; auto-advance is bounded and stops while packets are open.
   Even the framework's own prompt evolution requires a human `apply`.

## Provider setup

Set API keys in `.env` (any subset — the router autodetects, prefers
anthropic > openai > xai > openrouter, and **never silently falls back to
mock**):

```
ANTHROPIC_API_KEY=...   # Claude (default primary)
OPENAI_API_KEY=...      # GPT
XAI_API_KEY=...         # Grok
OPENROUTER_API_KEY=...  # everything else
```

With no keys, everything still runs offline on a loudly-labeled deterministic
mock — useful for tests and dry runs.

## The Command Bridge (dashboard)

```bash
director dashboard --open      # localhost UI + JSON API at :8765
```

The dashboard runs on loopback. Open **Details → Module control** to take,
release or unfreeze a single module. A task waiting on your handoff shows a module
hold. A verification failure may require separate human review with
`director approve TASK_ID`. Use `director finalize` for a synthesis report
that includes known gaps. Project snapshots and audit journals are local
files. Treat the workspace and its API as trusted local resources.

## The discovery loop

A Builder proposes code, an Adversary looks for counterexamples and a
Synthesizer chooses the next move. Python oracles grade candidates in
subprocesses. Results include the measured margin and a `fragile` label
for close calls. Use trusted inputs and an isolated environment for generated
code. A subprocess with a timeout is a resource limit.

```bash
director evolve domains            # topk, isr_placement, isr_multi, ...
director evolve run isr_placement  # Builder/Adversary/Synthesizer
director evolve run isr_multi      # multi-objective: hypervolume grading
director evolve stats              # model-call performance ledger
```

Each run writes `runs/<id>/` artifacts: `result.json` (declared verdict +
margins), `candidates.json`, `best_solution.py`, `report.txt`.

## Self-evolution (human-commanded)

```bash
director evolve prompts --propose role_code   # mutation from failure evidence
director evolve apply-prompt role_code 2      # HUMAN command activates it
```

Win-rates per prompt version come from the perf ledger; proposals are never
self-applied.

## Memory

```bash
director memory remember "CE load order: ammo OFF, position 45" --tags rimworld
director memory recall "combat extended load order"
director memory lessons
```

File notes + a pure-Python vector store (hashed bag-of-features, cosine) —
deterministic, offline, no model needed. Lessons from agents and discovery
runs are deduplicated and injected into future agent prompts (bounded digest).

## Domain hooks

```bash
director hooks list
director hooks scaffold fallout2_wr     # dialogue/quest JSON + compiled sfall pack
director hooks scaffold dmip_isr        # ISR scenario + measured trade space
director hooks fo2-compile fallout2_wr-pack/dialogue.mara.json   # JSON -> .ssl + .msg
director hooks add fallout2_wr          # inject domain tasks into a project
```

* **fallout2_wr** — Fallout 2 *Wasteland Renaissance* modding: dialogue trees
  and quest scaffolds as engine-agnostic JSON, with trusted graph validation
  (reachability, dangling gotos, conditions over declared state variables).
  `fallout2_ssl.py` compiles validated trees to sfall-ready `.ssl` + `.msg`
  sources (state as sfall globals — no vault13.gam edits); compilation
  refuses any tree the validators reject.
* **dmip_isr** — DMIP defense tech: ISR sensor-coverage mesh simulation
  (range + Bresenham line-of-sight over terrain, coverage/overlap/gap
  metrics) plus a multi-objective layer: trusted cost model, Pareto
  dominance/frontier/exact-hypervolume math (`verify/pareto.py`), and the
  `isr_pareto` verifier that fails any mesh CLAIMED optimal that measurement
  says is dominated. Two discovery domains: `isr_placement` (coverage vs
  greedy baseline) and `isr_multi` (1-3 alternative designs over tiered
  sensors, graded by hypervolume in coverage-vs-cost space).

Hooks contribute task templates, named verifiers, scaffolds, and discovery
domains via `director/hooks/base.py` — add your own in one file.

## Architecture

```
director/
├── core/        types (dataclasses) · event-sourced store · task graph ·
│                coherence pass · Director orchestrator
├── llm/         router (failover, structured output w/ feedback retry) ·
│                anthropic · openai-compat (openai/xai/openrouter) · mock
├── agents/      role registry · parallel verified runner
├── verify/      AST safety screen · sandbox (subprocess + timeout + mem cap)
│                · packet/output evaluators · novelty fingerprints ·
│                Pareto math (dominance / frontier / exact hypervolume)
├── memory/      note store · vector store · lesson ledger
├── evolve/      improvement loop · prompt registry · perf ledger
├── hooks/       fallout2_wr · dmip_isr · your domain here
└── cli.py       the command bridge
```

## Tests

```bash
python -m pip install -e ".[dev,mem]"
python -m pytest tests/test_module_control.py tests/test_dashboard.py
python -m pytest
```

CI runs the suite plus the offline quickstart (`init` → `doctor` → `new` →
`status` → `evolve run topk`) on Ubuntu and Windows, Python 3.11 and 3.13.

## License

MIT — see [LICENSE](LICENSE).
