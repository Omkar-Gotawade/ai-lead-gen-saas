import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock
import sys

# Mock sqlalchemy create_engine to prevent eager connection during import
mock_engine = MagicMock()
mock_sessionmaker = MagicMock()
with patch("sqlalchemy.create_engine", return_value=mock_engine), \
     patch("sqlalchemy.orm.sessionmaker", return_value=mock_sessionmaker):
    from main import app
from app.models.user import User
from app.models.lead_discovery_job import LeadDiscoveryJob
from app.models.discovered_domain import DiscoveredDomain
import uuid
from datetime import datetime

# Setup TestClient
client = TestClient(app)

@pytest.fixture
def mock_db_session():
    mock_db = MagicMock()
    return mock_db

@pytest.fixture
def mock_current_user():
    user = User(
        id=uuid.uuid4(),
        email="test@prosario.io",
        full_name="Test User"
    )
    return user

from app.routes.auth import get_current_user
from app.database import get_db

@pytest.fixture
def override_deps(mock_db_session, mock_current_user):
    app.dependency_overrides[get_db] = lambda: mock_db_session
    app.dependency_overrides[get_current_user] = lambda: mock_current_user
    yield
    app.dependency_overrides.clear()

@patch("app.routes.lead_discovery.run_keyword_search")
def test_start_discovery_job(mock_run_task, mock_db_session, mock_current_user, override_deps):
    # Mock no active jobs and no duplicate jobs
    mock_db_session.query().filter().count.return_value = 0
    mock_db_session.query().filter().first.return_value = None

    def mock_db_refresh(obj):
        # SQLAlchemy defaults don't trigger in mock, so we set them manually
        if not hasattr(obj, "leads_sendable") or getattr(obj, "leads_sendable") is None:
            obj.leads_sendable = 0
            obj.leads_verify_required = 0
            obj.leads_rejected = 0
            obj.hunter_credits_used = 0
            
    mock_db_session.refresh.side_effect = mock_db_refresh

    response = client.post(
        "/api/lead-discovery/start",
        json={"keywords": "SaaS startups in SF", "max_results": 10}
    )
    
    assert response.status_code == 201
    data = response.json()
    assert "id" in data
    assert data["status"] == "pending"
    assert data["keywords"] == "SaaS startups in SF"
    
    # Ensure celery task is called
    mock_run_task.delay.assert_called_once()
    args, kwargs = mock_run_task.delay.call_args
    assert str(args[0]) == str(data["id"])
    assert kwargs.get("max_results") == 10

def test_prevent_concurrent_jobs(mock_db_session, mock_current_user, override_deps):
    # Mock 2 active jobs existing
    mock_db_session.query().filter().count.return_value = 2

    response = client.post(
        "/api/lead-discovery/start",
        json={"keywords": "More SaaS startups", "max_results": 10}
    )
    
    assert response.status_code == 429
    assert "active discovery jobs" in response.json()["detail"]

def test_save_discovered_lead(mock_db_session, mock_current_user, override_deps):
    # Setup mock job and mock domain
    job_id = uuid.uuid4()
    domain_id = uuid.uuid4()
    
    mock_job = LeadDiscoveryJob(id=job_id, user_id=mock_current_user.id)
    mock_dd = DiscoveredDomain(
        id=domain_id, 
        discovery_job_id=job_id, 
        best_email="test@example.com",
        domain="example.com",
        company_name="Example Inc"
    )
    mock_db_session.query().filter().first.side_effect = [
        mock_job, # First query: _get_job_or_404
        mock_dd,  # Second query: DiscoveredDomain fetch
        None,     # Third query: existing lead dedup
    ]
    
    payload = {
        "discovered_domain_id": str(domain_id)
    }
    
    response = client.post(
        f"/api/lead-discovery/{job_id}/save-lead",
        json=payload
    )
    
    if response.status_code != 201:
        print(f"Error {response.status_code}: {response.text}")
    assert response.status_code == 201
    data = response.json()
    assert data["message"] == "Lead saved"
    assert "lead_id" in data
    assert "lead_id" in data
    
    # Verify commit was called
    mock_db_session.commit.assert_called()
