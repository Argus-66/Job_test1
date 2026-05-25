from fastapi import FastAPI, Request
from typing import Any, Dict
import re
import json

app = FastAPI()


def _extract_resume_json(prompt: str) -> dict:
    body = prompt.split("Text:\n\n", 1)[-1] if "Text:\n\n" in prompt else prompt
    lines = [line.strip() for line in body.splitlines() if line.strip()]

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", body)
    phone_match = re.search(r"(?:\+?\d[\d\s().-]{7,}\d)", body)

    name = None
    ignore = {"resume", "curriculum vitae", "cv", "profile", "experience", "education", "skills"}
    for line in lines[:8]:
        lower = line.lower()
        if lower in ignore or "@" in line or len(line) > 70:
            continue
        if sum(ch.isalpha() for ch in line) < 3:
            continue
        name = line
        break
    if not name and lines:
        name = lines[0]

    skill_keywords = [
        "Python", "JavaScript", "TypeScript", "React", "FastAPI", "Django", "Flask",
        "SQL", "Postgres", "MySQL", "SQLite", "AWS", "GCP", "Docker", "Kubernetes",
        "Linux", "Git", "Bash", "Java", "C++", "Go", "Rust", "Node.js", "Data", "ML",
        "Machine Learning", "NLP", "PyTorch", "TensorFlow",
    ]
    skills = [skill for skill in skill_keywords if re.search(rf"\b{re.escape(skill)}\b", body, flags=re.I)]

    years = 0
    year_hits = re.findall(r"(\d+(?:\.\d+)?)\+?\s+years?", body, flags=re.I)
    if year_hits:
        years = max(float(y) for y in year_hits)

    # Try to echo a structured parse that reflects the prompt content.
    return {
        "name": name or "Unknown",
        "email": email_match.group(0) if email_match else None,
        "phone": phone_match.group(0) if phone_match else None,
        "location": None,
        "skills": skills,
        "experience_years": years,
        "summary": "Auto-extracted by mock parser",
        "education": [],
        "jobs": [],
    }


@app.post("/api/generate")
async def generate(req: Request):
    payload = await req.json()
    # payload may contain nested prompt structure used by the client
    prompt = ""
    if isinstance(payload.get("prompt"), dict):
        # e.g. {"system": ..., "messages": [{"role":"user","content": "..."}]}
        messages = payload["prompt"].get("messages") or []
        if messages and isinstance(messages, list):
            # take last message content
            prompt = messages[-1].get("content", "")
    else:
        prompt = str(payload.get("prompt", ""))

    if "resume" in prompt.lower() or "name:" in prompt or "skills" in prompt.lower():
        return {"text": json.dumps(_extract_resume_json(prompt))}
    return {"text": "Hello from mock Ollama"}


@app.post("/api/embeddings")
async def embeddings(req: Request):
    payload = await req.json()
    # Accept either {'input': '...'} or {'model': ..., 'input': '...'}
    inp = payload.get('input') or payload.get('inputs')
    return {"embeddings": [[0.1, 0.2, 0.3]]}


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=11434)
