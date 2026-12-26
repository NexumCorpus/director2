"""A reproducible command handoff through the real scheduler and file store."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

from .agents.runner import SubAgentRunner
from .config import Config
from .core.director import Director
from .core.state import ProjectStore
from .core.types import ModuleStatus, ResponseType, TaskStatus
from .llm.mock import MockBackend
from .llm.router import LLMRouter
from .verify import make_default_registry


def command_drill(release: str) -> Iterator[str]:
    """Exercise the gate without loading workspace settings or real providers."""
    with TemporaryDirectory(prefix="director-drill-") as home:
        cfg = Config(home=Path(home), backend="mock")
        store = ProjectStore(cfg)
        mock = MockBackend()
        router = LLMRouter(cfg, backends={"mock": mock})
        registry = make_default_registry()
        boss = Director(cfg, store, router, registry,
                        SubAgentRunner(cfg, router, registry))
        p, packet = boss.new_project("Gallery guide", "Plan a gallery tour")
        modules = {m.name.lower(): m for m in p.modules.values()}
        choice = modules[release]
        yield "Plan     Research -> Build -> Validate"
        take = boss.decide(p.id, packet.id, response=ResponseType.TAKE_COMMAND)
        yield f"Take     {take['modules_taken']} modules under human command"

        calls = len(mock.calls)
        run = boss.run(p.id, max_cycles=1)
        forced = boss.advance(p.id, force=True)
        held = store.load(p.id)
        yield f"Run      {run['stop_reason']} ({run['cycles']} cycles)"
        yield f"Force    {forced['ran']} tasks dispatched"
        if (run["cycles"] or run["stop_reason"] != "module_hold"
                or forced["ran"] or len(mock.calls) != calls or held.runs
                or any(t.attempts for t in held.tasks.values())):
            raise RuntimeError("command hold failed")

        boss.control_module(p.id, choice.id, action="release",
                            rationale="Delegate only this module")
        if store.load(p.id).runs or len(mock.calls) != calls:
            raise RuntimeError("release itself ran work")
        yield f"Release  {choice.name} only (no work dispatched)"
        result = boss.advance(p.id)
        after = store.load(p.id)
        done = [t for t in after.tasks.values() if t.status is TaskStatus.DONE]
        expected = 1 if release == "research" else 0
        if (len(after.runs) != expected or result["ran"] != expected
                or len(done) != expected
                or any(t.attempts for t in after.tasks.values()
                       if t.module_id != choice.id)
                or any(m.status is not ModuleStatus.IN_COMMAND
                       for m in after.modules.values() if m.id != choice.id)):
            raise RuntimeError("handoff did not preserve the other modules")
        if done:
            yield f"Advance  {done[0].title} completed. Build is still held."
        else:
            yield "Advance  Build waits for Research. No tasks dispatched."
        yield "PASS     Command and dependency checks held across reloads."
