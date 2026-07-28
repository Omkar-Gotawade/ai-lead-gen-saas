"""API routes for AI Discovery feature.

Flow:
  POST /api/ai-discovery/start
    → Creates session, calls AiDiscoveryService.analyze_business(),
      fires one LeadDiscoveryJob per strategy, returns session.

  GET  /api/ai-discovery/{session_id}/status
    → Returns session status + child job progress.
    → When all child jobs are complete, triggers qualification automatically.

  GET  /api/ai-discovery/{session_id}/results
    → Returns enriched lead cards (Lead rows + AI qualification overlay).

  GET  /api/ai-discovery/sessions
    → Lists the current user's sessions (newest first).

  DELETE /api/ai-discovery/{session_id}
    → Deletes session (not the underlying leads).
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import List

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.ai_discovery_session import AiDiscoverySession
from ..models.lead_discovery_job import LeadDiscoveryJob
from ..models.lead import Lead
from ..routes.auth import get_current_user
from ..models.user import User
from ..schemas.ai_discovery import (
    AiDiscoveryStartRequest,
    AiDiscoverySessionResponse,
    AiDiscoveryResultsResponse,
    AiDiscoverySessionListItem,
    EnrichedLeadCard,
    IcpProfile,
    SearchStrategy,
    ChildJobStatus,
    LeadQualification,
)
from ..services.ai_discovery_service import AiDiscoveryService
from ..workers.lead_discovery_worker import run_lead_discovery

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-discovery", tags=["ai-discovery"])

_ai_service = AiDiscoveryService()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_session_response(
    session: AiDiscoverySession,
    db: Session,
) -> AiDiscoverySessionResponse:
    """Assemble a full AiDiscoverySessionResponse from DB state."""
    # Parse ICP
    icp_data = session.icp_json or {}
    icp = IcpProfile(
        target_industries=icp_data.get("target_industries", []),
        target_titles=icp_data.get("target_titles", []),
        target_company_sizes=icp_data.get("target_company_sizes", []),
        value_proposition=icp_data.get("value_proposition", ""),
        pain_points=icp_data.get("pain_points", []),
    ) if icp_data else None

    # Parse strategies
    strategies_raw = session.strategies_json or []
    strategies = [SearchStrategy(**s) for s in strategies_raw if isinstance(s, dict)]

    # Build child job statuses
    job_ids = session.discovery_job_ids or []
    child_jobs: List[ChildJobStatus] = []
    if job_ids:
        jobs = db.query(LeadDiscoveryJob).filter(
            LeadDiscoveryJob.id.in_([uuid.UUID(j) for j in job_ids])
        ).all()
        job_map = {str(j.id): j for j in jobs}
        for idx, jid in enumerate(job_ids):
            job = job_map.get(jid)
            strategy = strategies[idx] if idx < len(strategies) else None
            child_jobs.append(ChildJobStatus(
                job_id=jid,
                status=job.status if job else "unknown",
                keywords=job.keywords if job else (strategy.keywords if strategy else ""),
                leads_created=job.leads_created if job else 0,
                strategy=strategy.dict() if strategy else None,
            ))

    return AiDiscoverySessionResponse(
        id=session.id,
        status=session.status,
        business_description=session.business_description,
        max_leads=session.max_leads,
        icp=icp,
        strategies=strategies,
        child_jobs=child_jobs,
        leads_found=session.leads_found,
        leads_scored=session.leads_scored,
        error_message=session.error_message,
        created_at=session.created_at,
        completed_at=session.completed_at,
    )


def _get_session_leads(session: AiDiscoverySession, db: Session) -> List[Lead]:
    """Retrieve the leads created by all child discovery jobs for this session."""
    job_ids = session.discovery_job_ids or []
    if not job_ids:
        return []
    jobs = db.query(LeadDiscoveryJob).filter(
        LeadDiscoveryJob.id.in_([uuid.UUID(j) for j in job_ids])
    ).all()
    if not jobs:
        return []
    org_id = jobs[0].org_id
    # All leads for this org that were created at or after the session start
    leads = db.query(Lead).filter(
        Lead.org_id == org_id,
        Lead.source == "lead_discovery",
        Lead.created_at >= session.created_at,
    ).order_by(Lead.created_at.desc()).limit(session.max_leads).all()
    return leads


def _qualify_session(session_id: uuid.UUID, db: Session) -> None:
    """Background: qualify all session leads and update session status."""
    session = db.query(AiDiscoverySession).filter(
        AiDiscoverySession.id == session_id
    ).first()
    if not session:
        return

    try:
        session.status = "qualifying"
        db.commit()

        leads = _get_session_leads(session, db)
        session.leads_found = len(leads)
        db.commit()

        if not leads:
            session.status = "completed"
            session.completed_at = datetime.utcnow()
            db.commit()
            return

        icp = session.icp_json or {}
        lead_dicts = [
            {
                "id":        str(lead.id),
                "full_name": lead.full_name,
                "title":     lead.title or "",
                "company":   lead.company or "",
                "industry":  lead.industry or "",
                "email":     lead.email,
            }
            for lead in leads
        ]

        qualifications = _ai_service.qualify_leads(icp, lead_dicts)
        session.qualified_leads_json = qualifications
        session.leads_scored = len(qualifications)
        session.status = "completed"
        session.completed_at = datetime.utcnow()
        db.commit()

        logger.info(
            "AI Discovery session %s: qualified %d leads.",
            session_id, len(qualifications),
        )

    except Exception as exc:
        logger.error("_qualify_session %s failed: %s", session_id, exc)
        try:
            s = db.query(AiDiscoverySession).filter(
                AiDiscoverySession.id == session_id
            ).first()
            if s:
                s.status = "failed"
                s.error_message = str(exc)[:900]
                db.commit()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post(
    "/start",
    response_model=AiDiscoverySessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_ai_discovery(
    request: AiDiscoveryStartRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Start a new AI Discovery session.

    Steps:
    1. Saves session row (status=analyzing).
    2. Calls AiDiscoveryService.analyze_business() → ICP + strategies.
    3. Creates one LeadDiscoveryJob per strategy via existing worker.
    4. Returns the session with ICP and child job info.
    """
    session = AiDiscoverySession(
        id=uuid.uuid4(),
        user_id=current_user.id,
        org_id=current_user.id,
        business_description=request.business_description,
        max_leads=request.max_leads,
        status="analyzing",
        created_at=datetime.utcnow(),
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    # Step 1 — AI analysis
    try:
        analysis = _ai_service.analyze_business(
            description=request.business_description,
            max_leads=request.max_leads,
        )
    except Exception as exc:
        logger.error("AI analysis failed for session %s: %s", session.id, exc)
        session.status = "failed"
        session.error_message = str(exc)[:900]
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI analysis failed: {exc}",
        )

    strategies = analysis.get("strategies", [])
    icp = analysis.get("icp", {})
    session.icp_json = icp
    session.strategies_json = strategies
    session.status = "discovering"
    db.commit()

    # Step 2 — Create one LeadDiscoveryJob per strategy
    n_strategies = len(strategies)
    base_leads_per_strategy = max(1, request.max_leads // max(n_strategies, 1))
    remainder = request.max_leads % max(n_strategies, 1)
    
    job_ids: List[str] = []

    for i, strategy in enumerate(strategies):
        job_leads = base_leads_per_strategy + (1 if i < remainder else 0)
        try:
            job = LeadDiscoveryJob(
                id=uuid.uuid4(),
                user_id=current_user.id,
                org_id=current_user.id,
                keywords=strategy.get("keywords", ""),
                location=strategy.get("location"),
                industry=strategy.get("industry"),
                status="pending",
                domains_found=0,
                domains_crawled=0,
                leads_created=0,
                created_at=datetime.utcnow(),
            )
            db.add(job)
            db.commit()
            db.refresh(job)
            run_lead_discovery.delay(str(job.id), max_results=job_leads)
            job_ids.append(str(job.id))
            logger.info("Enqueued discovery job %s for strategy: %s with max_results: %d", job.id, strategy.get("keywords"), job_leads)
        except Exception as exc:
            logger.error("Failed to create/enqueue job for strategy %s: %s", strategy, exc)

    session.discovery_job_ids = job_ids
    db.commit()
    db.refresh(session)

    return _build_session_response(session, db)


@router.get("/sessions", response_model=List[AiDiscoverySessionListItem])
async def list_sessions(
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List the current user's AI Discovery sessions, newest first."""
    sessions = (
        db.query(AiDiscoverySession)
        .filter(AiDiscoverySession.user_id == current_user.id)
        .order_by(AiDiscoverySession.created_at.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )
    return [
        AiDiscoverySessionListItem(
            id=s.id,
            status=s.status,
            business_description=s.business_description,
            max_leads=s.max_leads,
            leads_found=s.leads_found,
            leads_scored=s.leads_scored,
            created_at=s.created_at,
        )
        for s in sessions
    ]


@router.get("/{session_id}/status", response_model=AiDiscoverySessionResponse)
async def get_session_status(
    session_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Poll session status. Auto-triggers qualification when all jobs are done."""
    session = db.query(AiDiscoverySession).filter(
        AiDiscoverySession.id == session_id,
        AiDiscoverySession.user_id == current_user.id,
    ).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found.",
        )

    # If still discovering, check child job statuses
    if session.status == "discovering":
        job_ids = session.discovery_job_ids or []
        if job_ids:
            jobs = db.query(LeadDiscoveryJob).filter(
                LeadDiscoveryJob.id.in_([uuid.UUID(j) for j in job_ids])
            ).all()
            all_done = all(j.status in ("completed", "failed") for j in jobs)
            if all_done:
                # Trigger qualification in background
                background_tasks.add_task(_qualify_session, session_id, db)

    return _build_session_response(session, db)


@router.get("/{session_id}/results", response_model=AiDiscoveryResultsResponse)
async def get_session_results(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return enriched lead cards for a completed session."""
    session = db.query(AiDiscoverySession).filter(
        AiDiscoverySession.id == session_id,
        AiDiscoverySession.user_id == current_user.id,
    ).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found.",
        )

    leads = _get_session_leads(session, db)
    qualifications = session.qualified_leads_json or []
    qual_map = {q["lead_id"]: q for q in qualifications if isinstance(q, dict)}

    enriched: List[EnrichedLeadCard] = []
    for lead in leads:
        qual = qual_map.get(str(lead.id), {})
        enriched.append(EnrichedLeadCard(
            lead_id=str(lead.id),
            full_name=lead.full_name,
            first_name=lead.first_name,
            last_name=lead.last_name,
            email=lead.email,
            title=lead.title or "",
            company=lead.company or "",
            industry=lead.industry or "",
            linkedin_url=lead.linkedin_url,
            location=lead.location,
            website=(lead.enriched_data or {}).get("company_domain"),
            score=qual.get("score", 0),
            reason=qual.get("reason", ""),
            buying_signals=qual.get("buying_signals", []),
            outreach_angle=qual.get("outreach_angle", ""),
        ))

    # Sort by score descending
    enriched.sort(key=lambda x: x.score, reverse=True)

    return AiDiscoveryResultsResponse(
        session_id=session_id,
        status=session.status,
        leads_found=len(enriched),
        leads=enriched,
    )


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete an AI Discovery session (does NOT delete underlying leads)."""
    session = db.query(AiDiscoverySession).filter(
        AiDiscoverySession.id == session_id,
        AiDiscoverySession.user_id == current_user.id,
    ).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session {session_id} not found.",
        )
    db.delete(session)
    db.commit()
    logger.info("Deleted AI Discovery session %s", session_id)
