from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.api import resume as resume_router_module
from backend.api import jobs as jobs_router_module
from backend.database import init_db

app = FastAPI(title="AutoApply API", version="0.1.0")
# During local development allow the frontend origin(s). Use wildcard for convenience.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

app.include_router(resume_router_module.router, prefix="/api/resume")
app.include_router(jobs_router_module.router, prefix="/api/jobs")

@app.on_event("startup")
async def startup_event():
    await init_db()

@app.get("/health")
async def health():
    return {"status": "ok"}
