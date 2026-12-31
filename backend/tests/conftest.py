import os
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

# Isolate tests from local/production configuration and make repeated runs deterministic.
TEST_DB = Path("/tmp/opspilot-test.db")
TEST_DB.unlink(missing_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["JWT_SECRET"] = "test-secret-key-long-enough-for-tests"
os.environ["AI_MODE"] = "mock"
os.environ["SEED_DEMO_DATA"] = "true"


@pytest.fixture(autouse=True)
def reset_rate_limit_buckets():
    from app.database import Base, engine
    from app.main import AI_JOBS, DASHBOARD_CACHE, RATE_BUCKETS, startup

    RATE_BUCKETS.clear()
    DASHBOARD_CACHE.clear()
    AI_JOBS.clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    startup()
    yield
    RATE_BUCKETS.clear()
    DASHBOARD_CACHE.clear()
    AI_JOBS.clear()
