import pytest
import asyncio

from types import SimpleNamespace


@pytest.mark.asyncio
async def test_parse_and_store_resume(monkeypatch, tmp_path):
    # Provide a fake text extractor for .docx files
    sample_text = "Name: Test User\nemail: test@example.com\nSkills: Python, SQL\nExperience: 4 years"

    def fake_extract(path):
        return sample_text

    async def fake_complete(task, prompt, system=None):
        # Return a valid JSON string the parser will load
        return '{"name":"Test User","email":"test@example.com","skills":["Python","SQL"],"experience_years":4.0}'

    async def fake_embed(text):
        return [0.1, 0.2, 0.3]

    monkeypatch.setattr('backend.services.resume_parser.extract_text_from_docx', fake_extract)
    monkeypatch.setattr('backend.llm.client.llm_client.complete', fake_complete)
    monkeypatch.setattr('backend.llm.client.llm_client.embed', fake_embed)

    # Create a dummy async session context manager to avoid touching the real DB
    class DummySession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def add(self, obj):
            # store for inspection if needed
            self.added = obj

        async def commit(self):
            self.committed = True

        async def refresh(self, obj):
            # emulate DB-assigned id
            setattr(obj, 'id', 'dummy-id')

    monkeypatch.setattr('backend.services.resume_parser.AsyncSessionLocal', lambda: DummySession())

    # Call the parser - path can be any .docx path since extractor is mocked
    from backend.services.resume_parser import parse_and_store_resume

    result = await parse_and_store_resume(str(tmp_path / 'fake.docx'), 'fakehash')

    assert result['id'] == 'dummy-id'
    assert result['parsed']['name'] == 'Test User'
    assert result['parsed']['email'] == 'test@example.com'
