#!/usr/bin/env python3
"""CLI helper to parse and store a resume file locally using the service.
Usage: python backend/cli/parse_resume.py /path/to/resume.pdf
"""
import sys
import asyncio
from pathlib import Path

from backend.services.resume_parser import parse_and_store_resume


async def main(path):
    p = Path(path)
    if not p.exists():
        print("File not found:", p)
        return 2
    file_hash = p.stat().st_mtime_ns.__str__()
    res = await parse_and_store_resume(str(p), file_hash)
    print("Parsed:")
    print(res)
    return 0


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: parse_resume.py /path/to/resume.pdf")
        sys.exit(2)
    asyncio.run(main(sys.argv[1]))
