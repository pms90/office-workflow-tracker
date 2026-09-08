from pydantic import BaseModel, field_validator
import zoneinfo

DEFAULT_TIMEZONE = "America/Argentina/Buenos_Aires"


class SystemSettingsSchema(BaseModel):
    timezone: str = DEFAULT_TIMEZONE

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str) -> str:
        try:
            zoneinfo.ZoneInfo(v)
        except Exception:
            raise ValueError(f"Zona horaria inválida: {v}")
        return v


class SystemSettingsUpdate(BaseModel):
    timezone: str

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str) -> str:
        try:
            zoneinfo.ZoneInfo(v)
        except Exception:
            raise ValueError(f"Zona horaria inválida: {v}")
        return v
