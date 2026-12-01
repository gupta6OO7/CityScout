"""Langfuse tracing, or a no-op when the keys are missing.

The Langfuse SDK reads LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_BASE_URL from the env.
"""
import os
from contextlib import contextmanager

from dotenv import load_dotenv

from .db import ROOT

_client = None


class _Noop:
    def update(self, **kw): pass

    @contextmanager
    def start_as_current_observation(self, **kw):
        yield self

    def flush(self): pass


def lf():
    global _client
    if _client is None:
        load_dotenv(ROOT / ".env")
        if os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"):
            from langfuse import get_client
            _client = get_client()
        else:
            _client = _Noop()
    return _client


@contextmanager
def session(session_id):
    """Tag every observation in the block with the conversation's thread id."""
    if isinstance(lf(), _Noop):
        yield
        return
    from langfuse import propagate_attributes
    with propagate_attributes(session_id=session_id):
        yield
