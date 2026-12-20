import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routes.auth import router as auth_router
from backend.routes.integrations import router as integrations_router
from backend.routes.meetings import router as meetings_router
from backend.routes.projects import router as projects_router
from backend.routes.pull_requests import router as pull_requests_router
from backend.routes.tasks import router as tasks_router

load_dotenv(Path(__file__).resolve().parent / ".env")

_default_origins = "http://localhost:5173,http://127.0.0.1:5173"
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", _default_origins).split(",")
    if origin.strip()
]

app = FastAPI(
    title="Meeting2Execution API",
    description="AI Meeting-to-Action Agent with Project Intelligence, Integrations, RBAC & PR Lifecycle",
    version="4.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {
        "message": "Meeting2Execution API is running",
        "version": "4.0.0",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy"
    }


# Register routers
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(meetings_router)
app.include_router(tasks_router)
app.include_router(integrations_router)
app.include_router(pull_requests_router)
