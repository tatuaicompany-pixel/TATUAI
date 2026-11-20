"""Concurrency test: simultaneous session starts must produce a single session."""
import threading

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from app.core.security import hash_password
from app.models import Base, StudentProfile, StudySession, Subject, User
from app.services import study_sessions as svc


def test_concurrent_start_creates_single_session(tmp_path):
    db_path = tmp_path / "concurrent.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    with engine.connect() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False)

    with Session() as s:
        user = User(
            display_name="Aluno", email="conc@escola.com",
            password_hash=hash_password("password123"),
            role="student", account_status="active",
        )
        s.add(user)
        s.flush()
        s.add(StudentProfile(user_id=user.id, enrollment_status="active", learning_preferences={}))
        s.add(Subject(name="Matemática Concorrência", is_active=True))
        s.commit()
        uid = user.id
        sid = s.scalar(select(Subject.id).where(Subject.name == "Matemática Concorrência"))

    lock_errors = []

    def worker(i):
        session = Session()
        try:
            svc.start_session(session, student_id=uid, subject_id=sid, client_event_id=f"evt-{i}")
            session.commit()
        except IntegrityError:
            pass  # service recovers internally; this is only a fallback
        except OperationalError as exc:
            lock_errors.append(str(exc))
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    with Session() as s:
        count = s.scalar(
            select(func.count())
            .select_from(StudySession)
            .where(
                StudySession.student_id == uid,
                StudySession.subject_id == sid,
                StudySession.status.in_(["active", "paused"]),
            )
        )
    assert count == 1, f"Expected 1 session, got {count}. Lock errors: {lock_errors}"
