from enum import Enum

class LLMTask(str, Enum):
    RESUME_PARSE = "resume_parse"
    JD_PARSE = "jd_parse"
    SCORE_JOB = "score_job"
    ANSWER_QUESTION = "answer_question"
    WRITE_COVER_LETTER = "write_cover_letter"
    WRITE_RECRUITER_EMAIL = "write_recruiter_email"
    ANALYZE_COMPANY = "analyze_company"
