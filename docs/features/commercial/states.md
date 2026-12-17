---
title: Commercial — states
owner: TBD
sources:
  - apps/commercial/models.py
  - apps/commercial/views/subscriptions.py
verified: 1fe89846
status: current
---

# Commercial — states

## ServiceSubscription lifecycle

```mermaid
stateDiagram-v2
    [*] --> requested
    requested --> pending : approve
    pending --> paid : pay
    paid --> expired : expire
    expired --> requested : renew
    requested --> [*] : cancel / hard-delete
```

| Transition | Trigger | Guard | Code |
|---|---|---|---|
| `requested → pending` | Approve subscription | Staff approval | `ApproveSubscriptionView` (`apps/commercial/views/subscriptions.py`) |
| `pending → paid` | Pay invoice | Invoice paid | Subscription create/pay flow |
| `paid → expired` | Time expiry | `valid_until` passed | System / renewal flow |
| `expired → requested` | Renew | New subscription | `RegenerateInvoiceView` / `SubscriptionCreateView` |
| `requested → [*]` | Cancel | Active subscription | `SubscriptionCancelView` |

Soft delete: cancelling a subscription sets `record_active=False`; permanent removal uses `*HardDeleteView`.

## Invoice states

No explicit status enum found; an invoice is created at subscription and may be cancelled (`CancelInvoiceView`) or reissued (`RegenerateInvoiceView`).

## Findings

- `InvoiceItem` has no soft delete (intentional: transactional line item), while its parent `Invoice` is soft-deleted — consistent with `AGENTS.md`.

## Open questions

| Question | Owner | Status |
|---|---|---|
| What automatically moves `pending → paid` (signal vs. view) | `commercial-team` | `TBD` |
| Who runs `paid → expired` expiry and on what schedule | `commercial-team` | `TBD` |
