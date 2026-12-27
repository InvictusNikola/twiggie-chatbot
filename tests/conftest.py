import os
import tempfile

# must run before app.config is imported, so tests never touch twiggy.db
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.mkdtemp(), "test.db").replace("\\", "/")
os.environ["LLM_API_KEY"] = "test"

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def login(client):
    """Make a fresh user and return headers for them."""
    def make(diet="nonveg", allergens=(), city="Bengaluru", budget=500):
        body = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
        token = client.post("/api/eval/token", json=body).json()["token"]
        return {"Authorization": f"Bearer {token}"}
    return make
