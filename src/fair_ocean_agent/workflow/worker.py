"""Worker loop: claim a task, dispatch to a registered handler, mark
complete/fail. TASK_HANDLERS is intentionally empty in Milestone 1 -- no
source adapters or extraction/mapping/validation logic exist yet. Claiming a
task with no registered handler is treated as a real failure (goes through
the normal retry -> manual_review_required path) rather than silently
succeeding, so the queue mechanics are exercised honestly end-to-end ahead
of Milestone 2+ wiring in real handlers.
"""
from __future__ import annotations

import faulthandler
import signal
import threading
from contextlib import contextmanager
from typing import Callable, Iterator

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from fair_ocean_agent.clock import utcnow

from fair_ocean_agent.database.enums import TaskStatus, TaskType
from fair_ocean_agent.database.models import Task
from fair_ocean_agent.llm.base import LLMUnreachableError
from fair_ocean_agent.logging_setup import get_logger, log_context
from fair_ocean_agent.workflow.task_queue import (
    TaskDeferred,
    claim_next_task,
    complete_task,
    defer_task,
    fail_task,
    mark_running,
    send_to_manual_review,
)

logger = get_logger(__name__)

TaskHandler = Callable[[Session, Task], None]

TASK_HANDLERS: dict[TaskType, TaskHandler] = {}

# Per an explicit, urgent user request: RateLimitedClient already retries
# a single request on 429 with backoff (sources/base.py), but that's
# entirely per-call -- nothing tracked repeated 429s ACROSS separate
# tasks, so a genuinely rate-limited/blocked source (confirmed live:
# OpenAlex, 182 real DISCOVER_IDENTIFIERS failures in one run, all the
# same "429 Too Many Requests") just kept getting hit again on every
# subsequent task pulled from a queue thousands deep, for as long as
# --until-empty kept going -- exactly the sustained hammering that risks
# an actual IP ban, not just wasted time. 5 was chosen as "clearly not
# a coincidental blip mixed in with real successes" while still stopping
# fast -- a handful of scattered 429s recovered by retry are normal and
# reset this counter; five in a row means the block is real and ongoing.
DEFAULT_MAX_CONSECUTIVE_RATE_LIMIT_FAILURES = 5


def is_rate_limit_error(exc: BaseException) -> bool:
    return isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429


# Grace period after the task time limit before the hard backstop below
# kills the whole process.
HARD_TIME_LIMIT_GRACE_SECONDS = 300


class TaskTimeLimitExceeded(BaseException):
    """Raised inside a handler when its task runs past the worker's time
    limit. A BaseException, not an Exception, so a handler's own broad
    `except Exception` (several log a per-section failure and carry on)
    cannot swallow it and keep the stuck task going."""


@contextmanager
def _task_time_limit(seconds: int | None) -> Iterator[None]:
    """Found live: GPU extraction shards sat for 9h and 24h+ on a single
    paper with no log output and no error, holding the GPU the whole time.
    Two layers, so a stuck task is bounded wherever it is stuck:

    - SIGALRM at `seconds` raises TaskTimeLimitExceeded in the handler.
      That interrupts pure-Python loops (pypdf) and blocking I/O.
    - faulthandler, HARD_TIME_LIMIT_GRACE_SECONDS later, dumps every
      thread's stack to stderr and exits the process. That runs on its own
      C thread, so it fires even when the main thread is stuck inside C
      code that never returns to Python (e.g. a runaway regex). The task
      is left 'running'; release-stale-claims or the merge recovers it,
      and the dumped stack shows where it was stuck.

    Only works on the main thread of a platform with SIGALRM; elsewhere it
    is a no-op (with a warning), never an error."""
    if not seconds:
        yield
        return
    if not hasattr(signal, "SIGALRM") or threading.current_thread() is not threading.main_thread():
        logger.warning("task time limit not enforced: needs SIGALRM on the main thread")
        yield
        return

    def on_alarm(signum, frame):
        raise TaskTimeLimitExceeded(f"task exceeded the {seconds}s time limit")

    previous = signal.signal(signal.SIGALRM, on_alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    faulthandler.dump_traceback_later(seconds + HARD_TIME_LIMIT_GRACE_SECONDS, exit=True)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        faulthandler.cancel_dump_traceback_later()


def is_llm_unreachable_error(exc: BaseException) -> bool:
    """True if exc, or anything it was raised from, is an
    LLMUnreachableError -- handlers sometimes re-raise LLM errors wrapped
    in their own. Found live: a vLLM server died partway through a GPU
    shard and the worker kept claiming papers, failing each one 3 times
    in seconds with "connection refused" -- 532 papers sent to manual
    review that had nothing wrong with them."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, LLMUnreachableError):
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


def run_worker(
    session: Session,
    worker_id: str,
    max_tasks: int | None = None,
    until_empty: bool = False,
    task_types: list[TaskType] | None = None,
    max_consecutive_rate_limit_failures: int | None = DEFAULT_MAX_CONSECUTIVE_RATE_LIMIT_FAILURES,
    task_time_limit_seconds: int | None = None,
    progress_every: int = 0,
) -> dict[str, int | str | None]:
    """Process tasks until `max_tasks` is reached, the queue is empty (if
    until_empty), or neither limit is set (processes exactly one task).
    Returns a summary count. Each task is committed individually so a crash
    mid-loop only loses at most the in-flight task's progress, not prior
    completions.

    `task_types` restricts claiming to just those types (see
    claim_next_task) -- per an explicit user request: a machine that can
    only run the CPU-only discovery stage well (no local GPU worth
    running EXTRACT_TEXT_FACTS's LLM calls on) needs a way to run a
    worker that will never claim one, rather than relying on the queue
    happening to be empty of them.

    `max_consecutive_rate_limit_failures` stops the whole loop (not just
    the one task) once that many task failures IN A ROW were caused by a
    429 -- reset to zero by any completed task or any failure NOT caused
    by a 429, so this only fires on a genuinely sustained block, never on
    a few real successes with occasional retried-and-recovered 429s mixed
    in. None disables this (e.g. for tests that want the old unconditional
    behavior).

    `task_time_limit_seconds` caps how long one task may run (see
    _task_time_limit). A task over the limit goes straight to manual
    review rather than being retried: a paper that hangs once almost
    always hangs again, and each retry would cost the full limit. None or
    0 means no limit.

    `progress_every` (2026-12-09): print one line to stdout after every
    Nth completed task -- completed so far in this run and roughly how
    many are left. The queue is counted once at the start; "left" is that
    count minus what this run completed or set aside, so printing costs
    nothing. Retries and tasks queued during the run make it approximate.
    0 turns it off.

    2026-12-12: studies (DISCOVER_IDENTIFIERS) are counted apart from
    everything else. Found live: each finished study queues follow-up
    tasks (component settle checks, which defer and come back, then
    MAP_FAIRE), so the all-task count at the next job's start was barely
    lower than the last job's start, and it looked as if progress was
    lost. The line is printed after every Nth finished study; when no
    study is queued (later stages) it falls back to every Nth task."""
    main_type = TaskType.DISCOVER_IDENTIFIERS.value
    studies_at_start = 0
    others_at_start = 0
    set_aside = 0
    studies_done = 0
    studies_set_aside = 0
    others_done = 0
    if progress_every > 0:
        count_q = (
            select(Task.task_type, func.count())
            .where(Task.status.in_((TaskStatus.PENDING.value, TaskStatus.RETRY_PENDING.value)))
            .group_by(Task.task_type)
        )
        if task_types is not None:
            count_q = count_q.where(Task.task_type.in_([t.value for t in task_types]))
        by_type = dict(session.execute(count_q).all())
        studies_at_start = by_type.get(main_type, 0)
        others_at_start = sum(n for t, n in by_type.items() if t != main_type)
        print(
            f"[{utcnow():%Y-%m-%d %H:%M}] progress: {studies_at_start:,} studies to discover and "
            f"{others_at_start:,} other tasks queued at start",
            flush=True,
        )
    processed = 0
    completed = 0
    failed = 0
    deferred = 0
    consecutive_rate_limit_failures = 0
    stopped_reason: str | None = None

    while True:
        if max_tasks is not None and processed >= max_tasks:
            break

        task = claim_next_task(session, worker_id=worker_id, task_types=task_types)
        session.commit()
        if task is None:
            if until_empty or max_tasks is None:
                break
            break

        with log_context(task_id=task.task_id, study_id=task.study_id):
            processed += 1
            mark_running(session, task)
            session.commit()

            handler = TASK_HANDLERS.get(TaskType(task.task_type))
            try:
                if handler is None:
                    raise NotImplementedError(
                        f"No handler registered for task type {task.task_type} "
                        "(source adapters / extraction land in later milestones)"
                    )
                with _task_time_limit(task_time_limit_seconds):
                    handler(session, task)
                complete_task(session, task)
                completed += 1
                consecutive_rate_limit_failures = 0
                logger.info("task completed")
                if task.task_type == main_type:
                    studies_done += 1
                else:
                    others_done += 1
                if progress_every > 0:
                    if studies_at_start:
                        due = task.task_type == main_type and studies_done % progress_every == 0
                    else:
                        due = completed % progress_every == 0
                    if due:
                        left = max(studies_at_start - studies_done - studies_set_aside, 0)
                        print(
                            f"[{utcnow():%Y-%m-%d %H:%M}] progress: {studies_done:,} studies done this run, "
                            f"{studies_set_aside:,} set aside, about {left:,} studies left; "
                            f"{others_done:,} follow-up tasks done (other tasks set aside: "
                            f"{set_aside - studies_set_aside:,})",
                            flush=True,
                        )
            except TaskTimeLimitExceeded as exc:
                session.rollback()
                send_to_manual_review(session, task, error=str(exc))
                failed += 1
                set_aside += 1
                studies_set_aside += task.task_type == main_type
                consecutive_rate_limit_failures = 0
                logger.warning("task stopped: %s -- sent to manual review", exc)
            except TaskDeferred as exc:
                session.rollback()
                defer_task(session, task, reason=str(exc), retry_after_seconds=exc.retry_after_seconds)
                deferred += 1
                logger.info("task deferred: %s", exc)
            except Exception as exc:  # noqa: BLE001 - task-level isolation is intentional
                if is_llm_unreachable_error(exc):
                    # Not this paper's fault: put it back unattempted and
                    # stop, leaving the rest of the queue pending for a
                    # run with a working server.
                    session.rollback()
                    defer_task(session, task, reason=str(exc), retry_after_seconds=0)
                    deferred += 1
                    session.commit()
                    stopped_reason = (
                        f"the LLM server is not reachable ({exc}) -- stopping instead of failing every remaining "
                        "task. Check the LLM server log, then rerun; nothing was counted as a failed attempt."
                    )
                    logger.warning(stopped_reason)
                    break
                # A failure partway through a flush (e.g. an IntegrityError)
                # leaves the session's transaction in a "pending rollback"
                # state -- any further operation on it, including fail_task's
                # own attribute writes, raises PendingRollbackError unless
                # rolled back first. This also correctly discards whatever
                # partial, uncommitted work the handler did before failing;
                # the idempotency guards in workflow/handlers.py are what
                # make redoing the safe parts on retry non-duplicating.
                session.rollback()
                fail_task(session, task, error=str(exc))
                failed += 1
                if task.status != TaskStatus.RETRY_PENDING.value:
                    set_aside += 1
                    studies_set_aside += task.task_type == main_type
                logger.warning("task failed: %s", exc)
                if is_rate_limit_error(exc):
                    consecutive_rate_limit_failures += 1
                else:
                    consecutive_rate_limit_failures = 0
            session.commit()

        if (
            max_consecutive_rate_limit_failures is not None
            and consecutive_rate_limit_failures >= max_consecutive_rate_limit_failures
        ):
            stopped_reason = (
                f"{consecutive_rate_limit_failures} consecutive tasks failed with 429 Too Many Requests -- "
                "stopping to avoid hammering a source that's actively rate-limiting/blocking this machine. "
                "Wait a while before retrying."
            )
            logger.warning(stopped_reason)
            break

        if not until_empty and max_tasks is None:
            break

    return {
        "processed": processed,
        "completed": completed,
        "failed": failed,
        "deferred": deferred,
        "stopped_reason": stopped_reason,
    }
