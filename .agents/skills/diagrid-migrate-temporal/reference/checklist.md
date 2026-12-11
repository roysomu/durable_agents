# Temporal Java port: checklist

Run this on every ported workflow before calling it done. **If any line is true, the
port fails.** Fix it, or record it in `DAPR_MIGRATION.md` as an open item that a person
has accepted. Each line names the concept-map row behind it ([concept-map.md](concept-map.md)).

A port that compiles and passes its happy-path test can still fail here: most of these
change behaviour only when something goes wrong.

## Suspension and compensation

- [ ] **C01** `await()` is called inside a `try` whose `catch` names `Exception`,
  `RuntimeException` or `Throwable`. Catch `TaskFailedException` instead, which also
  covers an event timeout. A broad catch that schedules work leaves the workflow stuck
  in RUNNING; one that swallows the exception completes it with steps skipped. (T21)
- [ ] **C02** `await()` is called inside a `finally` block. The workflow gets stuck in
  RUNNING. (T21)
- [ ] **C03** Compensations do not run in reverse order of the steps they undo, or a
  compensation runs for a step that never completed, unless the original registered it
  before the step on purpose. (T21)
- [ ] **C04** A compensation is started without `await()`. The compensations then run
  in parallel after the workflow has already finished, and a failed compensation never
  shows in its status. (T21)

## Retries and timeouts

- [ ] **C05** An activity call has no `WorkflowTaskOptions` with a retry policy, where
  the Temporal original relied on the default retry. A child workflow is the opposite:
  Temporal does not retry it by default, so a policy the original did not set changes
  behaviour. (T04, T17)
- [ ] **C06** A retry policy leaves `setMaxNumberOfAttempts` unset, or sets it to `0`
  to mean "unlimited". (T04)
- [ ] **C07** Temporal's unlimited attempts became a large number with no
  `setRetryTimeout`, so retries can run for days. (T04)
- [ ] **C08** A `setDoNotRetry` list or a non-retryable `ApplicationFailure` was dropped
  instead of moved into a `WorkflowTaskRetryHandler`, or the handler has side effects:
  it runs again on every replay. (T05)
- [ ] **C09** A start-to-close or schedule-to-close timeout was dropped, and the activity
  has no deadline of its own. (T06)
- [ ] **C10** A heartbeat was dropped without a manual-review note. (T07)

## Determinism

- [ ] **C11** Workflow code reads the clock, random numbers, UUIDs, environment
  variables, files or the network directly. Use `ctx.getCurrentInstant()`,
  `ctx.newUuid()`, or an activity. (T20)
- [ ] **C12** Workflow code starts a thread or an executor task. Use `ctx.allOf` or
  `ctx.anyOf`. (T10)
- [ ] **C13** Workflow code logs through a logger other than `ctx.getLogger()`. (T27)
- [ ] **C14** A `Workflow.getVersion` branch has no matching `ctx.isPatched` name. (T19)

## Messages

- [ ] **C15** An event wait has no timeout, and nobody decided it should wait forever.
  (T09)
- [ ] **C16** A query handler was dropped and no custom status field replaces it. (T14)
- [ ] **C17** An update handler was dropped without a manual-review note. (T15)

## Contract and cut-over

- [ ] **C18** The port changes an external API, an event name or a payload shape without
  the user's approval.
- [ ] **C19** An activity with an external write has no idempotency key. Use the instance
  ID plus a step name, so a retry does not write twice.
- [ ] **C20** The plan moves running Temporal workflows to Dapr. Their histories cannot
  be imported: drain them on Temporal instead. (T36)
- [ ] **C21** The ported workflow has no integration test that checks the activity order
  and the result on a real sidecar. (T34)
- [ ] **C22** A `CancellationScope` with cleanup was dropped without a cancel event, so a
  stopped workflow never runs its cleanup or compensation. (T22)
- [ ] **C23** Workflow code throws something other than a failure the original meant to
  end the workflow with. Temporal retried that workflow task; Dapr fails the workflow.
  (T39)
