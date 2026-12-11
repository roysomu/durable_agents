# Temporal Java to Dapr Java: concept map

Verified against `io.temporal:temporal-sdk` 1.41.1 and `io.dapr:dapr-sdk-workflows`
1.19.1 on 2026-12-01. Every row was read from source. The behaviour in T04, T05, T09
and T21 was also run: Dapr on a `daprd` 1.19.2 sidecar and on Diagrid's
`1.20.0-20261118-catalyst.1`, with the same results, and Temporal on its in-process
test server and on Temporal Server 1.32.2, also with the same results. Row IDs (`T04`, `T21`, …) are stable: the checklist and the migration
report cite them, so never renumber a row.

Fit: ✅ maps one to one · 🟡 needs a pattern rewrite · ❌ no equivalent, needs a person
to decide.

## The four differences that change behaviour silently

Read these before porting anything. A port that compiles and passes its happy-path
test can still be wrong in each of these ways.

1. **Retries are opt-in in Dapr** (T04). Temporal retries every activity by default:
   first interval 1 s, backoff 2.0, max interval 100 s, unlimited attempts. A Dapr
   activity call without `WorkflowTaskOptions` runs once. Every activity call in the
   port needs an explicit retry policy.
2. **Dapr has no activity timeouts** (T06). Temporal Java refuses an activity without
   `StartToCloseTimeout` or `ScheduleToCloseTimeout`. Dapr has neither, so the deadline
   has to move inside the activity.
3. **`await()` suspends by throwing** (T21). Each time the workflow waits, `await()`
   throws an internal `OrchestratorBlockedException`, and a `catch (Exception)`,
   `catch (RuntimeException)` or `catch (Throwable)` around it catches that too. A
   catch block that schedules work, such as Temporal's saga compensation, starts that
   work while nothing has failed, and the workflow then stays RUNNING forever. A catch
   that swallows the exception completes the workflow early with the remaining steps
   never run. `await()` in a `finally` block also leaves the workflow stuck.
4. **Temporal's `Saga` helper does not exist** (T21). Compensation becomes an explicit
   list, run in reverse.

## Authoring

| # | Temporal Java | Dapr Java | Fit | Rule |
| --- | --- | --- | --- | --- |
| T01 | `@WorkflowInterface` + `@WorkflowMethod` on an implementation class | `class X implements Workflow` with `WorkflowStub create()` returning `ctx -> { … }`. Input from `ctx.getInput(T.class)`, output through `ctx.complete(obj)` | ✅ | The workflow method's parameters become one input record. Its return value goes to `ctx.complete` |
| T02 | `@ActivityInterface` with several methods, each with several parameters | One `class Y implements WorkflowActivity` per method, `Object run(WorkflowActivityContext ctx)`, one input | 🟡 | Split each activity interface into one class per method. Pack the parameters into one record. Keep the method name as the registered name |
| T03 | `Workflow.newActivityStub(I.class, options)` then a typed call | `ctx.callActivity(name, input, options, ReturnType.class).await()` | 🟡 | Calls go by name, not by typed stub. Register and call with the same name constant. `registerActivity(Class)`, `registerWorkflow(Class)` and `scheduleNewWorkflow(Class)` use `getCanonicalName()`, which differs from `getName()` for a nested class (`Outer.Inner` against `Outer$Inner`) |
| T04 | `RetryOptions`. Default: 1 s, ×2.0, max 100 s, unlimited attempts | `WorkflowTaskRetryPolicy.newBuilder()…build()` inside `new WorkflowTaskOptions(policy)`. **No policy means one attempt** | 🟡 | Add a policy to every call. `setMaxNumberOfAttempts` and `setFirstRetryInterval` are both required: leaving attempts unset fails with a `NullPointerException` when the call is scheduled, and `setMaxNumberOfAttempts(0)` throws. Temporal's "unlimited" (`0`) needs a large finite number plus a `setRetryTimeout` |
| T05 | `setDoNotRetry(…)`, `ApplicationFailure.newNonRetryableFailure` | A `WorkflowTaskRetryHandler` that returns `false`, reading `ctx.getLastFailure().getErrorType()` or `.isCausedBy(Cls.class)` | 🟡 | Move the non-retryable list into a retry handler. `getErrorType()` returns the fully qualified class name. The handler runs again on every replay, so it must have no side effects. In the workflow, catch `TaskFailedException` and read `getErrorDetails()` |
| T06 | `setStartToCloseTimeout`, `setScheduleToCloseTimeout`, `setScheduleToStartTimeout` | None | ❌ | Put the deadline inside the activity: an HTTP or JDBC client timeout, or a `Future.get(timeout)`. Bound the total with `setRetryTimeout` |
| T07 | `Activity.getExecutionContext().heartbeat(…)`, heartbeat timeout | None | ❌ | Split the activity into smaller ones and keep progress outside. Flag it for manual review |
| T08 | Local activity (`Workflow.newLocalActivityStub`) | A normal activity | 🟡 | Accept one more round trip per call |
| T09 | `@SignalMethod` | `ctx.waitForExternalEvent(name, Duration, T.class)`. The client sends it with `DaprWorkflowClient.raiseEvent` | 🟡 | A signal handler becomes an explicit wait at the point the workflow needs it. Events that arrive early are buffered. Choose a timeout for each wait: when it expires, `await()` throws `TaskCanceledException`, a subclass of `TaskFailedException`, so a saga's `catch (TaskFailedException)` also catches a timed-out wait |
| T10 | Signal handlers that run beside the main code, `Promise.anyOf` | `ctx.anyOf(tasks…)` | 🟡 | Rewrite the concurrent handler as a loop that waits on the next event and the work together |
| T11 | `Workflow.await(() -> condition)` | None | 🟡 | When one signal sets the field the workflow waits on, it becomes one `waitForExternalEvent(name, timeout, T.class)`. Read from source, not run: a second signal overwrites the field in Temporal but the first event wins in Dapr, and a null payload ends the Dapr wait. Anything more complex is a loop over events and a timer |
| T12 | `WorkflowClient.signalWithStart` | None | 🟡 | Schedule the workflow, then raise the event. The event is buffered until the workflow waits for it |
| T13 | `Workflow.newExternalWorkflowStub(…).signal(…)` | None inside the workflow | 🟡 | An activity that calls `DaprWorkflowClient.raiseEvent` |
| T14 | `@QueryMethod` | `ctx.setCustomStatus(obj)`, read with `DaprWorkflowClient.getWorkflowState` | 🟡 | One status document per workflow, updated as the state changes. There is no synchronous query handler |
| T15 | `@UpdateMethod`, update-with-start | None | ❌ | An event plus custom status. Flag it for manual review |
| T16 | `Workflow.sleep`, `Workflow.newTimer` | `ctx.createTimer(Duration)` or `createTimer(ZonedDateTime)` | ✅ | There is no `Instant` overload |
| T17 | `Workflow.newChildWorkflowStub` with `ChildWorkflowOptions` | `ctx.callChildWorkflow(name, input, instanceId, options, T.class)` | ✅ | Temporal does not retry a child workflow by default, so add a retry policy only where the original set one. Parent close policies have no equivalent |
| T18 | `Workflow.continueAsNew(…)` | `ctx.continueAsNew(input, preserveUnprocessedEvents)` | ✅ | Dapr keeps one run per instance ID |
| T19 | `Workflow.getVersion(changeId, min, max)` | `ctx.isPatched(name)`, or versioned registration `registerWorkflow(name, cls, version, isLatest)` | 🟡 | One patch name per `getVersion` branch. Worker build IDs have no equivalent |
| T20 | `Workflow.currentTimeMillis`, `Workflow.randomUUID`, `Workflow.sideEffect` | `ctx.getCurrentInstant()`, `ctx.newUuid()`. No side-effect helper | 🟡 | Anything else non-deterministic moves into an activity |
| T21 | `Saga` with `addCompensation` and `compensate()`, usually in `catch (Exception e)` | No helper | 🟡 | Keep a `List` of compensations and run it in reverse, awaiting each one. Catch `TaskFailedException`, never `Exception`, `RuntimeException` or `Throwable`, and never call `await()` in `finally`. See difference 3 above for what each mistake does. `setParallelCompensation(true)` becomes `ctx.allOf(…).await()`, which fails with `CompositeTaskFailedException`, not a `TaskFailedException`. A compensation the original registers before its step runs is deliberate: keep it |
| T22 | `CancellationScope`, cancel with cleanup | None. Terminate runs no workflow code | ❌ | A "cancel" event the workflow waits for and handles |
| T23 | `WorkflowExecutionTimeout`, `WorkflowRunTimeout` | None | 🟡 | A timer raced against the work with `ctx.anyOf` |
| T24 | Async activity completion (`doNotCompleteOnReturn`, task token) | None | 🟡 | The activity hands the instance ID to the external system, which raises an event. The workflow waits for it |
| T25 | Interceptors, context propagators | None | ❌ | Flag it for manual review |
| T26 | `DataConverter`, `PayloadCodec` | Jackson only. No pluggable converter in the workflow runtime | ❌ | Encryption of payloads needs a manual design, for example encrypting fields inside the activity |
| T27 | `Workflow.getLogger` | `ctx.getLogger()`, silent during replay | ✅ | — |
| T39 | An exception thrown from workflow code. Only `ApplicationFailure` fails the workflow; any other exception fails the workflow task, which Temporal retries. `ApplicationFailure.newFailure(msg, type)` carries a custom type | Any uncaught exception fails the workflow. The failure's error type is always the exception's class name | 🟡 | Code that relied on a stalled, retried workflow task now fails instead: decide per case. A custom failure type becomes an exception class, and clients that match on the type string change |

## Client, operations and testing

| # | Temporal Java | Dapr Java | Fit | Rule |
| --- | --- | --- | --- | --- |
| T28 | Task queue | App ID. One worker per App ID | 🟡 | One App ID per task queue |
| T29 | Namespace | A Dapr namespace, or a Diagrid project | 🟡 | — |
| T30 | Search attributes, memo, list filters | `listInstanceIds` with paging only | ❌ | Keep your own index, written by an activity |
| T31 | Schedules, cron workflows | `NewWorkflowOptions.setStartTime` delays one start. No recurring schedule | 🟡 | The Jobs API, or a workflow that waits on a timer and continues as new |
| T32 | Batch operations | None | ❌ | A script over `listInstanceIds` |
| T33 | `WorkflowIdReusePolicy`, `WorkflowIdConflictPolicy` | `NewWorkflowOptions.setEnforceUniqueInstanceId(true)` throws `WorkflowInstanceAlreadyExistsException` | 🟡 | Temporal's default allows a new run once the old one has closed. `setEnforceUniqueInstanceId(true)` refuses the ID even after the old run has finished, which a port of a fixed-ID start would hit on its second run. To match Temporal, read the state first and schedule only when there is no run or it has finished. That check is not atomic, so two callers can both start; flag it for manual review. Other policies need the same check before scheduling |
| T34 | `TestWorkflowEnvironment`, time skipping, mocked activities, `WorkflowReplayer` | No in-process harness. Integration tests on a real sidecar with `io.dapr:testcontainers-dapr` | 🟡 | Every ported workflow gets one integration test that checks the activity order and the result |
| T35 | Non-determinism detection on replay | Weaker detection | 🟡 | The checklist does the static check |
| T36 | Running workflows | No import of Temporal histories | 🟡 | Drain each workflow type on Temporal and start new instances on Dapr. The plan names the cut-over for each type |
| T37 | Entity workflow: one long-running workflow per entity | A long-running workflow with events, custom status and continue-as-new | 🟡 | Decide per entity. Flag it for manual review |
| T38 | Nexus, worker versioning | None | ❌ | Out of scope |
