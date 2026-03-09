from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Gestor de Trámites"
    DATABASE_URL: str = "postgresql://admin:admin123@127.0.0.1:5433/tramites_db"
    SECRET_KEY: str = "super-secret-key-change-me-in-production" # TODO: cambiar a .env
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 horas

    model_config = SettingsConfigDict(env_file=".env")


settings = Settings()
