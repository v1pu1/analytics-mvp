import os
from dataclasses import dataclass

from src.alert_catalog import all_alert_types


@dataclass(frozen=True)
class DBConfig:
    host: str
    port: int
    database: str
    user: str
    password: str


def get_db_config() -> DBConfig:
    return DBConfig(
        host=os.getenv("VT_DB_HOST"),
        port=int(os.getenv("VT_DB_PORT")),
        database=os.getenv("VT_DB_NAME"),
        user=os.getenv("VT_DB_USER"),
        password=os.getenv("VT_DB_PASSWORD"),
    )


DEFAULT_ALERT_TYPES = all_alert_types()


PRIORITY_CLIENT_IDS = [
    11080,
    11248,
    11401,
    10737,
    10758,
    11082,
    10540,
    11427,
    11388,
    11410,
    11441,
    10999,
    11428,
    11463,
    11294,
]
