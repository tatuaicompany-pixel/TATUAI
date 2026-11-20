"""Tests for role separation (student vs teacher vs admin)."""
from conftest import auth_headers, create_user


def test_student_cannot_list_users(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    headers = auth_headers(client, "aluno@escola.com")
    assert client.get("/api/v1/users", headers=headers).status_code == 403


def test_admin_can_list_users(client, db):
    create_user(db, email="admin@escola.com", role="admin")
    create_user(db, email="aluno@escola.com", role="student")
    headers = auth_headers(client, "admin@escola.com")
    response = client.get("/api/v1/users", headers=headers)
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_student_cannot_create_subject(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    headers = auth_headers(client, "aluno@escola.com")
    response = client.post(
        "/api/v1/subjects",
        json={"name": "Química", "description": "..."},
        headers=headers,
    )
    assert response.status_code == 403


def test_teacher_can_create_subject(client, db):
    create_user(db, email="prof@escola.com", role="teacher")
    headers = auth_headers(client, "prof@escola.com")
    response = client.post(
        "/api/v1/subjects",
        json={"name": "Química", "description": "Reações químicas", "knowledge_area": "Ciências da Natureza"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["teacher_id"] is not None


def test_student_cannot_manage_classes(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    headers = auth_headers(client, "aluno@escola.com")
    assert client.get("/api/v1/classes", headers=headers).status_code == 403


def test_unauthenticated_requests_rejected(client):
    assert client.get("/api/v1/subjects").status_code == 401
    assert client.get("/api/v1/users").status_code == 401
    assert client.get("/api/v1/classes").status_code == 401
