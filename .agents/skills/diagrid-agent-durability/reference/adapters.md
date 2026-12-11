# Adapters

The adapter is what makes an agent framework run as a durable workflow: its runner
re-implements the framework's loop in a workflow body, so each model call and tool call is
a recorded step. Load this file for the adapter route in `SKILL.md`, section 1.

## Check the adapter is installable before promising it

Each adapter is at a different stage, and that decides what you can promise.

| Language | Coordinate | State |
| --- | --- | --- |
| Python | `diagrid[<framework>]` on PyPI, 0.5.4 | Widest coverage — 11 frameworks — and exercised against live Diagrid |
| .NET | `Diagrid.AI.Microsoft.AgentFramework` on NuGet, 1.2.1 | Published. Microsoft Agent Framework; targets net8.0, net9.0, net10.0 |
| Java | `io.diagrid:diagrid-spring-ai-starter` on Maven Central, 0.4.0 | Published, Spring AI. Its own README says the APIs are not yet stable |
| Go | `github.com/diagridio/go-ai` v0.2.0; adapters `github.com/diagridio/go-ai/adapters/langchaingo` v0.1.1 and `github.com/diagridio/go-ai/adapters/eino` v0.1.1 | Published. Each adapter is its own module with its own release tag, built in CI |
| TypeScript (Mastra) | `@diagrid/agent-mastra` on npm, 0.2.0 | Published and public, with provenance, Mastra only — not a general TypeScript adapter. Needs Node >= 22.13.0. First published 2026-08-23, so treat it as early |
| TypeScript (anything else) | none | No adapter; see below |
| Rust (Goose) | `diagrid-goose` on crates.io, 0.1.1 | Published, Goose only |

For **TypeScript**, the answer depends on the framework, and getting that wrong sends
someone to install a package that cannot bridge what they are using.

On **Mastra**, scaffold against the adapter. It depends on `@diagrid/agent-core`, which
therefore arrives transitively — do not ask anyone to install it. `@mastra/core` and
`zod` are peer dependencies, so npm will not install them for you and they have to be
listed explicitly:

```bash
npm install @diagrid/agent-mastra @mastra/core zod
```

The peer ranges are `@mastra/core >=1.50.0 <2` and `zod ^4.0.0`, and it ships its own
types. Its licence is BUSL-1.1, which is not what a user may assume from the other
adapters — worth one sentence if they are evaluating rather than already committed.

Include `zod` even though the adapter's own README omits it. The manifest declares it
as a required peer, so following the README leaves an unmet peer dependency.

On **any other TypeScript framework** there is still no adapter, and the honest options
are: write the agent in a language whose framework has a published adapter,
or drive Dapr Workflows directly with `@dapr/dapr`, which is published and does support
workflows — that loses the framework bridge, not durability. The BYOA route
([byoa.md](byoa.md)) covers that, for any language: it maps a hand-written loop onto a workflow, one
activity per model call and per tool call.

For **Go**, the adapters are separate modules from the root, so each is fetched and pinned
by its own tag: `go get` the root module at its version, then the adapter the framework
needs at the adapter's version. Do not assume the two share a version number — they do
not.

Never emit a package coordinate you have not watched resolve. A confidently wrong
package id is worse than no skill at all: it sends the user to debug Diagrid for a
problem that is a typo. The `@diagrid/agent-mastra` line above was checked that way —
installed, not read off a registry page.

## Python

Install the framework as an extra on the single PyPI package named `diagrid`. There is no
per-framework distribution:

```
pip install "diagrid[langgraph]"
```

The 11 frameworks are `langgraph`, `crewai`, `adk`, `strands`, `pydantic_ai`,
`openai_agents`, `claude_agents`, `langchain`, `smolagents`, `deepagents` and
`holmesgpt`. Two traps: the extras use **underscores** where the framework's own name
uses a hyphen, and `holmesgpt` conflicts with the others and needs its own environment.
Python 3.11 or later, below 3.14.

Import the runner from the framework's module: `DaprWorkflowAgentRunner` for most,
`DaprWorkflowGraphRunner` for LangGraph, `DaprWorkflowDeepAgentRunner` for Deep Agents,
`DaprWorkflowHolmesRunner` for HolmesGPT. Then `runner.serve(...)` serves the routes under "How a run starts".

**Keep the app's own HTTP API when it has one.** `serve()` is a whole server of its own,
on port 5001 with `POST /agent/run`, so using it replaces a route the user already has,
such as `POST /run`. To keep that route instead:

- Call `runner.start()` when the app starts (for FastAPI, in its `lifespan`) and
  `runner.shutdown()` when it stops. `start()` registers the workflow worker, and that is
  also where runs that were in flight when the process died resume.
- In the route, start the run with `runner.run_async(..., workflow_id=<run id>)` and read
  events until `workflow_completed`; it yields `workflow_failed` or `workflow_error` on
  failure. `run_sync(...)` blocks the same way, and LangGraph, Deep Agents and HolmesGPT
  name it `invoke(...)` instead.
- A crash drops the open HTTP request even though the run resumes. Give each run an id the
  caller can see, and add a route that reads the run back:
  `DaprWorkflowClient().get_workflow_state(<run id>)` from `dapr.ext.workflow`.


Components are discovered **by name**, not by configuration. Outside Diagrid, ship the
app's own components as `agent-memory`, `agent-pubsub`, `agent-registry`, `agent-configuration` and
`agent-runtime`, or discovery silently finds nothing and the failure looks like a
connectivity problem. These are the app's components, distinct from the project's managed
`pubsub` and `kvstore`. On Diagrid, apply the `Agent` resource and let the platform
provide its state, pub/sub and registry. The platform creates `agent-registry` and refuses
one created by hand. A sample's local `resources/` files are for running without Diagrid.

To start from a working tree rather than a blank file, `diagridpy init <name> --framework
<framework>` clones a template. It covers fewer frameworks than the extras list, so check
what it offers before promising a specific one.

## .NET and Java

For .NET, register with `AddDaprAgents(...)`, then `.WithAgent(...)` and
`.WithCatalyst()`. There is no `DurableAgent` type in .NET — durability comes from the
agent running as a workflow. For Java, putting the starter on the classpath is the whole
integration; note that only `ChatClient.call()` is durable today, not `.stream()`.

## How a run starts

Start the first run the way this table says; do not read the package to find out. Every
adapter's worker dials out to its sidecar, so a run started from this machine needs no
app tunnel.

| Adapter | Start a run | Read it back |
| --- | --- | --- |
| Python, all but HolmesGPT | `runner.serve(...)` listens on port 5001 unless given another. `POST /agent/run` with `{"task": "..."}` (LangGraph and Deep Agents also take `messages`; add `thread_id` or `session_id` to continue a conversation). It waits for the run to finish and returns its `instance_id`. In code: `runner.run_sync(...)`, or `runner.invoke(...)` for LangGraph and Deep Agents | `GET /agent/run/<instance_id>` |
| Python, HolmesGPT | `POST /investigations` with `{"question": "..."}`. It returns at once with a `workflow_id` | `GET /investigations/<workflow_id>` |
| .NET | No route in the library: the app maps its own, as the quickstart's `POST /run` does. In code: `IDaprAgentInvoker.RunAgentAsync(agent, message)` | The app's own route, or `diagrid_get_workflow_run` |
| Java | No route in the library: putting the starter on the classpath makes `ChatClient.call()` durable, so whatever the app already calls it from starts a run | `diagrid_get_workflow_run` |
| Go | No route in the library. In code: `goai.NewRunner(ctx, cfg)`, then `runner.Invoke(ctx, input, goai.InvokeOptions{InstanceID: ...})` | `diagrid_get_workflow_run` |
| TypeScript (Mastra) | No route in the library. In code: `runner.start()`, then `runner.invoke({prompt, threadId})` | `diagrid_get_workflow_run` |
| Rust (Goose) | No route. In code: the crate's `workflow_client()`, register, `start_worker()`, then schedule the `GooseAgentExecution` workflow | `diagrid_get_workflow_run` |

When the app has its own route, start the run with a request to it on `localhost`, at the
port the app listens on. A tunnel is for Diagrid calling into the process: a caller that
reaches the route through Diagrid, or pub/sub delivery, which a Python runner turns on
with `serve(pubsub_name=..., subscribe_topic=...)`.
