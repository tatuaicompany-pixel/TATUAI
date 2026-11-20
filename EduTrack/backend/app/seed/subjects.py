"""Seed the default high-school subjects into the database.

Subjects are stored in the database (never hard-coded across the app),
so admins/teachers can add, edit, deactivate and reorder them later.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Subject

DEFAULT_SUBJECTS = [
    ("Matemática", "Álgebra, geometria, funções e raciocínio lógico-matemático.", "Matemática"),
    ("Português", "Gramática, interpretação e produção de texto em língua portuguesa.", "Linguagens"),
    ("Literatura", "Estudo de obras, autores e movimentos literários.", "Linguagens"),
    ("Redação", "Produção textual, argumentação e gêneros textuais.", "Linguagens"),
    ("Inglês", "Língua inglesa: leitura, escrita, escuta e fala.", "Linguagens"),
    ("História", "Processos históricos, tempo e sociedades.", "Ciências Humanas"),
    ("Geografia", "Espaço geográfico, território e questões socioambientais.", "Ciências Humanas"),
    ("Filosofia", "Pensamento crítico, ética e história da filosofia.", "Ciências Humanas"),
    ("Sociologia", "Sociedade, cultura, poder e relações sociais.", "Ciências Humanas"),
    ("Física", "Mecânica, termodinâmica, ondas e eletromagnetismo.", "Ciências da Natureza"),
    ("Química", "Estrutura da matéria, reações e transformações químicas.", "Ciências da Natureza"),
    ("Biologia", "Seres vivos, ecologia, genética e evolução.", "Ciências da Natureza"),
    ("Artes", "Linguagens artísticas, expressão e cultura visual.", "Linguagens"),
    ("Educação Física", "Corpo, movimento, saúde e práticas esportivas.", "Linguagens"),
    ("Língua Espanhola", "Língua espanhola: leitura, escrita, escuta e fala.", "Linguagens"),
]


def seed_subjects(db: Session) -> int:
    """Insert default subjects that do not exist yet. Returns number created."""
    created = 0
    for name, description, area in DEFAULT_SUBJECTS:
        exists = db.scalar(select(Subject).where(Subject.name == name))
        if exists is None:
            db.add(Subject(name=name, description=description, knowledge_area=area, is_active=True, is_demo=False))
            created += 1
    db.commit()
    return created


def main() -> None:
    db = SessionLocal()
    try:
        created = seed_subjects(db)
        print(f"Seeded {created} subjects (already existing: {len(DEFAULT_SUBJECTS) - created}).")
    finally:
        db.close()


if __name__ == "__main__":
    main()
