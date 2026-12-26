---
title: Commercial — flows
owner: TBD
sources:
  - apps/commercial/views/subscriptions.py
  - apps/commercial/views/invoices.py
  - apps/commercial/views/certificates.py
verified: 7d34c59a
status: current
---

# Commercial — flows

## Subscribe and pay a service

```mermaid
sequenceDiagram
    participant C as Customer
    participant D as Dashboard
    participant S as ServiceSubscription
    participant I as Invoice
    participant H as Huey

    C->>D: Create subscription (requested)
    D->>S: Create record (record_active=True)
    D->>I: Create invoice (auto amount)
    D->>H: Enqueue PDF + email tasks
    C->>D: Pay
    D->>I: Mark paid
    D->>S: Transition requested → pending → paid
    D->>Certificate: Issue certificate PDF
    H-->>C: Delivery email with PDF
```

> Inferred: the diagram shows the happy path; failure (payment decline, PDF task failure) is handled by the retry/cancel views (`RetryInvoicePdfView`, `SubscriptionCancelView`) but is not drawn here.

## Failure paths and retries

- Invoice PDF generation retry: `RetryInvoicePdfView` (`factura_retry_pdf`).
- Invoice email resend: `ResendInvoiceEmailView` (`factura_resend_email`).
- Certificate email resend: `ResendCertificateEmailView` (`certificado_resend`).
- Subscription cancel: `SubscriptionCancelView` (soft delete).

## Open questions

| Question | Owner | Status |
|---|---|---|
| Whether PDF/email tasks are Huey tasks with retry policy | `commercial-team` | `TBD` |
