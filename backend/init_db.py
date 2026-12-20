from backend.database import Base, engine

# Import models so SQLAlchemy registers them with Base.metadata
from backend.models import Decision, Meeting, MeetingChunk, Project, Task  # noqa: F401


def init_db():
    print("Creating database tables...")
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully!")


if __name__ == "__main__":
    init_db()
