"""Quiz management and attempt creation."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.db.session import get_db
from app.models import Quiz, QuizQuestion, Subject, User
from app.models.base import as_utc_naive, utcnow
from app.schemas.attempt import AttemptOut
from app.schemas.quiz import QuizCreate, QuizOut, QuestionOut, StudentQuestionOut, StudentQuizOut
from app.services import access, quizzes as quiz_svc

router = APIRouter()


def _question_out(q: QuizQuestion) -> QuestionOut:
    return QuestionOut(
        id=q.id, position=q.position, prompt=q.prompt, question_type=q.question_type,
        options=q.options, correct_answer=q.correct_answer, rubric=q.rubric,
        explanation=q.explanation, difficulty=q.difficulty,
    )


def _student_question_out(q: QuizQuestion) -> StudentQuestionOut:
    return StudentQuestionOut(
        id=q.id, position=q.position, prompt=q.prompt, question_type=q.question_type,
        options=q.options, difficulty=q.difficulty,
    )


def _quiz_out(quiz: Quiz, questions) -> QuizOut:
    return QuizOut(
        id=quiz.id, subject_id=quiz.subject_id, author_id=quiz.author_id, title=quiz.title,
        description=quiz.description, difficulty=quiz.difficulty, status=quiz.status,
        version=quiz.version, source=quiz.source, is_demo=quiz.is_demo,
        published_at=as_utc_naive(quiz.published_at), created_at=as_utc_naive(quiz.created_at),
        questions=[_question_out(q) for q in questions],
    )


def _student_quiz_out(quiz: Quiz, questions) -> StudentQuizOut:
    return StudentQuizOut(
        id=quiz.id, subject_id=quiz.subject_id, title=quiz.title,
        description=quiz.description, difficulty=quiz.difficulty, status=quiz.status,
        questions=[_student_question_out(q) for q in questions],
    )


def _attempt_out(attempt) -> AttemptOut:
    return AttemptOut(
        id=attempt.id, quiz_id=attempt.quiz_id, attempt_number=attempt.attempt_number,
        status=attempt.status, score=attempt.score, correct_count=attempt.correct_count or 0,
        incorrect_count=attempt.incorrect_count or 0, unanswered_count=attempt.unanswered_count or 0,
        questions_answered=attempt.questions_answered or 0,
        started_at=as_utc_naive(attempt.started_at), submitted_at=as_utc_naive(attempt.submitted_at),
        answers=[],
    )


def _questions_for(db: Session, quiz_id: int):
    return db.execute(
        select(QuizQuestion).where(QuizQuestion.quiz_id == quiz_id).order_by(QuizQuestion.position)
    ).scalars().all()


@router.post("", response_model=QuizOut, status_code=201)
def create_quiz(
    payload: QuizCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("admin", "teacher")),
):
    if db.get(Subject, payload.subject_id) is None:
        raise HTTPException(status_code=404, detail="Subject not found")

    quiz = Quiz(
        subject_id=payload.subject_id,
        author_id=user.id,
        title=payload.title,
        description=payload.description,
        difficulty=payload.difficulty,
        status="draft",
        source="manual",
        version=1,
    )
    db.add(quiz)
    db.flush()
    for i, q in enumerate(payload.questions, start=1):
        db.add(
            QuizQuestion(
                quiz_id=quiz.id,
                position=i,
                prompt=q.prompt,
                question_type=q.question_type,
                options=q.options,
                correct_answer=q.correct_answer,
                rubric=q.rubric,
                explanation=q.explanation,
                difficulty=q.difficulty,
            )
        )
    db.commit()
    db.refresh(quiz)
    return _quiz_out(quiz, _questions_for(db, quiz.id))


@router.get("")
def list_quizzes(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.role in ("admin", "teacher"):
        quizzes = db.execute(select(Quiz).order_by(Quiz.id.desc())).scalars().all()
        return [_quiz_out(q, _questions_for(db, q.id)) for q in quizzes]

    subject_ids = access.list_student_subject_ids(db, user.id)
    quizzes = db.execute(
        select(Quiz).where(Quiz.status == "published", Quiz.subject_id.in_(subject_ids)).order_by(Quiz.id.desc())
    ).scalars().all()
    return [_student_quiz_out(q, _questions_for(db, q.id)) for q in quizzes]


@router.get("/{quiz_id}")
def get_quiz(
    quiz_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    quiz = db.get(Quiz, quiz_id)
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found")
    questions = _questions_for(db, quiz_id)

    if user.role in ("admin", "teacher"):
        return _quiz_out(quiz, questions)

    if quiz.status != "published" or not access.student_can_access_subject(db, user.id, quiz.subject_id):
        raise HTTPException(status_code=403, detail="Quiz not available")
    return _student_quiz_out(quiz, questions)


@router.post("/{quiz_id}/publish", response_model=QuizOut)
def publish_quiz(
    quiz_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "teacher")),
):
    quiz = db.get(Quiz, quiz_id)
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found")
    quiz.status = "published"
    quiz.published_at = utcnow()
    db.commit()
    db.refresh(quiz)
    return _quiz_out(quiz, _questions_for(db, quiz_id))


@router.post("/{quiz_id}/attempts", response_model=AttemptOut, status_code=201)
def start_attempt(
    quiz_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("student")),
):
    quiz = db.get(Quiz, quiz_id)
    if quiz is None:
        raise HTTPException(status_code=404, detail="Quiz not found")
    if not access.student_can_access_subject(db, user.id, quiz.subject_id):
        raise HTTPException(status_code=403, detail="Quiz not available")
    try:
        attempt = quiz_svc.start_attempt(db, student_id=user.id, quiz_id=quiz_id)
    except quiz_svc.QuizAccessError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _attempt_out(attempt)

