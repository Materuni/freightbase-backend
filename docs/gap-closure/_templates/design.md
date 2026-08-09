# <Module Name> — Design

> Template. Written for the developer about to write the code — be specific enough that two different developers would build the same thing from this doc. See `modules/08-cash-management/design.md` for a worked example.

## 1. API surface

| Method | Path | Permission | Purpose |
|---|---|---|---|
| GET | `/api/v1/<resource>/` | `IsAuthenticated, IsTenantMember` | List |
| POST | `/api/v1/<resource>/<id>/<action>/` | `<permission class>` | <what it does, what it validates, what it can reject and why> |

<For every action beyond plain CRUD, describe request/response shape and the specific validation/rejection cases — mirror the level of detail in Module 8's payment-rejection response shape (`error_code`, `available_amount`, `max_payable_amount`) as the standard.>

## 2. State machines

<For any model with a status field that has real transition rules (not just any-value-to-any-value), draw the states and valid transitions. Use this shape:>

```
<state A> --(<action>, requires <permission/condition>)--> <state B>
<state B> --(<action>, requires <permission/condition>)--> <state C>
```

Invalid transitions and their rejection behavior:
- <state> → <state> via <action>: rejected because <reason>, returns <error>

## 3. Business rules & validation

<Every rule that isn't obvious from the model fields alone — approval thresholds, currency handling, rounding, what happens at a boundary condition. If a rule was ported from Thosmamis, cite the source file/line so it can be checked against the original if behavior is ever questioned.>

## 4. Permission matrix

| Action | Owner/Admin | <role> | <role> | Anonymous/other tenant |
|---|---|---|---|---|
| <action> | ✅ | ✅ | ❌ | ❌ (403/404) |

## 5. Edge cases & error handling

<Concurrency, race conditions, partial failures, what happens if a linked record (e.g. the branch, the client) is deleted/inactive mid-flow. This is where "what could go wrong" gets thought through before it's found in production.>

## 6. Reused patterns

<Note explicitly where this module should reuse a pattern/permission class/service from another module rather than reinventing it — e.g. "use Module 1's role-permission layer, don't add a new ad-hoc `_is_admin` check." This is the single most common way scope creeps and inconsistency sneaks in across a two-developer team working in parallel.>
