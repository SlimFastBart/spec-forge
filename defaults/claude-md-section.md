<!-- portable-agent:begin -->
- agent/ is the task agent (watcher, dashboard, builder prompts); it is replaced on upgrade, so do not edit it here. Its settings are in agent.config.json.
- Manual: agent/docs/AGENT.md (spec format, queue, inbox, dashboard routes, verdicts, git rules). Start it with agent\bin\start_agent.bat.
- Specs go to {{tasks}}, reports come back in {{reports}}.
- Skills: agent-planner (write and start a task), agent-bugfix, agent-review, agent-verify.
<!-- portable-agent:end -->
