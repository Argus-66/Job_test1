try:
    from pydantic_settings import BaseSettings
except Exception:
    from pydantic import BaseSettings
from typing import List

class AppConfig(BaseSettings):
    # Database
    database_url: str = "sqlite+aiosqlite:///./data/db/autoapply.db"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Ollama
    ollama_base_url: str = "http://localhost:11434"
    ollama_primary_model: str = "qwen2.5:7b-instruct-q4_K_M"
    ollama_fast_model: str = "mistral:7b-instruct-q4_K_M"
    ollama_reasoning_model: str = "deepseek-r1:7b-qwen-distill-q4_K_M"
    ollama_embed_model: str = "nomic-embed-text"

    # Chrome / Browser
    chrome_debug_port: int = 9222
    chrome_executable_path: str = "/opt/google/chrome/google-chrome"
    chrome_user_data_dir: str = "/home/argus/.config/google-chrome"
    chrome_profile_name: str = "Profile 1"
    # Automation visibility: False => visible browser using real profile
    automation_headless: bool = False
    # When True, the runner will treat submit button clicks as confirmed submissions
    automation_force_submit: bool = False
    # Pause in seconds after performing a submission so the browser remains visible for inspection
    automation_pause_after_submit_seconds: int = 30

    # Automation
    apply_delay_min_seconds: float = 30.0
    apply_delay_max_seconds: float = 120.0
    apply_daily_limit_linkedin: int = 75
    job_score_threshold: int = 34
    max_apply_retries: int = 3

    # Discovery
    discovery_interval_minutes: int = 120
    max_jobs_per_discovery: int = 50

    # Recruiter Email
    recruiter_email_enabled: bool = False
    gmail_address: str = "ayushhdev66@gmail.com"
    gmail_app_password: str = ""
    max_recruiter_emails_per_day: int = 30

    # User preferences (seeded from config.json)
    linkedin_profile: str = "https://www.linkedin.com/in/ayush-h-541948252/"
    min_salary_lakhs: float = 10.0
    target_salary_lakhs: float = 15.0
    work_authorization: str = "India"
    preferred_work_mode: str = "remote"
    platforms: List[str] = [
        "linkedin",
        "wellfound",
        "indeed",
        "foundit",
        "weworkremotely",
        "flexjobs",
        "remote.co"
    ]
    github: str = "https://github.com/argus-66/"

    class Config:
        env_file = ".env"


config = AppConfig()
