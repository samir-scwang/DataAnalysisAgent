from __future__ import annotations


def test_agent_modules_import_smoke() -> None:
    import backend_app.agent as agent
    import backend_app.agent.factory as factory
    import backend_app.agent.backends as backends
    import backend_app.agent.checkpoints as checkpoints
    import backend_app.agent.runtime_context as runtime_context
    import backend_app.agent.graph_config as graph_config
    import backend_app.agent.streaming as streaming

    assert agent.create_agent is factory.create_agent
    assert agent.create_chat_agent is factory.create_chat_agent
    assert backends.build_composite_backend is not None
    assert checkpoints.build_checkpointer is not None
    assert runtime_context.RuntimeContext is not None
    assert graph_config.GraphConfig is not None
    assert streaming.StreamingConfig is not None

