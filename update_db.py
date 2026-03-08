from sqlalchemy import text
from app.db import engine

def update():
    with engine.connect() as conn:
        print("Actualizando base de datos...")
        try:
            # Añadir la columna priority
            conn.execute(text("ALTER TABLE procedures ADD COLUMN IF NOT EXISTS priority VARCHAR(20) DEFAULT 'Normal'"))
            conn.commit()
            print("Estructura actualizada: Columna 'priority' añadida.")
        except Exception as e:
            print(f"Error al actualizar: {e}")

if __name__ == "__main__":
    update()
