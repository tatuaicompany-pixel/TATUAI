"""Tests for quiz creation, publishing, access control and server-side scoring."""
from conftest import auth_headers, create_subject, create_user

from app.models import ClassMember, ClassSubject, SchoolClass


def _create_class_with_student(db, student_id, subject_id):
    klass = SchoolClass(name=f"Turma {subject_id}", description="")
    db.add(klass)
    db.flush()
    db.add(ClassMember(class_id=klass.id, user_id=student_id, role="student", status="active"))
    db.add(ClassSubject(class_id=klass.id, subject_id=subject_id))
    db.commit()
    return klass


def _create_quiz(client, teacher_headers, subject_id, questions):
    payload = {
        "subject_id": subject_id,
        "title": "Quiz Teste",
        "description": "Quiz de teste",
        "questions": questions,
    }
    return client.post("/api/v1/quizzes", json=payload, headers=teacher_headers)


def test_teacher_creates_and_publishes_quiz(client, db):
    create_user(db, email="prof@escola.com", role="teacher")
    subject = create_subject(db, name="Química")
    teacher_headers = auth_headers(client, "prof@escola.com")

    r = _create_quiz(client, teacher_headers, subject.id, [
        {"prompt": "Q1", "question_type": "multiple_choice",
         "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}], "correct_answer": {"key": "A"}},
    ])
    assert r.status_code == 201, r.text
    quiz_id = r.json()["id"]
    assert r.json()["status"] == "draft"

    pub = client.post(f"/api/v1/quizzes/{quiz_id}/publish", headers=teacher_headers)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["published_at"] is not None


def test_student_cannot_create_quiz(client, db):
    create_user(db, email="aluno@escola.com", role="student")
    subject = create_subject(db, name="Química")
    student_headers = auth_headers(client, "aluno@escola.com")

    r = client.post(
        "/api/v1/quizzes",
        json={"subject_id": subject.id, "title": "X", "questions": []},
        headers=student_headers,
    )
    assert r.status_code == 403


def test_scoring_and_answer_key_isolation(client, db):
    create_user(db, email="prof@escola.com", role="teacher")
    student = create_user(db, email="aluno@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    teacher_headers = auth_headers(client, "prof@escola.com")
    student_headers = auth_headers(client, "aluno@escola.com")

    created = _create_quiz(client, teacher_headers, subject.id, [
        {"prompt": "Q1", "question_type": "multiple_choice",
         "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}], "correct_answer": {"key": "A"}},
        {"prompt": "Q2", "question_type": "multiple_choice",
         "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}], "correct_answer": {"key": "B"}},
        {"prompt": "Q3", "question_type": "multiple_choice",
         "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}], "correct_answer": {"key": "A"}},
    ])
    quiz_id = created.json()["id"]
    q_ids = [q["id"] for q in created.json()["questions"]]
    client.post(f"/api/v1/quizzes/{quiz_id}/publish", headers=teacher_headers)

    _create_class_with_student(db, student.id, subject.id)

    view = client.get(f"/api/v1/quizzes/{quiz_id}", headers=student_headers)
    assert view.status_code == 200
    for q in view.json()["questions"]:
        assert "correct_answer" not in q

    attempt = client.post(f"/api/v1/quizzes/{quiz_id}/attempts", headers=student_headers)
    assert attempt.status_code == 201, attempt.text
    attempt_id = attempt.json()["id"]

    submit = client.post(
        f"/api/v1/attempts/{attempt_id}/submit",
        json={"answers": [
            {"question_id": q_ids[0], "answer": {"key": "A"}},
            {"question_id": q_ids[1], "answer": {"key": "A"}},
        ]},
        headers=student_headers,
    )
    assert submit.status_code == 200, submit.text
    body = submit.json()
    assert body["correct_count"] == 1
    assert body["incorrect_count"] == 1
    assert body["unanswered_count"] == 1
    assert abs(body["score"] - 1 / 3) < 1e-6


def test_duplicate_submit_rejected(client, db):
    create_user(db, email="prof@escola.com", role="teacher")
    student = create_user(db, email="aluno@escola.com", role="student")
    subject = create_subject(db, name="Matemática")
    teacher_headers = auth_headers(client, "prof@escola.com")
    student_headers = auth_headers(client, "aluno@escola.com")

    created = _create_quiz(client, teacher_headers, subject.id, [
        {"prompt": "Q1", "question_type": "multiple_choice",
         "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}], "correct_answer": {"key": "A"}},
    ])
    quiz_id = created.json()["id"]
    q_id = created.json()["questions"][0]["id"]
    client.post(f"/api/v1/quizzes/{quiz_id}/publish", headers=teacher_headers)
    _create_class_with_student(db, student.id, subject.id)

    attempt_id = client.post(f"/api/v1/quizzes/{quiz_id}/attempts", headers=student_headers).json()["id"]
    answers = {"answers": [{"question_id": q_id, "answer": {"key": "A"}}]}
    assert client.post(f"/api/v1/attempts/{attempt_id}/submit", json=answers, headers=student_headers).status_code == 200
    assert client.post(f"/api/v1/attempts/{attempt_id}/submit", json=answers, headers=student_headers).status_code == 409


def test_class_isolation_for_quizzes(client, db):
    create_user(db, email="prof@escola.com", role="teacher")
    student = create_user(db, email="aluno@escola.com", role="student")
    subject_a = create_subject(db, name="Matemática")
    subject_b = create_subject(db, name="História")
    teacher_headers = auth_headers(client, "prof@escola.com")
    student_headers = auth_headers(client, "aluno@escola.com")

    quiz_b = _create_quiz(client, teacher_headers, subject_b.id, [
        {"prompt": "Q1", "question_type": "multiple_choice",
         "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}], "correct_answer": {"key": "A"}},
    ]).json()
    client.post(f"/api/v1/quizzes/{quiz_b['id']}/publish", headers=teacher_headers)

    _create_class_with_student(db, student.id, subject_a.id)

    r = client.get(f"/api/v1/quizzes/{quiz_b['id']}", headers=student_headers)
    assert r.status_code == 403

    listed = client.get("/api/v1/quizzes", headers=student_headers)
    assert listed.status_code == 200
    assert all(q["id"] != quiz_b["id"] for q in listed.json())


