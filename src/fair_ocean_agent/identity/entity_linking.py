"""Single choke point for creating an Entity row and its corresponding
entity_studies link, atomically -- exact mirror of identity/source_linking.py
for Entity/EntityStudy instead of Source/StudySource.

Every Entity-creation call site (currently just
workflow/handlers.py::_get_or_create_entity) routes through create_entity()
below, so entities.study_id (kept, unchanged -- see Entity's own docstring
in database/models.py) and the new entity_studies join row are never written
out of step with each other. entities.study_id stays the fast "home" read
path everywhere else in the codebase; this module is the only place a NEW
Entity row (or an additional, non-home study link for an already-existing
shareable-level Entity, via link_entity_to_study) gets created going
forward.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from fair_ocean_agent.clock import utcnow
from fair_ocean_agent.database.enums import (
    EntityLevel,
    EntityRelationshipType,
    EntityRootStatus,
    RelationshipType,
    SHAREABLE_ENTITY_LEVELS,
    SupportType,
)
from fair_ocean_agent.database.models import CurationExclusion, Entity, EntityRelationship, EntityStudy

# Curation decisions that take a sample out of one study (scripts/
# apply_curation.py: deleted / unlinked; scripts/rehome_samples.py:
# rehomed). The study named in the exclusion must not get the sample back.
SAMPLE_EXCLUDING_ACTIONS = ("deleted", "unlinked", "rehomed")


def sample_excluded_from_study(session: Session, study_id: str | None, accession: str | None) -> bool:
    """True when curation took this sample accession out of this study
    (curation_exclusions, level 'sample'). Checked before a sample is
    created in, or linked to, a study again (2026-12-14, explore.md A2l:
    MAP_FAIRE's legacy run materialization rebuilt 24,021 deleted samples
    from leftover sequencing runs; discovery re-fetched samples into the
    hub studies they were moved out of). Other studies are not affected:
    the sample's own project study can still create or link it."""
    if not study_id or not accession:
        return False
    return (
        session.scalar(
            select(CurationExclusion.curation_id)
            .where(
                CurationExclusion.level == "sample",
                CurationExclusion.accession == accession,
                CurationExclusion.study_id == study_id,
                CurationExclusion.action.in_(SAMPLE_EXCLUDING_ACTIONS),
            )
            .limit(1)
        )
        is not None
    )


def fact_touches_excluded_sample(session: Session, study_id: str, fact, cache: dict | None = None) -> bool:
    """For a candidate fact (sources/base.py RawFactCandidate or anything
    with entity_level / entity_external_id / entity_links): True when the
    fact's own entity, or a sample it links to, is a sample excluded from
    `study_id`. The caller then skips the fact entirely -- storing it with
    no entity would turn a sample's value into a study-wide one."""
    accessions = []
    if fact.entity_level == EntityLevel.SAMPLE and fact.entity_external_id:
        accessions.append(fact.entity_external_id)
    for link in getattr(fact, "entity_links", None) or ():
        if link.entity_level == EntityLevel.SAMPLE and link.external_identifier:
            accessions.append(link.external_identifier)
    for accession in accessions:
        key = (study_id, accession)
        if cache is None or key not in cache:
            excluded = sample_excluded_from_study(session, study_id, accession)
            if cache is None:
                if excluded:
                    return True
                continue
            cache[key] = excluded
        if cache[key]:
            return True
    return False


def create_entity(
    session: Session, entity: Entity, *, confidence: SupportType = SupportType.STRUCTURED_SOURCE
) -> Entity:
    """Adds `entity` (already constructed by the caller, study_id already
    set on it) and its home entity_studies row in one flush. `confidence`
    defaults to STRUCTURED_SOURCE: a home link is definitionally certain --
    this study's own extraction pipeline is what caused the entity to exist
    at all -- regardless of whether the specific facts landing on it later
    turn out to be structured or LLM-derived (same reasoning as
    create_source's own default).

    A brand-new entity is unambiguously its own root (identity/
    root_determination.py) -- set eagerly here rather than left `pending`,
    since the common (non-shared) case needs no algorithm at all and
    shouldn't wait on a settle-check that may never even fire for it."""
    entity.root_study_id = entity.study_id
    entity.root_status = EntityRootStatus.DETERMINED.value
    entity.root_determined_at = utcnow()
    session.add(entity)
    session.flush()  # entity.entity_id must exist before the FK below
    session.add(
        EntityStudy(
            entity_id=entity.entity_id,
            study_id=entity.study_id,
            relationship_type=RelationshipType.IS_HOME_OF.value,
            confidence=confidence.value,
        )
    )
    session.flush()
    return entity


def link_entity_to_study(
    session: Session,
    entity: Entity,
    study_id: str,
    *,
    relationship_type: RelationshipType,
    confidence: SupportType,
) -> EntityStudy:
    """Adds a (non-home or additional) entity_studies row for an ALREADY-
    EXISTING Entity -- used by workflow/handlers.py's _get_or_create_entity
    when a different study resolves the same real-world sample/experiment/
    sequencing-run accession an earlier study already created (a second
    paper reusing the same deposited data). Idempotent by convention, not
    by DB constraint: callers check first via a query filtered on
    (study_id, entity_id) before calling, same idempotency-guard style used
    throughout workflow/handlers.py, since a second call for the same pair
    would hit entity_studies' own uq_entity_study constraint."""
    link = EntityStudy(
        entity_id=entity.entity_id,
        study_id=study_id,
        relationship_type=relationship_type.value,
        confidence=confidence.value,
    )
    session.add(link)
    session.flush()
    return link


def get_or_create_entity(
    session: Session,
    study_id: str,
    entity_level: EntityLevel,
    external_identifier: str,
    label: str | None = None,
) -> Entity:
    """Single choke point for entity get-or-create across the codebase --
    workflow/handlers.py's fact-materialization path AND
    extraction/experiment_runs.py's legacy sequencing-run-to-experiment-run
    materialization path both call this rather than keeping their own
    independent implementations. (They used to: two divergent
    _get_or_create_entity functions existed, and only one of them knew
    about EntityStudy -- exactly the kind of silent gap this single choke
    point exists to prevent, the same way create_source/create_entity above
    prevent it for Source/Entity creation itself.)

    For SHAREABLE_ENTITY_LEVELS (SAMPLE/EXPERIMENT_RUN/SEQUENCING_RUN --
    see database/enums.py), the lookup is global (no study_id filter): a
    second study resolving the same real BioSample/run accession an
    earlier study already created gets linked to that SAME Entity row via
    link_entity_to_study, never a duplicate. entities.study_id never moves
    off the entity's original home study when this happens -- only a new,
    non-home entity_studies row is added. The lookup is safe (at most one
    match) because of Entity's partial unique index on (entity_level,
    external_identifier) for these levels (database/models.py). Every
    other entity_level keeps the original study-scoped lookup unchanged:
    they're either handled by the separate Study-merge/sibling-split
    machinery (PROJECT) or typically unaccessioned, so there's no stable
    cross-study matching key regardless."""
    shareable = entity_level in SHAREABLE_ENTITY_LEVELS
    query = session.query(Entity).filter_by(entity_level=entity_level.value, external_identifier=external_identifier)
    if not shareable:
        query = query.filter_by(study_id=study_id)
    existing = query.one_or_none()

    if existing is not None:
        if label and not existing.label:
            existing.label = label
        if shareable and existing.study_id != study_id:
            already_linked = (
                session.query(EntityStudy)
                .filter_by(study_id=study_id, entity_id=existing.entity_id)
                .first()
            )
            if already_linked is None:
                link_entity_to_study(
                    session,
                    existing,
                    study_id,
                    relationship_type=RelationshipType.SHARES_ACCESSION_WITH,
                    confidence=SupportType.STRUCTURED_SOURCE,
                )
                # A genuinely NEW claimant invalidates whatever root answer
                # was previously settled (or eagerly set at creation) --
                # identity/root_determination.py only re-runs once this
                # entity's whole component has settled again. Not flipped
                # for an idempotent retry of a study that already links to
                # this entity (already_linked would be non-None then).
                existing.root_status = EntityRootStatus.PENDING.value
                existing.root_study_id = None
                existing.root_determined_at = None
        return existing

    return create_entity(
        session,
        Entity(
            study_id=study_id,
            entity_level=entity_level.value,
            external_identifier=external_identifier,
            label=label,
        ),
    )


def get_or_create_entity_relationship(
    session: Session,
    study_id: str,
    from_entity_id: str,
    to_entity_id: str,
    relationship_type: EntityRelationshipType,
) -> EntityRelationship:
    """Looked up GLOBALLY (no study_id filter), matching entity_relationships'
    own uq_entity_relationship constraint (from_entity_id, to_entity_id,
    relationship_type -- database/models.py, no study_id in it): from/to
    entity_ids can now be shared entities (SHAREABLE_ENTITY_LEVELS above)
    resolved by more than one Study, and the physical relationship between
    two such entities (this run WAS sequenced from this sample,
    structurally) doesn't change depending on which study is asking --
    it's exactly as physically invariant as the entities themselves (same
    reasoning the user gave for sample/experiment facts not changing on
    reuse). A study-scoped lookup here would try to reinsert the identical
    (from, to, type) triple every time a SECOND study's own resolution
    pass reaches the same shared entities, hitting that unique constraint
    -- confirmed live against a real citing-paper pair
    (10.1038/s42003-024-06136-2 / 10.1073/pnas.2005917117) whose shared
    run/sample/experiment entities triggered exactly this.

    Promoted from workflow/handlers.py's own originally-private
    _get_or_create_entity_relationship into this module -- the single
    choke point for Entity/EntityStudy-adjacent writes -- so
    identity/sample_alias_reconciliation.py (a different call site,
    genuinely needing the exact same global-lookup semantics for its own
    SAME_PHYSICAL_SAMPLE_AS relationships) doesn't grow a second,
    independent copy of this same logic."""
    existing = session.scalar(
        select(EntityRelationship).where(
            EntityRelationship.from_entity_id == from_entity_id,
            EntityRelationship.to_entity_id == to_entity_id,
            EntityRelationship.relationship_type == relationship_type.value,
        )
    )
    if existing is not None:
        return existing
    relationship = EntityRelationship(
        study_id=study_id,
        from_entity_id=from_entity_id,
        to_entity_id=to_entity_id,
        relationship_type=relationship_type.value,
    )
    session.add(relationship)
    session.flush()
    return relationship
