from fastapi.testclient import TestClient

from app.main import app


def login(client, email, password):
    result = client.post("/api/auth/login", json={"email": email, "password": password})
    assert result.status_code == 200
    return {"Authorization": f"Bearer {result.json()['access_token']}"}


def test_incident_filters_pagination_and_event_timeline():
    with TestClient(app) as client:
        headers = login(client, "engineer@opspilot.dev", "EngineerDemo!2026")
        assignee_id = client.get("/api/users/assignees", headers=headers).json()[0][
            "id"
        ]
        service_id = client.get("/api/services", headers=headers).json()["items"][0][
            "id"
        ]
        created = client.post(
            "/api/incidents",
            headers=headers,
            json={
                "title": "Core query filter incident",
                "description": "A test incident for list filters.",
                "severity": "SEV2",
                "service_id": service_id,
                "assignee_id": assignee_id,
            },
        )
        assert created.status_code == 200
        incident_id = created.json()["id"]
        assert created.json()["assignee_id"] == assignee_id
        event = client.post(
            f"/api/incidents/{incident_id}/events",
            headers=headers,
            json={"message": "Checked the deployment timeline."},
        )
        assert event.status_code == 200
        result = client.get(
            "/api/incidents?q=Core%20query&status=open&severity=SEV2"
            f"&service_id={service_id}&page=1&size=1",
            headers=headers,
        )
        assert result.status_code == 200
        assert result.json()["total"] == 1
        assert result.json()["size"] == 1
        detail = client.get(f"/api/incidents/{incident_id}", headers=headers).json()
        assert detail["timeline"][0]["body"] == "Checked the deployment timeline."


def test_deployment_status_filter_and_empty_mttr():
    with TestClient(app) as client:
        headers = login(client, "engineer@opspilot.dev", "EngineerDemo!2026")
        service_id = client.get("/api/services", headers=headers).json()["items"][0][
            "id"
        ]
        created = client.post(
            "/api/deployments",
            headers=headers,
            json={
                "service_id": service_id,
                "version": "release-candidate-1",
                "environment": "staging",
                "status": "rolled_back",
            },
        )
        assert created.status_code == 200
        identity = client.get("/api/auth/me", headers=headers).json()
        assert created.json()["deployed_by_id"] == identity["id"]
        history = client.get(
            f"/api/deployments?service_id={service_id}&page=1&size=1", headers=headers
        )
        assert history.status_code == 200
        assert history.json()["items"][0]["status"] == "rolled_back"
        dashboard = client.get("/api/dashboard", headers=headers)
        assert dashboard.json()["average_mttr_minutes"] is None


def test_viewer_is_blocked_from_all_core_writes():
    with TestClient(app) as client:
        engineer = login(client, "engineer@opspilot.dev", "EngineerDemo!2026")
        viewer = login(client, "viewer@opspilot.dev", "ViewerDemo!2026")
        service = client.get("/api/services", headers=engineer).json()["items"][0]
        incident = client.post(
            "/api/incidents",
            headers=engineer,
            json={
                "title": "Viewer access check incident",
                "description": "Used to confirm the write permission boundary.",
                "service_id": service["id"],
            },
        ).json()
        service_payload = {
            "name": service["name"],
            "owner": service["owner"],
            "environment": service["environment"],
            "health": service["health"],
        }
        results = [
            client.post(
                "/api/services",
                headers=viewer,
                json={**service_payload, "name": "Blocked service"},
            ),
            client.patch(
                f"/api/services/{service['id']}", headers=viewer, json=service_payload
            ),
            client.delete(f"/api/services/{service['id']}", headers=viewer),
            client.post(
                "/api/incidents",
                headers=viewer,
                json={
                    "title": "Blocked incident",
                    "description": "Viewer write",
                    "service_id": service["id"],
                },
            ),
            client.patch(
                f"/api/incidents/{incident['id']}",
                headers=viewer,
                json={"status": "investigating"},
            ),
            client.post(
                f"/api/incidents/{incident['id']}/events",
                headers=viewer,
                json={"message": "Blocked event"},
            ),
            client.post(
                "/api/deployments",
                headers=viewer,
                json={
                    "service_id": service["id"],
                    "version": "blocked",
                    "environment": "staging",
                },
            ),
        ]
    assert [response.status_code for response in results] == [403] * len(results)


def test_service_name_can_repeat_across_environments_only():
    with TestClient(app) as client:
        admin = login(client, "admin@opspilot.dev", "AdminDemo!2026")
        service = {
            "name": "Environment Scoped Service",
            "owner": "Platform",
            "health": "healthy",
        }
        first = client.post(
            "/api/services", headers=admin, json={**service, "environment": "dev"}
        )
        second = client.post(
            "/api/services", headers=admin, json={**service, "environment": "staging"}
        )
        duplicate = client.post(
            "/api/services", headers=admin, json={**service, "environment": "dev"}
        )
    assert first.status_code == 200
    assert second.status_code == 200
    assert duplicate.status_code == 409
