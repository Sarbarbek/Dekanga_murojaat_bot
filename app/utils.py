from __future__ import annotations

from app.config import Settings


def get_admin_role(settings: Settings, user_id: int) -> str | None:
    """Admin rolini aniqlash: 'dekan', 'ayol_hodim' yoki 'super'"""
    if user_id in settings.super_admin_ids:
        return "super"
    if user_id in settings.dekan_ids:
        return "dekan"
    if user_id in settings.ayol_hodim_ids:
        return "ayol_hodim"
    return None


def is_admin(settings: Settings, user_id: int) -> bool:
    return user_id in settings.admin_ids


def is_super_admin(settings: Settings, user_id: int) -> bool:
    return user_id in settings.super_admin_ids
