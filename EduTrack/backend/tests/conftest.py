"""Pytest fixtures: in-memory SQLite database and TestClient."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import get_db
from app.main import app
from app.models import Base, TeacherProfile, StudentProfile, Subject, User
from app.core.security import hash_password


@pytest.fixture()
def engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db(engine):
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    yield session
    session.close()


@pytest.fixture()
def client(engine):
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def create_user(db, *, email, password="password123", role="student", name=None):
    """Helper that persists a user (and its profile) and returns it."""
    user = User(
        display_name=name or email.split("@")[0],
        email=email,
        password_hash=hash_password(password),
        role=role,
        account_status="active",
    )
    db.add(user)
    db.flush()
    if role == "teacher":
        db.add(TeacherProfile(user_id=user.id))
    elif role == "student":
        db.add(StudentProfile(user_id=user.id, enrollment_status="active", learning_preferences={}))
    db.commit()
    db.refresh(user)
    return user


def login(client, email, password="password123"):
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_headers(client, email, password="password123"):
    return {"Authorization": f"Bearer {login(client, email, password)}"}


def create_subject(db, *, name="Matemática", knowledge_area="Matemática"):
    """Helper that persists a subject and returns it."""
    subject = Subject(name=name, description="", knowledge_area=knowledge_area, is_active=True)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject
