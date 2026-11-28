from __future__ import annotations

from dataclasses import dataclass
from typing import List

from dotenv import load_dotenv
import os
import logging

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    super_admin_ids: List[int]   # Super adminlar (hamma narsaga kirish)
    dekan_ids: List[int]         # Dekan va uning yordamchilari
    ayol_hodim_ids: List[int]    # Ayol hodim (nozik murojaatlar uchun)
    admin_ids: List[int]         # Jami adminlar ro'yxati
    pg_host: str
    pg_user: str
    pg_password: str
    pg_database: str
    pg_port: int
    database_url: str | None


def _parse_ids(raw: str) -> List[int]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    ids: List[int] = []
    for p in parts:
        try:
            ids.append(int(p))
        except ValueError as e:
            raise ValueError(f"Invalid ID value: {p}") from e
    return ids


def load_settings() -> Settings:
    load_dotenv()

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError("BOT_TOKEN is not set in environment")

    super_admin_ids = _parse_ids(os.getenv("ADMIN_IDS", ""))
    dekan_ids       = _parse_ids(os.getenv("DEKAN_IDS", ""))
    ayol_hodim_ids  = _parse_ids(os.getenv("AYOL_HODIM_IDS", ""))

    all_admin_ids = list(set(super_admin_ids + dekan_ids + ayol_hodim_ids))

    logger.info(
        f"Loaded admins — Super: {len(super_admin_ids)}, "
        f"Dekan: {len(dekan_ids)}, Ayol hodim: {len(ayol_hodim_ids)}"
    )

    pg_host     = os.getenv("PGHOST", "localhost").strip()
    pg_user     = os.getenv("PGUSER", "postgres").strip()
    pg_password = os.getenv("PGPASSWORD", "").strip()
    pg_database = os.getenv("PGDATABASE", "filologiya_bot").strip()
    pg_port     = int(os.getenv("PGPORT", "5432").strip() or "5432")
    database_url = os.getenv("DATABASE_URL", "").strip() or None

    return Settings(
        bot_token=bot_token,
        super_admin_ids=super_admin_ids,
        dekan_ids=dekan_ids,
        ayol_hodim_ids=ayol_hodim_ids,
        admin_ids=all_admin_ids,
        pg_host=pg_host,
        pg_user=pg_user,
        pg_password=pg_password,
        pg_database=pg_database,
        pg_port=pg_port,
        database_url=database_url,
    )
