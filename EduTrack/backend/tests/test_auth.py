"""Tests for registration, login, token refresh and password hashing."""
from app.core.security import verify_password
from app.models import User
from sqlalchemy import select


def test_register_and_login(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "aluno@escola.com", "display_name": "Aluno Teste", "password": "senha-segura-123"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["role"] == "student"
    assert body["email"] == "aluno@escola.com"

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "aluno@escola.com", "password": "senha-segura-123"},
    )
    assert login_response.status_code == 200
    tokens = login_response.json()
    assert tokens["access_token"]
    assert tokens["refresh_token"]
    assert tokens["token_type"] == "bearer"


def test_login_wrong_password(client):
    client.post(
        "/api/v1/auth/register",
        json={"email": "aluno@escola.com", "display_name": "Aluno", "password": "senha-segura-123"},
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "aluno@escola.com", "password": "senha-errada"},
    )
    assert response.status_code == 401


def test_register_duplicate_email(client):
    payload = {"email": "dup@escola.com", "display_name": "Aluno", "password": "senha-segura-123"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post("/api/v1/auth/register", json=payload).status_code == 409


def test_password_is_hashed_not_plaintext(client, db):
    client.post(
        "/api/v1/auth/register",
        json={"email": "hash@escola.com", "display_name": "Aluno", "password": "senha-segura-123"},
    )
    user = db.scalar(select(User).where(User.email == "hash@escola.com"))
    assert user is not None
    assert user.password_hash != "senha-segura-123"
    assert verify_password("senha-segura-123", user.password_hash) is True


def test_refresh_token_grants_new_access(client):
    client.post(
        "/api/v1/auth/register",
        json={"email": "aluno@escola.com", "display_name": "Aluno", "password": "senha-segura-123"},
    )
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": "aluno@escola.com", "password": "senha-segura-123"},
    ).json()

    refresh_response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": login_response["refresh_token"]}
    )
    assert refresh_response.status_code == 200
    assert refresh_response.json()["access_token"]


def test_me_requires_auth(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    client.post(
        "/api/v1/auth/register",
        json={"email": "aluno@escola.com", "display_name": "Aluno", "password": "senha-segura-123"},
    )
    token = client.post(
        "/api/v1/auth/login",
        json={"email": "aluno@escola.com", "password": "senha-segura-123"},
    ).json()["access_token"]
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "aluno@escola.com"
