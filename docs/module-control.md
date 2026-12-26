# Take the work back

Suppose an agent plans a gallery guide. It can survey the collection, build
a first cut and validate the result. You want to check the sources before
anything gets built. Can you delegate the survey and keep the rest?

## Reproduce the mistake

On [the earlier revision](https://github.com/NexumCorpus/director2/commit/460a0dfaa2936287f6c46ba21056e64fab280a20),
the CLI showed three modules under human command. The next forced advance
still completed **Survey the territory** inside one of them. The original
takeover test verified the module label. The scheduler checked task
dependencies alone.

The new [drill](../director/drill.py) uses that same deterministic plan.
After [installation](../README.md#five-minute-start), try both branches.

```console
$ director drill
MOCK | Temporary project. No provider or existing project used.
Plan     Research -> Build -> Validate
Take     3 modules under human command
Run      module_hold (0 cycles)
Force    0 tasks dispatched
Release  Research only (no work dispatched)
Advance  Survey the territory completed. Build is still held.
PASS     Command and dependency checks held across reloads.
```

```console
$ director drill --release build
...
Release  Build only (no work dispatched)
Advance  Build waits for Research. No tasks dispatched.
PASS     Command and dependency checks held across reloads.
```

The transcript shows standard output. The router also identifies the mock
on standard error. The drill creates a fresh temporary directory each time,
injects the mock as the sole backend, and checks actual calls, attempts,
stored runs and ownership after reloading. A failed check exits nonzero.
This demonstrates scheduling with fixtures. It says nothing about the
quality of any provider's research.

## Drive a project yourself

Use the [practice session](../README.md#the-command-loop) for a persistent
mock project. Replace the uppercase IDs below with IDs or unique prefixes
from `director packets` and `director modules`.

| Intent | Command | Effect |
| --- | --- | --- |
| Answer the packet by taking over | `director decide PACKET_ID --take-command` | Takes all active modules named by that packet. If none qualify the packet stays open. |
| Take just one module independently | `director control take MODULE_ID` | Changes an active module to `in_command`. Any open packet stays open. |
| Explain the bottleneck | `director status`, `director tasks` | Shows ownership and the number of tasks waiting solely on a module. |
| Delegate a module | `director control release MODULE_ID -r "Sources checked"` | Returns it to `active` and refreshes readiness. The journal records the handoff. |
| Lift a module freeze | `director control unfreeze MODULE_ID` | Returns a frozen module to `active` without starting work. |
| Run one cycle | `director advance` | Dispatches eligible tasks up to the cycle limit. |
| Inspect the handoff | `director history` | Shows the change in ownership. The event payload links to the saved delta and rationale. |

Use `--project PROJECT_ID` on `control` and `decide` to address a
non-current project. A normal option selection may auto-advance in the CLI.
The dashboard always waits for you to start a work cycle.

## What stays on hold

* The [scheduler](../director/core/taskgraph.py) checks ownership even for
  stale `ready` tasks, before ranking and applying a batch limit. For a
  task in a registered module, only `active` allows dispatch. Other active
  modules can keep working. Unassigned tasks and legacy tasks with no
  matching registered module retain their original dependency rules.
* `--force` can pass an open packet. It cannot return a module to agents.
  A proposed option that would give up your control is blocked. Release the
  module explicitly, then reconsider the packet.
* A release cannot unblock a task under manual review, restore a failed
  task, unfreeze a module or satisfy a missing dependency. A task can wait
  on both its owner and a dependency. Only tasks with all dependencies met
  appear in `held_task_ids`.
* A hold concerns future task dispatch. It does not cancel work already in
  flight or stop explicit project-wide operations such as `finalize`.
  Existing workspaces need no migration. Review previously inactive modules
  if work stops after upgrading.

## Dashboard and local API

Open **Details → Module control** to take, release or unfreeze one module. The packet
button shows how many active modules it can take. `GET /api/project/ID`
includes each task's `module_id` and `summary.held_task_ids`.

```http
POST /api/project/PROJECT_ID/control
Content-Type: application/json

{"module_id":"MODULE_ID","action":"release","rationale":"Sources checked"}
```

The same endpoint accepts `"action":"take"` and `"action":"unfreeze"`.
A successful request returns `module_status` and `delta_id`. A stale
transition or busy writer returns HTTP 409. Refresh before retrying.

The dashboard sends the project digest's `updated_at` value as
`expected_updated_at` on control and packet decisions. API clients can send
the same field to reject a stale view, even if module ownership has cycled
back to its previous state. Changing projects closes the old drawer and
invalidates its buttons. An operation already submitted can still finish in
its original project.

New projects become selectable after their first complete snapshot,
including the initial packet, is saved. During planning the previous
project stays selected. The dashboard serializes writes, and
Director takes a local per-project file lock during handoffs and work
cycles. The OS releases the lock when the writer exits. Leave the lock file
in place. Use local storage and one current version of Director. Direct
snapshot edits, older clients and network filesystems are outside this
coordination mechanism.

The API assumes a trusted local operator. Anyone who can call it can use
these actions. Keep it on loopback.

## Regression tests

```bash
python -m pytest tests/test_module_control.py tests/test_dashboard.py
```

The [scheduler tests](../tests/test_module_control.py) include a separate
CLI process contending for a writer lock. The [bridge tests](../tests/test_dashboard.py)
exercise real HTTP requests against a temporary loopback server. With Node
available, pytest also runs the inline dashboard script against a small
simulated document and checks delayed responses and project switches.
