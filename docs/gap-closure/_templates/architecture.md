# <Module Name> — Architecture

> Template. See `RULES.md` §4 for the data-flow documentation requirement this file exists to satisfy, and `modules/08-cash-management/architecture.md` for a worked example.

## 1. System context

<Where this module sits relative to the rest of the platform. What calls into it, what it calls into. A short paragraph plus the table below.>

| Relationship | Module | Nature |
|---|---|---|
| Blocked by | <Module N> | <e.g. "needs Branch to exist to validate/debit against"> |
| Blocks | <Module N> | <e.g. "TransportationExpense can't be paid until this module's fund-validation exists"> |
| Reads from | <Module N> | <what data> |
| Writes to / triggers | <Module N> | <what data/event> |

## 2. Data model

<List the models this module owns, their key fields, and their relationships to models in other apps. A short table is fine — full field lists belong in the Thosmamis/Freightbase source, not duplicated here. Focus on relationships and anything non-obvious.>

| Model | Key fields | FKs to other apps |
|---|---|---|
| <Model> | <fields that matter for understanding behavior, not an exhaustive list> | <app.Model> |

## 3. Data flow maps

<One block per significant operation this module performs, using the exact template from RULES.md §4. Add a new block every time a phase introduces or materially changes an operation — this section should grow over the life of the module, not just be written once at the start.>

### <Operation name>
- **Source**:
- **Used by / read by**:
- **Altered by / written to**:
- **Final destination**:
- **Tenant isolation check**:

## 4. Multi-tenancy considerations

<Anything specific to this module about tenant scoping beyond the default (schema isolation handles most of it automatically). E.g. shared-schema models (like billing.Subscription or reports.ReportJob) need an explicit tenant FK and explicit filtering — call that out here if it applies.>

## 5. Known architectural decisions & trade-offs

<Anything decided during design that a future reader would otherwise have to reverse-engineer — e.g. "GenericForeignKey chosen over three separate FKs for X because Y" or "kept Thosmamis's hardcoded 4-stage approval chain rather than making it tenant-configurable, because Z (see prd.md §2 scope)".>
