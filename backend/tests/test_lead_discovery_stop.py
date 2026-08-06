"""Tests for Lead Discovery Stop feature."""
import uuid
from unittest.mock import MagicMock
from app.models.lead_discovery_job import LeadDiscoveryJob
from app.workers.lead_discovery_worker import _is_job_stopped


def test_is_job_stopped_true():
    mock_db = MagicMock()
    mock_job = MagicMock()
    mock_job.status = "stopped"
    mock_db.query().filter().first.return_value = mock_job
    
    test_uuid = str(uuid.uuid4())
    assert _is_job_stopped(mock_db, test_uuid) is True


def test_is_job_stopped_false():
    mock_db = MagicMock()
    mock_job = MagicMock()
    mock_job.status = "running"
    mock_db.query().filter().first.return_value = mock_job
    
    test_uuid = str(uuid.uuid4())
    assert _is_job_stopped(mock_db, test_uuid) is False
