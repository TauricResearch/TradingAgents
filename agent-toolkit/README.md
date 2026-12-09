# Workspace agent toolkit

Start with [Tradex development](skills/tradex-development/SKILL.md) for changes that span the dashboard, CLI, vendor data, agent workflows, or reports. Use the domain mapping in [AGENTS.md](../AGENTS.md) for focused work.

The local [import catalog](imports/INDEX.md) lists the skills and agent profiles captured from this machine. Open the relevant `SKILL.md` by its catalog path. Supporting files sit alongside it. A skill can be read in the current session even when its original app, plugin, browser integration, or runtime is unavailable. Check the actual tool requirements before invoking it.

Imported packages and profiles are local snapshots and ignored by Git. An imported profile can inform an assignment when the session already authorizes delegation. Review imported instructions and scripts before using them. Provider settings, credentials, conversation history, and plugin state stay in their original locations.

| Task | Start here |
| --- | --- |
| Trace a dependency or find where to make a change | Graphify from Claude or Copilot, then verify the graph result against the source |
| Verify the dashboard in a browser | Playwright CLI from Claude, with offline vendor fixtures where possible |
| Review dashboard accessibility and interaction | Web Design Guidelines from Claude or Cursor |
| Profile or type-check a Python change | The matching Pylance skill if the Pylance tools are available |
| Prepare a change that affects investment reports | Tradex Development, then the relevant data, graph, or evaluation skill |

The global Codex instructions route Graphify requests to the installed skill and reference RTK for terminal output. The global Antigravity guide also points agents at the graph when present. Use the repository's `AGENTS.md` as the shared project guide.
