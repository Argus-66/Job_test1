from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from .config import config

DATABASE_URL = config.database_url

engine = create_async_engine(DATABASE_URL, echo=False, future=True)
AsyncSessionLocal = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()

# Ensure all model modules are imported and registered with SQLAlchemy's
# declarative registry as soon as Base is created. This avoids mapper
# configuration errors caused by partial imports elsewhere in the app.
import backend.models  # noqa: F401

async def init_db():
    # Import models so they are registered with Base
    # Import models in an order that ensures ForeignKey/relationships resolve
    import backend.models.recruiter  # noqa: F401
    import backend.models.job  # noqa: F401
    import backend.models.job_event  # noqa: F401
    import backend.models.resume  # noqa: F401
    import backend.models.resume_event  # noqa: F401
    import backend.models.apply_log  # noqa: F401
    import backend.models.screenshot  # noqa: F401
    import backend.models.config as config_model  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # SQLite schema sync for older dev databases: add is_active if missing.
        if DATABASE_URL.startswith('sqlite'):
            result = await conn.exec_driver_sql("PRAGMA table_info(resumes)")
            columns = [row[1] for row in result.fetchall()]
            if 'is_active' not in columns:
                await conn.exec_driver_sql("ALTER TABLE resumes ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT 0")
