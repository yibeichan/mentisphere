# SPDX-License-Identifier: Apache-2.0
from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


def test_health_check() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_root() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {"message": "MentiSphere API", "version": "0.1.0"}


def test_region_endpoints_are_gone() -> None:
    assert client.get("/api/regions").status_code == 404
    assert client.get("/api/regions/hippocampus").status_code == 404
    assert client.get("/api/search?q=memory").status_code == 404
