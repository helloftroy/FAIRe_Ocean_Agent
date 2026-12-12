"""Regression test for a real bug found during Milestone 3 live validation:
a handler failure that leaves the session in SQLAlchemy's "pending
rollback" state (e.g. an IntegrityError mid-flush) used to crash the whole
worker loop, because fail_task() itself needs to write to the session and
that write raised PendingRollbackError before session.rollback() ran.
run_worker must roll back before calling fail_task, so one bad task doesn't
take down the rest of a batch."""
import httpx

from fair_ocean_agent.database.enums import TaskStatus, TaskType
from fair_ocean_agent.database.models import Task
from fair_ocean_agent.llm.base import LLMBackendError, LLMUnreachableError
from fair_ocean_agent.workflow.task_queue import enqueue_task
from fair_ocean_agent.workflow.worker import TASK_HANDLERS, run_worker


def _rate_limit_error() -> httpx.HTTPStatusError:
    request = httpx.Request("GET", "https://api.openalex.org/works/x")
    response = httpx.Response(429, request=request)
    return httpx.HTTPStatusError("429 Too Many Requests", request=request, response=response)


def test_run_worker_recovers_from_integrity_error_without_crashing(db_session):
    def handler_that_violates_a_unique_constraint(session, task):
        # Real DB-level failure (duplicate idempotency_key), not a mocked
        # exception -- this is what actually happens if a handler's flush
        # hits a constraint violation partway through.
        session.add(Task(task_type=TaskType.FETCH_SOURCE.value, idempotency_key=task.idempotency_key))
        session.flush()

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = handler_that_violates_a_unique_constraint
    try:
        task = enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, max_attempts=2)
        db_session.commit()

        summary = run_worker(db_session, worker_id="w1", max_tasks=1)  # must not raise

        assert summary == {"processed": 1, "completed": 0, "failed": 1, "deferred": 0, "stopped_reason": None}
        refreshed = db_session.get(Task, task.task_id)
        assert refreshed.status == TaskStatus.RETRY_PENDING.value
        assert refreshed.last_error  # populated, not lost to the crash

        # the session itself must still be usable afterward
        assert db_session.query(Task).count() == 1
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_task_types_filter_skips_other_queued_types(db_session):
    """Per an explicit user request: a machine with no GPU worth running
    local LLM extraction on needs a way to run a worker that only ever
    processes specific task types -- confirmed here against a queue that
    has BOTH an allowed and a disallowed type queued, not just an empty
    queue of the disallowed type (which would pass even with no filter
    applied at all)."""
    processed_types = []

    def record(session, task):
        processed_types.append(task.task_type)

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = record
    try:
        enqueue_task(db_session, TaskType.EXTRACT_TEXT_FACTS, study_id=None)
        enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None)
        db_session.commit()

        summary = run_worker(db_session, worker_id="w1", until_empty=True, task_types=[TaskType.FETCH_SOURCE])

        assert summary["processed"] == 1
        assert processed_types == [TaskType.FETCH_SOURCE.value]
        remaining = db_session.query(Task).filter_by(task_type=TaskType.EXTRACT_TEXT_FACTS.value).one()
        assert remaining.status == TaskStatus.PENDING.value
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_stops_after_consecutive_rate_limit_failures(db_session):
    """Real live incident: OpenAlex actively rate-limiting/blocking this
    machine produced 182 real DISCOVER_IDENTIFIERS failures, all 429, in
    one --until-empty run against a queue thousands deep -- nothing
    stopped it from continuing to hammer the same blocked source task
    after task. 10 queued, all failing with 429: must stop after exactly
    5 (the default threshold), leaving the rest untouched and pending for
    a later, separated retry once the block has passed."""

    def always_rate_limited(session, task):
        raise _rate_limit_error()

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = always_rate_limited
    try:
        for i in range(10):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, max_attempts=99, idempotency_key=f"rate-limit-test-{i}")
        db_session.commit()

        summary = run_worker(db_session, worker_id="w1", until_empty=True)

        assert summary["processed"] == 5
        assert summary["failed"] == 5
        assert summary["stopped_reason"] is not None
        assert "429" in summary["stopped_reason"]
        still_pending = db_session.query(Task).filter_by(status=TaskStatus.PENDING.value).count()
        assert still_pending == 5
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_rate_limit_counter_resets_on_success(db_session):
    """A handful of scattered 429s recovered by RateLimitedClient's own
    per-request retry, mixed in with real successes, is normal operation
    -- must NOT trip the circuit breaker just because 429s happened at
    all somewhere in the run."""
    calls = {"n": 0}

    def mostly_succeeds_with_occasional_429(session, task):
        calls["n"] += 1
        if calls["n"] % 3 == 0:
            raise _rate_limit_error()

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = mostly_succeeds_with_occasional_429
    try:
        for i in range(9):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, max_attempts=99, idempotency_key=f"rate-limit-reset-test-{i}")
        db_session.commit()

        summary = run_worker(db_session, worker_id="w1", until_empty=True)

        assert summary["processed"] == 9  # never tripped -- ran the whole queue
        assert summary["stopped_reason"] is None
        assert summary["completed"] == 6
        assert summary["failed"] == 3
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_max_consecutive_rate_limit_failures_none_disables_breaker(db_session):
    def always_rate_limited(session, task):
        raise _rate_limit_error()

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = always_rate_limited
    try:
        for i in range(7):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, max_attempts=99, idempotency_key=f"rate-limit-disabled-test-{i}")
        db_session.commit()

        summary = run_worker(
            db_session, worker_id="w1", until_empty=True, max_consecutive_rate_limit_failures=None
        )

        assert summary["processed"] == 7
        assert summary["stopped_reason"] is None
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_stops_when_llm_server_is_unreachable(db_session):
    """Found live: a vLLM server died partway through a GPU shard and the
    worker failed 532 papers 3 times each with "connection refused". The
    first refused connection must stop the worker, put that task back
    with no attempt counted, and leave the rest of the queue untouched."""
    calls = []

    def llm_down(session, task):
        calls.append(task.task_id)
        try:
            raise LLMUnreachableError("test-model: request to http://localhost:8000/v1/chat/completions failed")
        except LLMUnreachableError as exc:
            # handlers sometimes re-raise wrapped in their own error
            raise LLMBackendError("text extraction failed") from exc

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = llm_down
    try:
        for i in range(4):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, idempotency_key=f"llm-down-{i}")
        db_session.commit()

        summary = run_worker(db_session, worker_id="w1", until_empty=True)

        assert len(calls) == 1
        assert summary["processed"] == 1
        assert summary["failed"] == 0
        assert summary["deferred"] == 1
        assert "LLM server is not reachable" in summary["stopped_reason"]
        tasks = db_session.query(Task).all()
        assert all(t.status == TaskStatus.PENDING.value for t in tasks)
        assert all(t.attempt_count == 0 for t in tasks)
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_keeps_going_after_other_llm_errors(db_session):
    """A timeout or invalid JSON is about one paper, not the server -- the
    worker must fail that task normally and move on."""

    def bad_json(session, task):
        raise LLMBackendError("test-model: text extraction returned invalid JSON after retries")

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = bad_json
    try:
        for i in range(3):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, max_attempts=1, idempotency_key=f"bad-json-{i}")
        db_session.commit()

        summary = run_worker(db_session, worker_id="w1", until_empty=True)

        assert summary["processed"] == 3
        assert summary["failed"] == 3
        assert summary["stopped_reason"] is None
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_run_worker_task_time_limit_sends_a_stuck_task_to_manual_review(db_session):
    """Found live: one paper stalled a GPU shard for 24h+. A task past the
    limit must stop, skip its remaining retries, and let the worker carry
    on with the next one -- even when the handler has its own broad
    `except Exception` around the stuck work."""
    import time

    handled = []

    def first_hangs(session, task):
        handled.append(task.idempotency_key)
        if task.idempotency_key == "time-limit-0":
            try:
                while True:
                    time.sleep(0.01)
            except Exception:  # noqa: BLE001 - must not swallow the time limit
                pass

    TASK_HANDLERS[TaskType.FETCH_SOURCE] = first_hangs
    try:
        for i in range(2):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, idempotency_key=f"time-limit-{i}")
        db_session.commit()

        start = time.monotonic()
        summary = run_worker(db_session, worker_id="w1", until_empty=True, task_time_limit_seconds=1)

        assert time.monotonic() - start < 10
        assert handled == ["time-limit-0", "time-limit-1"]
        assert summary["completed"] == 1
        assert summary["failed"] == 1
        stuck = db_session.query(Task).filter_by(idempotency_key="time-limit-0").one()
        assert stuck.status == TaskStatus.MANUAL_REVIEW_REQUIRED.value
        assert "time limit" in stuck.last_error
        done = db_session.query(Task).filter_by(idempotency_key="time-limit-1").one()
        assert done.status == TaskStatus.COMPLETED.value
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_progress_every_prints_completed_and_left(db_session, capsys):
    """2026-12-09: one progress line after every Nth completed task, from a
    count taken once at the start."""
    TASK_HANDLERS[TaskType.FETCH_SOURCE] = lambda session, task: None
    try:
        for i in range(7):
            enqueue_task(db_session, TaskType.FETCH_SOURCE, study_id=None, payload={"i": i})
        db_session.commit()
        summary = run_worker(db_session, worker_id="w1", until_empty=True, progress_every=5)
        assert summary["completed"] == 7
        lines = [l for l in capsys.readouterr().out.splitlines() if "progress:" in l]
        assert "0 studies to discover and 7 other tasks queued at start" in lines[0]
        assert len(lines) == 2
        assert "5 follow-up tasks done" in lines[1]
    finally:
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]


def test_progress_counts_studies_apart_from_the_tasks_they_queue(db_session, capsys):
    """2026-12-12: each finished study queues a follow-up task; the study
    count must still go down by one per study."""
    def discover(session, task):
        enqueue_task(session, TaskType.FETCH_SOURCE, study_id=None, payload={"from": task.task_id})

    TASK_HANDLERS[TaskType.DISCOVER_IDENTIFIERS], saved = discover, TASK_HANDLERS.get(TaskType.DISCOVER_IDENTIFIERS)
    TASK_HANDLERS[TaskType.FETCH_SOURCE] = lambda session, task: None
    try:
        for i in range(6):
            enqueue_task(db_session, TaskType.DISCOVER_IDENTIFIERS, study_id=None, payload={"i": i})
        db_session.commit()
        run_worker(db_session, worker_id="w1", until_empty=True, progress_every=2)
        lines = [l for l in capsys.readouterr().out.splitlines() if "progress:" in l]
        assert "6 studies to discover and 0 other tasks queued at start" in lines[0]
        assert len(lines) == 4  # start + after studies 2, 4, 6
        assert "6 studies done this run, 0 set aside, about 0 studies left" in lines[-1]
    finally:
        TASK_HANDLERS[TaskType.DISCOVER_IDENTIFIERS] = saved
        del TASK_HANDLERS[TaskType.FETCH_SOURCE]
