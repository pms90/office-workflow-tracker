from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os

from app.core.config import settings
from app.models.models import Base
from app.db import engine
from app.api import auth, procedures, exports, settings as settings_api

# Crear tablas en la base de datos
Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.PROJECT_NAME)

# Inclusión de Routers
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(procedures.router, prefix="/api/procedures", tags=["procedures"])
app.include_router(exports.router, prefix="/api/exports", tags=["exports"])
app.include_router(settings_api.router, prefix="/api/settings", tags=["settings"])

# Montar archivos estáticos
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def read_index():
    return FileResponse(os.path.join("static", "index.html"))


@app.get("/health")
def health_check():
    return {"status": "ok", "project": settings.PROJECT_NAME}
