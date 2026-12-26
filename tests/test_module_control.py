"""A human takeover must change what runs, including after a reload."""

import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from director.agents.runner import SubAgentRunner
from director.cli import main
from director.config import Config
from director.core.director import Director
from director.core.state import ProjectStore
from director.core.taskgraph import held_frontier, ready_tasks, refresh_statuses
from director.core.types import (Module, ModuleStatus, PacketStatus, Project,
                                 ResponseType, Task, TaskStatus)
from director.errors import ConflictError, ModelError, NotFoundError
from director.llm.mock import MockBackend
from director.llm.router import LLMRouter
from director.memory.markers import MarkerStore
from director.verify import make_default_registry


@pytest.fixture()
def boss(cfg):
    router = LLMRouter(cfg, backends={"mock": MockBackend()})
    registry = make_default_registry()
    return Director(cfg, ProjectStore(cfg), router, registry,
                    SubAgentRunner(cfg, router, registry))


def test_take_is_a_real_hold_even_after_restart_and_force(boss):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    result = boss.decide(p.id, packet.id, response=ResponseType.TAKE_COMMAND,
                         option_key="A", rationale="I will check sources")
    assert result["modules_taken"] == 3
    fresh = ProjectStore(boss.cfg).load(p.id)
    assert fresh.decisions[result["decision_id"]].selected_key == ""
    assert all(m.status is ModuleStatus.IN_COMMAND for m in fresh.modules.values())
    assert not ready_tasks(fresh)
    assert len(held_frontier(fresh)) == 1
    calls = len(boss.router.backends["mock"].calls)
    for force in (False, True):
        out = boss.advance(p.id, force=force)
        assert out["status"] == "module_hold" and out["ran"] == 0
    run = boss.run(p.id, max_cycles=2)
    assert run["cycles"] == 0 and run["stop_reason"] == "module_hold"
    assert len(boss.router.backends["mock"].calls) == calls
    assert not boss.store.load(p.id).runs
    assert not any(e.type == "advance.started" for e in boss.store.journal(p.id))


def test_release_one_module_neither_dispatches_nor_releases_the_next(boss):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    boss.decide(p.id, packet.id, response=ResponseType.TAKE_COMMAND)
    research = next(m for m in p.modules.values() if m.name == "Research")
    assert boss.status(p.id)["next_action"] == f"control release {research.id}"
    out = boss.control_module(p.id, research.id, action="release", rationale="go")
    fresh = boss.store.load(p.id)
    assert not fresh.runs
    assert fresh.deltas[out["delta_id"]].status == "applied"
    event = list(boss.store.journal(p.id))[-1]
    assert event.actor == "human" and event.payload["rationale"] == "go"
    assert event.payload["delta_id"] == out["delta_id"]
    cycle = boss.advance(p.id)
    assert cycle["ran"] == 1
    # The milestone opens a second packet. Auto-advance must respect the
    # original takeover even after an explicit option selection.
    boss.decide(p.id, cycle["new_packets"][0], option_key="A")
    after = boss.store.load(p.id)
    assert len(after.runs) == 1
    assert [t.title for t in held_frontier(after)] == ["Build first cut"]
    assert not ready_tasks(after)


def test_scoped_packet_does_not_starve_unrelated_work_or_burn_batch_slots(boss):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    research = next(iter(p.modules.values()))
    build = next(m for m in p.modules.values() if m.name == "Build")
    packet.affected_modules = [research.id, research.id]
    independent = Task(title="Index labels", module_id=build.id)
    p.tasks[independent.id] = independent
    boss.store.save(p)
    out = boss.decide(p.id, packet.id, response=ResponseType.TAKE_COMMAND)
    assert out["module_ids"] == [research.id]
    assert boss.status(p.id)["next_action"] == "advance"
    assert boss.advance(p.id, max_tasks=1)["ran"] == 1
    after = boss.store.load(p.id)
    assert after.tasks[independent.id].status is TaskStatus.DONE
    assert all(t.attempts == 0 for t in after.tasks.values() if t.id != independent.id)


@pytest.mark.parametrize("status", list(ModuleStatus))
def test_scheduler_rechecks_stale_ready_flags_without_refresh(status):
    p = Project(name="Guide")
    m = Module(name="Research", status=status)
    p.modules[m.id] = m
    t = Task(title="Index labels", module_id=m.id, status=TaskStatus.READY)
    p.tasks[t.id] = t
    assert bool(ready_tasks(p)) == (status is ModuleStatus.ACTIVE)
    refresh_statuses(p)
    assert (t.status is TaskStatus.READY) == (status is ModuleStatus.ACTIVE)


def test_crash_recovery_and_advisory_ranking_cannot_cross_hold(boss):
    boss.cfg.nervous_enabled = True
    boss.markers = MarkerStore(boss.cfg)
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    boss.decide(p.id, packet.id, response=ResponseType.TAKE_COMMAND)
    p = boss.store.load(p.id)
    t = next(iter(p.tasks.values()))
    t.status = TaskStatus.RUNNING
    boss.store.save(p)
    assert boss.advance(p.id, autonomous=True, force=True)["ran"] == 0
    after = boss.store.load(p.id)
    assert after.tasks[t.id].status is TaskStatus.PENDING
    assert not after.marker_deferrals and not after.runs


def test_other_gates_survive_control_and_release(boss):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    module = next(iter(p.modules.values()))
    states = (TaskStatus.BLOCKED, TaskStatus.NEEDS_VERIFY, TaskStatus.FAILED,
              TaskStatus.CANCELLED, TaskStatus.DONE)
    for status in states:
        task = Task(title=status.value, module_id=module.id, status=status)
        p.tasks[task.id] = task
    boss.store.save(p)
    for action in ("take", "release"):
        boss.control_module(p.id, module.id, action=action)
    after = boss.store.load(p.id)
    assert after.packets[packet.id].status is PacketStatus.PRESENTED
    assert boss.advance(p.id)["status"] == "awaiting_command"
    assert [t.status for t in after.tasks.values() if t.title in states] == list(states)


def test_option_cannot_silently_hand_back_human_module(boss):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    mid = next(iter(p.modules))
    packet.options[0].state_delta = {"module_updates": [{"module_id": mid, "status": "active"}]}
    boss.store.save(p)
    boss.control_module(p.id, mid, action="take")
    result = boss.decide(p.id, packet.id, option_key=packet.options[0].key)
    assert result["coherence"] == "blocked" and "control release" in result["error"]
    after = boss.store.load(p.id)
    assert after.modules[mid].status is ModuleStatus.IN_COMMAND
    assert after.packets[packet.id].status is PacketStatus.PRESENTED
    assert not after.runs


def test_no_scope_does_not_consume_a_packet(boss):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    packet.affected_modules = []
    boss.store.save(p)
    out = boss.decide(p.id, packet.id, response=ResponseType.TAKE_COMMAND)
    assert not out["applied"] and out["modules_taken"] == 0 and out["error"]
    after = boss.store.load(p.id)
    assert not after.decisions and not after.deltas
    assert after.packets[packet.id].status is PacketStatus.PRESENTED


def test_fallback_has_real_ownership_scope(boss, monkeypatch):
    def unavailable(*args, **kwargs):
        raise ModelError("fixture unavailable")
    p = boss.store.create("Guide")
    m = Module(name="Research", status=ModuleStatus.ACTIVE)
    p.modules[m.id] = m
    monkeypatch.setattr(boss.router, "structured", unavailable)
    pkt = boss._make_packet(p, trigger="test", hint="choose")
    boss.store.save(p)
    assert boss.decide(p.id, pkt.id, response=ResponseType.TAKE_COMMAND)["module_ids"] == [m.id]


def test_control_requires_unambiguous_id_and_expected_state(boss):
    p = boss.store.create("Guide")
    p.modules = {s: Module(id=s, name=s, status=ModuleStatus.ACTIVE)
                 for s in ("alpha", "also")}
    boss.store.save(p)
    with pytest.raises(NotFoundError):
        boss.control_module(p.id, "al", action="take")
    with pytest.raises(ConflictError):
        boss.control_module(p.id, "alpha", action="release")
    with pytest.raises(ConflictError):
        boss.control_module(p.id, "alpha", action="other")
    assert not boss.store.load(p.id).deltas
    assert boss.control_module(p.id, "alp", action="take")["module_id"] == "alpha"
    with pytest.raises(ConflictError):
        boss.control_module(p.id, "alpha", action="take")


def test_writer_lock_across_independent_cli_processes(boss, monkeypatch):
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    monkeypatch.setenv("DIRECTOR_HOME", str(boss.cfg.home))
    monkeypatch.setenv("DIRECTOR_BACKEND", "mock")
    module_id = next(iter(p.modules))
    def take():
        return subprocess.run(
            [sys.executable, "-B", "-m", "director", "control", "take", module_id],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            text=True, timeout=20)
    with boss.store.writing(p.id):
        busy = take()
        assert busy.returncode != 0 and "cannot lock project" in busy.stderr
        assert "Traceback" not in busy.stderr
    assert take().returncode == 0
    assert boss.store.load(p.id).modules[module_id].status is ModuleStatus.IN_COMMAND


@pytest.mark.parametrize("release, expected", [
    ("research", "Build is still held"), ("build", "Build waits for Research")])
def test_drill_bypasses_provider_and_workspace_discovery(monkeypatch, release, expected):
    def unexpected(*args):
        pytest.fail("drill tried to use environment configuration")
    monkeypatch.setattr(Config, "from_env", unexpected)
    monkeypatch.setattr(Config, "api_key", unexpected)
    out = CliRunner().invoke(main, ["drill", "--release", release])
    assert out.exit_code == 0 and expected in out.output and "PASS" in out.output


def test_cli_rejects_conflicting_actions_before_decision():
    out = CliRunner().invoke(main, ["decide", "abc", "--select", "A", "--take-command"])
    assert out.exit_code != 0 and "choose one" in out.output


def test_explicit_mock_does_not_register_or_fail_over_to_a_provider(cfg, monkeypatch):
    cfg.backend = "mock"
    def unexpected(*args):
        pytest.fail("unexpected provider lookup")
    monkeypatch.setattr(Config, "api_key", unexpected)
    assert list(LLMRouter(cfg).backends) == ["mock"]
    fallback = MockBackend()
    primary = MockBackend()
    def unavailable(*args, **kwargs):
        raise ModelError("mock fixture unavailable")
    monkeypatch.setattr(primary, "complete", unavailable)
    router = LLMRouter(cfg, backends={"mock": primary, "other": fallback})
    with pytest.raises(ModelError):
        router.complete("test", "test")
    assert not fallback.calls


def test_zero_capacity_is_bounded_even_with_delegated_work(boss):
    boss.cfg.max_tasks_per_advance = 0
    p, packet = boss.new_project("Guide", "Plan a gallery tour")
    boss.decide(p.id, packet.id, response=ResponseType.DEFER)
    assert ready_tasks(p, limit=0) == []
    run = boss.run(p.id, max_cycles=2)
    assert run["stop_reason"] == "idle" and run["cycles"] == 1
    assert not boss.store.load(p.id).runs


def test_project_is_unavailable_to_cli_until_first_packet_is_ready(boss, monkeypatch):
    previous = boss.store.create("Existing")
    monkeypatch.setenv("DIRECTOR_HOME", str(boss.cfg.home))
    monkeypatch.setenv("DIRECTOR_BACKEND", "mock")
    plan, packet = boss._plan, boss._make_packet

    def rejected(pid, *args):
        assert boss.store.get_current() == previous.id
        assert [p["id"] for p in boss.store.list_projects()] == [previous.id]
        with pytest.raises(NotFoundError):
            boss.store.load(pid)
        out = subprocess.run(
            [sys.executable, "-B", "-m", "director", *args, "--project", pid],
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            text=True, timeout=20)
        assert out.returncode != 0 and "no project matching" in out.stderr

    def during_plan(objective):
        draft = next(d.name for d in boss.cfg.projects_dir.iterdir()
                     if d.name != previous.id)
        rejected(draft, "hooks", "add", "fallout2_wr")
        return plan(objective)

    def during_packet(p, **kwargs):
        rejected(p.id, "control", "take", next(iter(p.modules)))
        return packet(p, **kwargs)

    monkeypatch.setattr(boss, "_plan", during_plan)
    monkeypatch.setattr(boss, "_make_packet", during_packet)
    p, pk = boss.new_project("Guide", "Plan a gallery tour")
    assert boss.store.get_current() == p.id
    saved = boss.store.load(p.id)
    assert saved.packets[pk.id].status is PacketStatus.PRESENTED
    assert len(saved.tasks) == 4 and not saved.deltas
    assert not any(e.type == "module.control" for e in boss.store.journal(p.id))


def test_failed_creation_does_not_undo_another_operators_selection(boss, monkeypatch):
    other = boss.store.create("Other")
    initial = boss.store.create("Current")
    def fail(p, **kwargs):
        assert boss.store.get_current() == initial.id
        boss.store.set_current(other.id)
        raise RuntimeError("packet generation interrupted")
    monkeypatch.setattr(boss, "_make_packet", fail)
    with pytest.raises(RuntimeError, match="interrupted"):
        boss.new_project("Guide", "Plan a gallery tour")
    assert boss.store.get_current() == other.id
    assert {d.name for d in boss.cfg.projects_dir.iterdir()} == {initial.id, other.id}


def test_explicit_unfreeze_recovers_a_packet_freeze_without_dispatch(boss, monkeypatch):
    p, pk = boss.new_project("Guide", "Plan a gallery tour")
    mid = next(iter(p.modules))
    pk.options[0].state_delta = {"module_updates": [{"module_id": mid, "status": "frozen"}]}
    boss.store.save(p)
    boss.decide(p.id, pk.id, option_key=pk.options[0].key)
    assert boss.status(p.id)["next_action"] == f"control unfreeze {mid}"
    assert boss.advance(p.id, force=True)["ran"] == 0
    with pytest.raises(ConflictError):
        boss.control_module(p.id, mid, action="release")
    monkeypatch.setenv("DIRECTOR_HOME", str(boss.cfg.home))
    result = CliRunner().invoke(main, ["control", "unfreeze", mid])
    assert result.exit_code == 0 and "frozen -> active" in result.output
    after = boss.store.load(p.id)
    assert not after.runs and len(ready_tasks(after)) == 1
    assert list(boss.store.journal(p.id))[-1].payload["action"] == "unfreeze"
    with pytest.raises(ConflictError):
        boss.control_module(p.id, mid, action="unfreeze")
    assert boss.advance(p.id)["ran"] == 1
