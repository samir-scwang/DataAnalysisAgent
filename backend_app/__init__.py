from __future__ import annotations

from typing import Any, Callable, cast


try:
    # Normal runtime path (full dependencies installed).
    from .app import app, create_app  # type: ignore
except ModuleNotFoundError:
    # Test/tooling environments may import submodules (e.g. agent factory) without
    # having the full web stack installed. Keep package importable in that case.
    app = None

    def create_app(*args: Any, **kwargs: Any) -> Any:  # noqa: D401
        raise ModuleNotFoundError(
            "backend_app.app dependencies are missing in this environment. "
            "Install project dependencies to construct the FastAPI app."
        )

    create_app = cast(Callable[..., Any], create_app)


__all__ = ["app", "create_app"]
