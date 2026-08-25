"""The submission state machine — one LangGraph run per submission.

`submission_graph.py` holds the graph itself (nodes, edges, checkpointer);
`state.py` holds the state shape and the pure derivation that turns it into
the wire `AgentState`. Nothing else in the app decides where a submission is
in its lifecycle — the checkpointer is the only source of truth for that.
"""
