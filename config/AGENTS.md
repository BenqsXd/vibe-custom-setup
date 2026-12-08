# User instructions

Subagents can run on a different model and thinking level than the session: the
`subagent-models` plugin generates one agent file per combination, spawned by
`config_name`. Default is the session's own model and effort — a plain
`agents.spawn` with `instructions`, no `config_name`. Use a `config_name` only
when the session is told a specific model or effort, or told to choose for
itself. Load the `subagent-models:subagent-models` skill for the mechanics and
for the AA index, price and value tables it routes on.
