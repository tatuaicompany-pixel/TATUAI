"""Tests for subject CRUD and validation."""
from conftest import auth_headers, create_user


def test_subject_crud_flow(client, db):
    create_user(db, email="admin@escola.com", role="admin")
    headers = auth_headers(client, "admin@escola.com")

    created = client.post(
        "/api/v1/subjects",
        json={"name": "Física", "description": "Mecânica", "knowledge_area": "Ciências da Natureza"},
        headers=headers,
    )
    assert created.status_code == 201
    subject_id = created.json()["id"]

    listed = client.get("/api/v1/subjects", headers=headers)
    assert listed.status_code == 200
    assert any(s["name"] == "Física" for s in listed.json())

    updated = client.patch(
        f"/api/v1/subjects/{subject_id}",
        json={"description": "Mecânica e termodinâmica"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["description"] == "Mecânica e termodinâmica"

    deactivated = client.post(f"/api/v1/subjects/{subject_id}/deactivate", headers=headers)
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False


def test_duplicate_subject_name_rejected(client, db):
    create_user(db, email="admin@escola.com", role="admin")
    headers = auth_headers(client, "admin@escola.com")
    payload = {"name": "Biologia"}
    assert client.post("/api/v1/subjects", json=payload, headers=headers).status_code == 201
    assert client.post("/api/v1/subjects", json=payload, headers=headers).status_code == 409


def test_inactive_subject_hidden_from_student(client, db):
    admin = create_user(db, email="admin@escola.com", role="admin")
    create_user(db, email="aluno@escola.com", role="student")
    admin_headers = auth_headers(client, "admin@escola.com")
    student_headers = auth_headers(client, "aluno@escola.com")

    subject = client.post(
        "/api/v1/subjects", json={"name": "Artes"}, headers=admin_headers
    ).json()
    client.post(f"/api/v1/subjects/{subject['id']}/deactivate", headers=admin_headers)

    student_view = client.get("/api/v1/subjects", headers=student_headers)
    assert student_view.status_code == 200
    assert all(s["name"] != "Artes" for s in student_view.json())
