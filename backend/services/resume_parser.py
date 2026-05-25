import fitz
from docx import Document
from typing import Dict, Any
from pathlib import Path
from backend.llm.client import llm_client, OllamaUnavailableError
from backend.llm.tasks import LLMTask
from backend.database import AsyncSessionLocal
from backend.models.resume import ResumeStore
import asyncio
import json
import re
from backend.schemas.resume_schema import ResumeParsed


async def extract_text_from_pdf(path: Path) -> str:
    doc = fitz.open(str(path))
    texts = []
    for page in doc:
        texts.append(page.get_text())
    return "\n".join(texts)


def extract_text_from_docx(path: Path) -> str:
    doc = Document(str(path))
    texts = [p.text for p in doc.paragraphs]
    return "\n".join(texts)


RESUME_PROMPT = (
    "You are a resume parser. Given the plain text of a resume, extract a JSON object with the following fields:\n"
    "name, email, phone, location, skills (list), experience_years (float), summary (short), education (list), jobs (list of {title, company, start, end, summary}).\n"
    "Return valid JSON only. If a field is missing, use null or empty list appropriately.\n\n"
    "Text:\n\n"
)


def infer_resume_fields(text: str, parsed: Dict[str, Any] | None = None) -> Dict[str, Any]:
    parsed = dict(parsed or {})
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    phone_match = re.search(r"(?:\+?\d[\d\s().-]{7,}\d)", text)

    ignore = {"resume", "curriculum vitae", "cv", "profile", "experience", "education", "skills"}
    name = parsed.get("name")
    if not name or str(name).lower() in {"mock user", "unknown", "null", "none"}:
        for line in lines[:8]:
            lower = line.lower()
            if lower in ignore:
                continue
            if "@" in line or len(line) > 70:
                continue
            if sum(ch.isalpha() for ch in line) < 3:
                continue
            name = line
            break
    if not name and lines:
        name = lines[0]

    keywords = [
        "python", "javascript", "typescript", "react", "fastapi", "django", "flask",
        "sql", "postgres", "mysql", "sqlite", "aws", "gcp", "docker", "kubernetes",
        "linux", "git", "bash", "java", "c++", "go", "rust", "node", "next.js",
        "data", "ml", "machine learning", "nlp", "pytorch", "tensorflow",
    ]
    skills = list(dict.fromkeys([k.title() if k.islower() else k for k in keywords if re.search(rf"\b{re.escape(k)}\b", text, flags=re.I)]))
    if parsed.get("skills"):
        merged = []
        for item in list(parsed.get("skills") or []) + skills:
            if item not in merged:
                merged.append(item)
        skills = merged

    years = parsed.get("experience_years")
    if years in (None, "", 0):
        year_hits = re.findall(r"(\d+(?:\.\d+)?)\+?\s+years?", text, flags=re.I)
        if year_hits:
            years = float(max(float(y) for y in year_hits))

    summary = parsed.get("summary")
    if not summary:
        summary = "Auto-extracted resume profile"

    merged = dict(parsed)
    merged.update(
        {
            "name": name,
            "email": parsed.get("email") or (email_match.group(0) if email_match else None),
            "phone": parsed.get("phone") or (phone_match.group(0) if phone_match else None),
            "skills": skills,
            "experience_years": years,
            "summary": summary,
        }
    )
    return merged


def infer_resume_tags(text: str, parsed: Dict[str, Any] | None = None) -> Dict[str, Any]:
    parsed = dict(parsed or {})
    searchable = " ".join(
        [
            text,
            " ".join([str(item) for item in parsed.get("skills") or []]),
            str(parsed.get("summary") or ""),
            str(parsed.get("name") or ""),
        ]
    ).lower()
    tag_map = {
        "data_engineer": ["airflow", "etl", "sql", "data", "warehouse", "pipeline", "analytics", "bigquery", "snowflake"],
        "fullstack": ["react", "frontend", "backend", "typescript", "javascript", "next.js", "node", "api"],
        "backend": ["fastapi", "django", "flask", "api", "postgres", "sqlalchemy", "microservice"],
        "devops": ["docker", "kubernetes", "terraform", "ci/cd", "linux", "aws", "observability"],
        "automation": ["automation", "testing", "qa", "scripting", "playwright", "selenium"],
        "ai_ml": ["llm", "machine learning", "ml", "pytorch", "tensorflow", "prompt", "rag"],
        "frontend": ["react", "javascript", "typescript", "css", "html", "ui"],
        "platform": ["platform", "reliability", "infrastructure", "kubernetes", "docker", "ops"],
    }
    tags = []
    for tag, keywords in tag_map.items():
        if any(keyword in searchable for keyword in keywords):
            tags.append(tag)

    if not tags:
        tags = ["generalist"]

    primary_role = parsed.get("primary_role")
    if not primary_role:
        priority = ["data_engineer", "fullstack", "backend", "devops", "automation", "ai_ml", "frontend", "platform"]
        for candidate in priority:
            if candidate in tags:
                primary_role = candidate
                break
        if not primary_role:
            primary_role = tags[0]

    parsed["tags"] = list(dict.fromkeys(list(parsed.get("tags") or []) + tags))
    parsed["primary_role"] = primary_role
    return parsed


async def parse_resume_text(text: str) -> tuple[Dict[str, Any], Any | None]:
    parsed: Dict[str, Any] = {}
    embedding = None
    try:
        prompt = RESUME_PROMPT + text
        resp = await llm_client.complete(LLMTask.RESUME_PARSE, prompt, system="You are a helpful resume parser.")
        try:
            parsed = json.loads(resp)
        except Exception:
            m = re.search(r"\{.*\}", resp, flags=re.S)
            if m:
                try:
                    parsed = json.loads(m.group(0))
                except Exception:
                    parsed = {"raw_response": resp}
            else:
                parsed = {"raw_response": resp}

        if isinstance(parsed, dict):
            try:
                parsed = ResumeParsed.model_validate(parsed).model_dump()
            except Exception:
                pass

        try:
            embedding = await llm_client.embed(text[:2000])
        except Exception:
            embedding = None
    except OllamaUnavailableError:
        parsed = {"raw_text_snippet": text[:1000]}

    if isinstance(parsed, dict):
        parsed = infer_resume_fields(text, parsed)
        parsed = infer_resume_tags(text, parsed)
    return parsed, embedding


async def parse_and_store_resume(file_path: str, file_hash: str) -> Dict[str, Any]:
    path = Path(file_path)
    text = ""
    if path.suffix.lower() == ".pdf":
        text = await extract_text_from_pdf(path)
    elif path.suffix.lower() == ".docx":
        text = extract_text_from_docx(path)
    else:
        # fallback: read raw bytes as text
        text = path.read_text(errors="ignore")

    parsed, embedding = await parse_resume_text(text)

    # Persist to DB
    async with AsyncSessionLocal() as session:
        resume = ResumeStore(
            file_path=str(path),
            file_hash=file_hash,
            raw_text=text,
            parsed=parsed,
            embedding=embedding,
            name=parsed.get("name") if isinstance(parsed, dict) else None,
            email=parsed.get("email") if isinstance(parsed, dict) else None,
            phone=parsed.get("phone") if isinstance(parsed, dict) else None,
            location=parsed.get("location") if isinstance(parsed, dict) else None,
            skills=parsed.get("skills") if isinstance(parsed, dict) else None,
            experience_years=parsed.get("experience_years") if isinstance(parsed, dict) else None,
        )
        session.add(resume)
        await session.commit()
        await session.refresh(resume)

    return {
        "id": resume.id,
        "file_path": resume.file_path,
        "file_hash": resume.file_hash,
        "parsed": resume.parsed,
    }


async def reparse_resume(resume_id: str) -> Dict[str, Any]:
    async with AsyncSessionLocal() as session:
        resume = await session.get(ResumeStore, resume_id)
        if not resume:
            raise ValueError("Resume not found")
        path = Path(resume.file_path)
        text = resume.raw_text or ""
        if not text and path.exists():
            if path.suffix.lower() == ".pdf":
                text = await extract_text_from_pdf(path)
            elif path.suffix.lower() == ".docx":
                text = extract_text_from_docx(path)
            else:
                text = path.read_text(errors="ignore")

        parsed, embedding = await parse_resume_text(text)
        resume.raw_text = text
        resume.parsed = parsed
        resume.embedding = embedding
        resume.name = parsed.get("name")
        resume.email = parsed.get("email")
        resume.phone = parsed.get("phone")
        resume.location = parsed.get("location")
        resume.skills = parsed.get("skills")
        resume.experience_years = parsed.get("experience_years")
        await session.commit()
        await session.refresh(resume)
    return {"id": resume.id, "file_path": resume.file_path, "file_hash": resume.file_hash, "parsed": resume.parsed}
