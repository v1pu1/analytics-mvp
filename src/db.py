from urllib.parse import quote_plus

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from src.config import get_db_config


def get_engine() -> Engine:
    cfg = get_db_config()
    user = quote_plus(cfg.user)
    password = quote_plus(cfg.password)
    host = quote_plus(cfg.host)
    database = quote_plus(cfg.database)
    return create_engine(
        (
            f"postgresql+psycopg2://{user}:{password}"
            f"@{host}:{cfg.port}/{database}"
        ),
        pool_pre_ping=True,
        pool_recycle=300,
        pool_use_lifo=True,
        pool_size=5,
        max_overflow=5,
        connect_args={
            "connect_timeout": 10,
            "application_name": "vt_safety_dashboard",
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 5,
        },
    )
