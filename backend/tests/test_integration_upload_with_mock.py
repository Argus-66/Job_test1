import subprocess
import time
import os
import pytest


@pytest.mark.asyncio
async def test_integration_parse_with_mock(monkeypatch, tmp_path):
    # Start the mock Ollama server
    import sys
    env = os.environ.copy()
    env['PYTHONPATH'] = os.pathsep.join([os.getcwd(), env.get('PYTHONPATH','')])

    # If mock server already running on 11434, reuse it; otherwise start one.
    import socket
    mock_running = False
    with socket.socket() as s:
        try:
            s.settimeout(0.5)
            s.connect(('127.0.0.1', 11434))
            mock_running = True
        except Exception:
            mock_running = False

    proc = None
    if not mock_running:
        proc = subprocess.Popen([
            sys.executable,
            '-m', 'uvicorn', 'backend.llm.mock_ollama:app', '--host', '127.0.0.1', '--port', '11434'
        ], env=env)
        time.sleep(1.0)

    try:

        # Monkeypatch DB session to avoid touching real DB
        class DummySession:
            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            def add(self, obj):
                self.added = obj

            async def commit(self):
                self.committed = True

            async def refresh(self, obj):
                setattr(obj, 'id', 'int-dummy')

        monkeypatch.setattr('backend.services.resume_parser.AsyncSessionLocal', lambda: DummySession())

        # Ensure a valid .docx exists so extract_text_from_docx can open it
        try:
            from docx import Document
            doc = Document()
            doc.add_paragraph('Jane Doe')
            doc.add_paragraph('Email: jane.doe@example.com')
            doc.add_paragraph('Python, FastAPI, SQL, Docker')
            doc.add_paragraph('3 years experience building backend systems')
            doc.save(tmp_path / 'fake.docx')
        except Exception:
            (tmp_path / 'fake.docx').write_text('Jane Doe\nEmail: jane.doe@example.com\nPython, FastAPI, SQL\n3 years experience\n')

        from backend.services.resume_parser import parse_and_store_resume

        result = await parse_and_store_resume(str(tmp_path / 'fake.docx'), 'hash123')
        assert result['parsed']['name'] == 'Jane Doe'
        assert result['parsed']['email'] == 'jane.doe@example.com'
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=5)
