---
name: find-implicit-state-machines
description: Find the implicit state machines in an app - state that moves through phases (loading, editing, syncing, paid, retrying) but is stored as loose booleans, nullable fields, status strings or step counters, with its transitions spread across handlers, effects and services. Report each machine with its states, transitions, the impossible states the current code allows, and a proposed explicit model. Use when the user asks to find implicit or hidden state machines, audit state handling, find impossible states, or map an app's lifecycles. Report only; do not change code unless the user asks.
license: MIT
metadata:
  author: Gabriel Bacha
  homepage: https://github.com/gabrielbacha/skills
---

# Find implicit state machines

An implicit state machine is state that has a fixed set of phases and rules for moving between them, but the code does not name the phases or the rules in one place. Typical signs: three booleans that must never be true together, a `status` string compared in ten files, or a field that is `null` "until the upload finishes".

The goal is a map of these machines, so the user can see where bugs from impossible or missing transitions can occur, and decide which machines to make explicit.

## Scope

- Default scope is the whole repository of the current working directory. If the user names a folder, feature or file, use only that.
- Skip tests, generated code, vendored code, build output and migrations (read migrations only to learn the values of a status column).
- This is an audit. Do not edit code. After the report, offer to refactor the machines the user picks.

## Step 1: Learn the app

Read the README, the package or project file, and the top-level folders. Find out the language, the framework, the state tools (React state, Redux, Zustand, Pinia, signals, XState, Swift `@State`, Kotlin `StateFlow`, Rails models, and so on) and the data store. Note any explicit state machines that already exist, so you do not report them as implicit and so you can recommend the same pattern.

For a large repository, split the search by area (frontend, backend, workers, mobile) and use Explore subagents in parallel. Give each subagent the signal list below and ask for file:line evidence.

## Step 2: Search for signals

Look for each of these patterns. Each is a lead, not a finding. Confirm a lead by reading the code around it.

1. **Boolean clusters.** Two or more flags on the same object or component that describe one lifecycle: `isLoading`, `isError`, `isSuccess`, `isSubmitting`, `isOpen`, `hasFetched`, `isConnected`, `isRetrying`. Ask: which combinations are impossible, and does anything stop them?
2. **Status strings and number codes.** A field such as `status`, `state`, `phase`, `stage`, `step`, `mode` or `kind` that holds string literals or integers, especially when the values are not declared in one enum or union type. Grep for comparisons such as `status === '`, `status == "`, `case "`, `when :`.
3. **Nullable fields that imply a phase.** Fields that are `null` or `undefined` before some event and set after it: `startedAt`, `completedAt`, `cancelledAt`, `error`, `result`, `token`, `paidAt`, `deletedAt`. Several such fields on one record often form a machine (`draft`, `submitted`, `approved`, `rejected`).
4. **Step indices and wizards.** `currentStep`, `stepIndex`, `page` with `next` and `back` handlers, and guards such as `if (step === 2 && !hasAddress)`.
5. **Database status columns.** Columns with a fixed value set (`order.status`, `subscription.state`, `job.state`). Find every place that writes the column: API handlers, background jobs, webhooks, cron tasks, admin scripts, SQL. Writes from many places with no shared guard are a strong signal.
6. **Effect and callback chains.** `useEffect`, watchers, observers or listeners that react to one flag by setting another flag, so the sequence of phases exists only as a chain of side effects.
7. **Lifecycles of external resources.** WebSocket or network connections, audio and video players, file uploads, payments, OAuth flows, background sync, timers, retry loops with counters and backoff, polling.
8. **UI modes.** Modals, editors with view, edit and saving modes, drag and drop, selection modes, optimistic updates with rollback, offline and online modes.
9. **Implicit state in other places.** URL and query parameters, route names, local storage keys, cookies, CSS classes toggled to show a phase, and server session fields.

## Step 3: Model each machine

For each confirmed machine, write down:

- **Name and owner.** A short name ("Checkout payment", "Editor save cycle") and the module that owns most of the state.
- **State storage.** Each variable, field or column that holds a part of the state, with file:line.
- **States.** The named phases, including those the code only implies. Give each one the variable values that represent it.
- **Transitions.** For each move: the event or trigger, the source state, the target state, any guard, and the file:line where it happens.
- **Impossible states the code allows.** Combinations of values that the types or storage permit but that have no meaning, for example `isLoading && error !== null`, or `status = 'shipped'` with `paidAt = null`. Say whether you found code that could produce one.
- **Missing or unsafe transitions.** Events that the code does not handle in some state (a cancel during upload, a second click during submit, a webhook that arrives before the redirect, a late response after unmount), transitions with no guard, and states with no way out.
- **Concurrency and ordering risk.** Writes from more than one process or tab, race conditions between async results, and retries that can run twice.
- **Risk.** High, medium or low, with one sentence of reason. High means the code can reach a wrong state today or the state controls money, data loss, security or user-visible errors.

Do not guess. If you cannot confirm a transition or a risk from the code, mark it "unconfirmed" and say what you would need to check.

## Step 4: Recommend an explicit model

For each machine, propose the smallest change that makes the states explicit. Prefer, in this order:

1. A single discriminated union, enum or sealed type for the state, so that impossible combinations cannot be written (for example `{ status: 'error', error: Error }` in TypeScript).
2. One transition function or reducer that holds every allowed move and rejects the others.
3. For database state, one service function or a database constraint (check constraint, trigger or conditional `UPDATE ... WHERE status = 'x'`) that owns the writes.
4. A state machine library (XState, a Rails state machine gem, and so on) only when the machine has many states, nested or parallel states, or timers, or when the project already uses one.

Show the proposed type or transition table and one call site after the change. Keep the existing behavior, except where you mark a transition as a bug fix.

## Output

Write the report in chat, unless the user asks for a file. Use this order:

1. **Summary table**, highest risk first:

   | # | Machine | Where | States | Storage | Impossible states possible | Risk |
   |---|---------|-------|--------|---------|----------------------------|------|

2. **One section per machine** with the fields from step 3, a Mermaid `stateDiagram-v2` diagram of the states and transitions as the code works today, and the recommendation from step 4. Mark unsafe or missing transitions in the diagram with a note.
3. **Explicit machines already present**, in one short list, so the user sees that you checked them.
4. **Leads you rejected**, in one short list with the reason, when that helps the user trust the result.

End with a question: which machines should you make explicit first. Recommend an order based on risk and the size of the change.
