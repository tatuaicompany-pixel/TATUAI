"""Tests for classes, memberships and subject links."""
from conftest import auth_headers, create_user


def test_class_membership_flow(client, db):
    create_user(db, email="admin@escola.com", role="admin")
    student = create_user(db, email="aluno@escola.com", role="student")
    headers = auth_headers(client, "admin@escola.com")

    school_class = client.post(
        "/api/v1/classes", json={"name": "1º Ano A", "description": "Turma da manhã"}, headers=headers
    )
    assert school_class.status_code == 201
    class_id = school_class.json()["id"]

    member = client.post(
        f"/api/v1/classes/{class_id}/members",
        json={"user_id": student.id, "role": "student", "status": "active"},
        headers=headers,
    )
    assert member.status_code == 201, member.text

    duplicate = client.post(
        f"/api/v1/classes/{class_id}/members",
        json={"user_id": student.id, "role": "student", "status": "active"},
        headers=headers,
    )
    assert duplicate.status_code == 409


def test_class_subject_link(client, db):
    create_user(db, email="admin@escola.com", role="admin")
    headers = auth_headers(client, "admin@escola.com")

    school_class = client.post("/api/v1/classes", json={"name": "2º Ano B"}, headers=headers).json()
    subject = client.post("/api/v1/subjects", json={"name": "História"}, headers=headers).json()

    link = client.post(
        f"/api/v1/classes/{school_class['id']}/subjects",
        json={"subject_id": subject["id"]},
        headers=headers,
    )
    assert link.status_code == 201, link.text

    duplicate = client.post(
        f"/api/v1/classes/{school_class['id']}/subjects",
        json={"subject_id": subject["id"]},
        headers=headers,
    )
    assert duplicate.status_code == 409
