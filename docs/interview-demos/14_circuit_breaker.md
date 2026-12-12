# Demo 14 — Circuit Breaker

Use the default three-failure, thirty-second profile for this group. Sign in and open **Testing Lab → Circuit Breaker**. Copy the run's source into the [read-only SQL queries](../milestone-17d-circuit-breaker.md#read-only-sql-for-pgadmin). Each request uses the real signed intake path, worker, receiver and PostgreSQL.

| Subtest | Evidence to inspect |
| --- | --- |
| Normal closed operation | HTTP 200 and one order and receipt while the circuit remains CLOSED. |
| Open after three failures | Three HTTP 503 results, count three, persisted next probe time. |
| Durable pending payments | A new signed payment is accepted with zero attempts. Its drawer identifies circuit waiting. |
| Successful recovery probe | One probe after the allowed time, then the queued payments complete. |
| Failed recovery probe | A real HTTP 503 probe opens a new cooldown. |
| Non-qualifying failures | HTTP 400 and 422 leave the closed circuit unchanged. Two neutral probes each defer the next probe. An HTTP 200 probe closes it. |
| Retry-After integration | Check the saved hold and the later attempt timestamp. |
| Concurrent workers | Scale the isolated Docker worker to two. Observe the single persisted probe while both processes are running. |
| Worker crash and recovery | Restart workers while the circuit is OPEN. When Lab observes the committed probe receipt, abruptly stop only the isolated workers and start them again. Observe ABANDONED and one business effect after recovery. |
| Default breaker retry budget | After six automatic attempts, reserve each manual retry in the event drawer. Verify the ninth reservation is rejected. Inspect the probe timestamps for cooldown pauses. |

The local receiver returns to normal after each run or when a short fault lease expires. Destination isolation is covered with two logical destinations in focused PostgreSQL tests. The deployed stack has one live destination. See the [implementation and runtime evidence](../milestone-17d-circuit-breaker.md).
