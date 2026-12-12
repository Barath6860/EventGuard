# 13. Webhook Security — HMAC Verification

## Goal and setup

Show that EventGuard checks the sender's shared key and the integrity of the exact request bytes before storing a payment. Sign in, choose **Testing Lab → Webhook Security — HMAC Verification**, select a subtest and click **Run demonstration**. Expand **Expected versus observed** and **HTTP evidence**. For accepted events, open **Generated events** and the event drawer. Confirm the actual worker delivery and the order and receipt counts.

[Native and Docker setup, protocol, and a manual Python signer](../milestone-17c-hmac.md).

| Subtest | Expected proof |
| --- | --- |
| Valid signature | Intake 202, followed by delivery, one order and one receipt |
| Missing signature | 401, zero stored events and attempts |
| Invalid signature | Incorrect key yields 401 and no database side effects |
| Tampered payment amount | Changing 1500 to 2500 after signing returns 401 |
| Expired timestamp | A valid HMAC outside the maximum age returns 401 |
| Future timestamp | A valid HMAC beyond the clock tolerance returns 401 |
| Signed duplicate | Three 202 responses for the original, exact replay and freshly signed replay. One event, one delivery attempt, one order and one receipt. |
| Signed invalid envelope | 422 from ordinary schema validation after authentication, with no event |
| Signed conflicting content | 202 then 409. Original amount, event, order and receipt are preserved. |

## How to explain it in an interview

- **Why authenticate before JSON and SQLAlchemy?** Malformed unsigned requests receive one authentication error. They cannot enter the durable queue and never create a database session.
- **Why can an exact replay still authenticate?** The signed timestamp can still be fresh. Intake idempotency limits the duplicate business effect.
- **Why does a signed conflict get 409?** The signer is trusted to send messages, but changing the content of an existing event key is still a conflict.
- **Does a valid signature prove payment?** It proves knowledge of the shared key for this exact message. A key holder can sign an invented event, and separate provider keys would be needed to distinguish signers.

For raw HTTP checks, see [Docker gateway evidence](../milestone-17c-evidence/gateway-auth.json). It includes duplicate headers, modified body bytes and malformed JSON with and without valid authentication. For the completed demonstrations, see [Chrome run data](../milestone-17c-evidence/security/chrome-results.json).

## Verified results

| Case | Intake HTTP | Events | Attempts | Orders | Receipts |
| --- | --- | ---: | ---: | ---: | ---: |
| valid | 202 | 1 | 1 | 1 | 1 |
| missing | 401 | 0 | 0 | 0 | 0 |
| invalid signature | 401 | 0 | 0 | 0 | 0 |
| tampered | 401 | 0 | 0 | 0 | 0 |
| expired | 401 | 0 | 0 | 0 | 0 |
| future | 401 | 0 | 0 | 0 | 0 |
| duplicate | 202, 202, 202 | 1 | 1 | 1 | 1 |
| invalid payload | 422 | 0 | 0 | 0 | 0 |
| conflict | 202, 409 | 1 | 1 | 1 | 1 |

[Scoped read-only PostgreSQL evidence, including event and run IDs](../milestone-17c-evidence/security-sql.json) · [Docker Chrome capture](../milestone-17c-evidence/security/webhook_security_valid.png)
