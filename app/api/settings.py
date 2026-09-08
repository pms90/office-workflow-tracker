from typing import List
import zoneinfo
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.models import User, Role, SystemSetting
from app.schemas.settings import SystemSettingsSchema, SystemSettingsUpdate, DEFAULT_TIMEZONE
from app.api.deps import check_role

router = APIRouter()

COMMON_TIMEZONES = [
    "America/Argentina/Buenos_Aires",
    "America/Argentina/Cordoba",
    "America/Argentina/Mendoza",
    "America/Montevideo",
    "America/Santiago",
    "America/Sao_Paulo",
    "America/Asuncion",
    "America/La_Paz",
    "America/Bogota",
    "America/Lima",
    "America/Caracas",
    "America/Mexico_City",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "Europe/Madrid",
    "Europe/London",
    "Europe/Paris",
    "UTC",
]


def get_setting_value(db: Session, key: str, default: str) -> str:
    setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    return setting.value if setting else default


def set_setting_value(db: Session, key: str, value: str):
    setting = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    if setting:
        setting.value = value
    else:
        setting = SystemSetting(key=key, value=value)
        db.add(setting)
    db.commit()


@router.get("/", response_model=SystemSettingsSchema)
def read_system_settings(db: Session = Depends(get_db)):
    tz = get_setting_value(db, "timezone", DEFAULT_TIMEZONE)
    return SystemSettingsSchema(timezone=tz)


@router.patch("/", response_model=SystemSettingsSchema)
def update_system_settings(
    settings_in: SystemSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    set_setting_value(db, "timezone", settings_in.timezone)
    return SystemSettingsSchema(timezone=settings_in.timezone)


@router.get("/timezones", response_model=List[str])
def list_available_timezones():
    all_timezones = sorted(list(zoneinfo.available_timezones()))
    remaining = [tz for tz in all_timezones if tz not in COMMON_TIMEZONES]
    return COMMON_TIMEZONES + remaining
