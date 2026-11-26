"""Lookout tracing for every routine: the callbacks every model carries, and one root span a run.

Lookout is optional. Not installed, or failing, nothing is traced and the routine goes on.
"""

import functools
import json
import logging
import threading
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

logger = logging.getLogger(__name__)

_depth: ContextVar[int] = ContextVar("tracing_depth", default=0)
# The handler has one root for the process: while one run holds it, a run on another
# thread (the UI's scan loop beside a ranking) must not take it.
_lock = threading.Lock()
_open = 0


def _make_callbacks() -> list:
    try:
        from lookout import configure
        from lookout.langchain import LookoutCallbackHandler

        configure(auto_instrument=False)
        return [LookoutCallbackHandler()]
    except ImportError:
        return []
    except Exception as exc:
        logger.warning("Lookout could not start; this run is not traced: %s", exc)
        return []


# One handler for the process, so every model and every run share it.
callbacks = functools.cache(_make_callbacks)


def with_tracing(extra: list | None) -> list:
    """``extra`` callbacks, then the tracing ones it does not hold already."""
    merged = list(extra or [])
    return merged + [c for c in callbacks() if c not in merged]


def _tracer():
    from lookout._otel import get_tracer

    return get_tracer()


def _flush() -> None:
    from lookout import _otel

    if _otel._tracer_provider is not None:
        _otel._tracer_provider.force_flush()


OUTPUT_CHARS = 2000


def _input(args, kwargs) -> str:
    """The call's plain arguments; a config, a book or a frame by its type only."""
    plain = (str, int, float, bool, type(None))
    show = lambda v: repr(v) if isinstance(v, plain) else type(v).__name__  # noqa: E731
    return ", ".join([show(a) for a in args] + [f"{k}={show(v)}" for k, v in kwargs.items()])


def tool(name: str):
    """The function as a tool of the open run, reported to the callbacks as the graph's tools are."""
    def wrap(fn):
        @functools.wraps(fn)
        def call(*args, **kwargs):
            handlers = callbacks()
            if not handlers or not _open:
                return fn(*args, **kwargs)
            span = None
            try:
                from langchain_core.callbacks import CallbackManager

                span = CallbackManager(handlers=handlers).on_tool_start(
                    {"name": name}, _input(args, kwargs), run_id=uuid.uuid4())
            except Exception as exc:
                logger.warning("Lookout could not open the %s tool: %s", name, exc)
            try:
                result = fn(*args, **kwargs)
            except BaseException as exc:
                if span is not None:
                    span.on_tool_error(exc)
                raise
            if span is not None:
                span.on_tool_end(str(result)[:OUTPUT_CHARS])
            return result
        return call
    return wrap


class run:
    """The routine ``name`` as one Lookout run; a run inside another is a span of the outer one.

    As a decorator, the run also shows the call's input and output, as Lookout's run panel reads them.
    """

    def __init__(self, name: str):
        self.name = name

    def __enter__(self):
        self._cm = _run(self.name)
        return self._cm.__enter__()

    def __exit__(self, *exc):
        return self._cm.__exit__(*exc)

    def __call__(self, fn):
        @functools.wraps(fn)
        def call(*args, **kwargs):
            with _run(self.name, _input(args, kwargs)) as shown:
                result = fn(*args, **kwargs)
                shown["output"] = str(result)[:OUTPUT_CHARS]
                return result
        return call


@contextmanager
def _run(name: str, given: str | None = None):
    shown: dict = {}
    handlers = callbacks()
    if not handlers:
        yield shown
        return
    global _open
    outer = _depth.get() == 0
    depth = _depth.set(_depth.get() + 1)
    rooted = False
    if outer:
        with _lock:
            rooted, _open = _open == 0, _open + 1
    span = attached = None
    try:
        from opentelemetry import context, trace

        span = _tracer().start_span(name)
        span.set_attribute("lookout.agent", name)
        span.set_attribute("lookout.type", "agent")
        if outer:
            span.set_attribute("lookout.run", True)
        if given is not None:
            span.set_attribute("lookout.input", json.dumps(given))
        ctx = trace.set_span_in_context(span)
        attached = context.attach(ctx)
        if rooted:
            for handler in handlers:
                if hasattr(handler, "set_root_context"):
                    handler.set_root_context(ctx)
    except Exception as exc:
        logger.warning("Lookout could not open the %s run: %s", name, exc)
    error = None
    try:
        yield shown
    except BaseException as exc:
        error = exc
        raise
    finally:
        try:
            _depth.reset(depth)
        except ValueError:  # closed from another context, as a generator may be
            _depth.set(max(0, _depth.get() - 1))
        if outer:
            with _lock:
                _open -= 1
        try:
            if span is not None:
                from opentelemetry.trace import StatusCode

                if "output" in shown:
                    span.set_attribute("lookout.output", json.dumps(shown["output"]))
                if error is None:
                    span.set_status(StatusCode.OK)
                else:
                    span.set_status(StatusCode.ERROR, str(error))
                    span.record_exception(error)
                span.end()
            if attached is not None:
                from opentelemetry import context

                context.detach(attached)
            if rooted:
                for handler in handlers:
                    if hasattr(handler, "set_root_context"):
                        handler.set_root_context(None)  # a call after the run must not join it
            if outer:
                _flush()
        except Exception as exc:
            logger.warning("Lookout could not close the %s run: %s", name, exc)
