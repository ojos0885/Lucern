"""Apply an existing task-model selection to one helper without mutating the parent agent."""

from contextlib import aclosing, contextmanager
from copy import copy
from dataclasses import asdict, replace
from functools import wraps
from inspect import isasyncgenfunction

from deeptutor.services.model_selection.tasks import TaskKind, task_llm_scope


def task_call(kind: TaskKind, *, agent=False):
    if not isinstance(kind, TaskKind):
        raise TypeError("task_call requires a registered TaskKind")

    @contextmanager
    def bind(args, kwargs):
        with task_llm_scope(kind) as config:
            if not agent or not args:
                yield args, kwargs
                return
            parent = args[0]
            source = (
                config
                or getattr(parent, "client_config", None)
                or getattr(parent, "_client_config", None)
            )
            if source is None:
                yield args, kwargs
                return
            from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

            options = supported_reasoning_efforts(source.binding, source.model)
            effort = next((v for v in ("none", "minimal", "low") if v in options), None)
            if config is None and (
                not effort or effort == getattr(source, "reasoning_effort", None)
            ):
                yield args, kwargs
                return
            if effort:
                source = replace(source, reasoning_effort=effort)
            from deeptutor.runtime.agentic.client import LLMClientConfig, build_openai_client

            runtime = LLMClientConfig.from_config(source)
            view = copy(parent)
            for key in (
                "api_key",
                "base_url",
                "api_version",
                "model",
                "binding",
                "reasoning_effort",
                "extra_headers",
            ):
                if hasattr(view, key):
                    setattr(view, key, getattr(runtime, key))
            if config is not None and hasattr(view, "llm_config"):
                view.llm_config = asdict(source) if isinstance(view.llm_config, dict) else source
            if hasattr(view, "client_config"):
                view.client_config = runtime
            if hasattr(view, "_client_config"):
                view._client_config = runtime
            if "client" in kwargs and config is not None:
                kwargs = {**kwargs, "client": build_openai_client(runtime)}
            yield (view, *args[1:]), kwargs

    def decorate(fn):
        if isasyncgenfunction(fn):

            @wraps(fn)
            async def iterate(*args, **kwargs):
                with bind(args, kwargs) as (pos, named):
                    async with aclosing(fn(*pos, **named)) as items:
                        async for value in items:
                            yield value

            return iterate

        @wraps(fn)
        async def run(*args, **kwargs):
            with bind(args, kwargs) as (pos, named):
                return await fn(*pos, **named)

        return run

    return decorate
