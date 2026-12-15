"""MAP_FAIRE never maps a study curated out as not_relevant (2026-12-15,
explore.md A2q): large non-marine studies took hours."""
from fair_ocean_agent.database.enums import RelevanceStatus, TaskType
from fair_ocean_agent.database.models import Study
from fair_ocean_agent.workflow import mapping_handlers
from fair_ocean_agent.workflow.task_queue import enqueue_task


def test_not_relevant_study_is_not_mapped(db_session, monkeypatch):
    calls = []
    monkeypatch.setattr(mapping_handlers, "map_study_to_faire", lambda session, sid: calls.append(sid) or 0)
    dropped = Study(title="Bovine milk", marine_relevance_status=RelevanceStatus.NOT_RELEVANT.value)
    kept = Study(title="Coastal seawater", marine_relevance_status=RelevanceStatus.RELEVANT.value)
    db_session.add_all([dropped, kept])
    db_session.commit()
    for study in (dropped, kept):
        mapping_handlers.handle_map_faire(db_session, enqueue_task(db_session, TaskType.MAP_FAIRE, study_id=study.study_id))
    assert calls == [kept.study_id]
