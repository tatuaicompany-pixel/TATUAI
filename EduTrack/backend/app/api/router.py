"""Aggregate all v1 routers."""
from fastapi import APIRouter

from app.api.v1 import attempts, auth, classes, health, metrics, quizzes, study_sessions, subjects, users

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(subjects.router, prefix="/subjects", tags=["subjects"])
api_router.include_router(classes.router, prefix="/classes", tags=["classes"])
api_router.include_router(study_sessions.router, prefix="/study-sessions", tags=["study-sessions"])
api_router.include_router(quizzes.router, prefix="/quizzes", tags=["quizzes"])
api_router.include_router(attempts.router, prefix="/attempts", tags=["attempts"])
api_router.include_router(metrics.router, prefix="/metrics", tags=["metrics"])
