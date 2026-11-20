"""Tatu_Whisper — isolated captioning core of TATU'AI (audio -> Groq Whisper -> Groq LLM -> EduTrack).

EduTrack mounts `tatu_whisper.api.router` at /api/v1/whisper; nothing else in EduTrack depends on this package.
"""
