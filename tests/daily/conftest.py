import pytest

from job_outreach.store import Repo


@pytest.fixture
def repo():
    r = Repo.open(":memory:")
    yield r
    r.close()
