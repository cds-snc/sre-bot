# Queue

The work queue's operator control plane. The queue itself is a hosting contract, not this package:
`contracts.queue` holds the `QueueService` Protocol, the message envelope (`QueueMessage`, CloudEvents
1.0 attribute names, no entity data), the transactional `Outbox` and the handler registry;
`infrastructure/queue/` holds the SQS adapters, the in-memory fakes, the `[queue]` settings, the
consumer host and the outbox relay (decisions/reliability.md, Queuing and Outbox).

A feature uses the queue in two steps, both through `contracts.queue`:

1. Produce: add `Outbox.entry(message)` to the `write_atomically` batch that records the change, then
   call `Outbox.flush` with the same writes after the commit (in an HTTP route, as a background task).
   The message id is deterministic, `<intent>:<subject id>`, so a retried request writes no second entry.
2. Consume: return the handler of each message type from the `register_queue_handlers` hook, with a
   claim prefix `<feature>:<intent>`. The host claims each message before the handler runs, so a
   handler only re-fetches the entity, checks it may act, acts, and returns `OperationResult`
   (`TRANSIENT_ERROR` with `retry_after` holds the message that long). The template is
   `tests/unit/infrastructure/queue/test_queue_consumer_template.py`.

Nothing polls until `[queue] enabled` is true; until then producers' entries wait in the outbox.

- `api.py`: `ADMIN_PERMISSION`, `queue.admin`, declared by `register_permissions` (role, write, not
  privileged), so the route answers 403 to everyone until a role grants it.
- `entrypoints/http_admin.py`: mounted by `register_routes` under the `queue-admin` tag. Every attempt
  that reaches the redrive is one audit event, `queue.dead_letter.redrive`, applied or refused.

  | Method | Path | Does |
  | --- | --- | --- |
  | POST | `/api/v1/admin/queue/redrive` | Moves the dead letters back to the work queue (202 with the move task's handle; 409 while a move runs; 400 when SQS refuses the request) |

## Classification

generic

## Feature consumers

- planned: TASK-165.2.5
