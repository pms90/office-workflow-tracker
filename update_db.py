from sqlalchemy import text
from app.db import engine

def update():
    with engine.connect() as conn:
        print("Actualizando base de datos...")
        try:
            conn.execute(text("ALTER TABLE procedures ADD COLUMN IF NOT EXISTS priority VARCHAR(20) DEFAULT 'Normal'"))
            conn.commit()
            print("Estructura actualizada: Columna 'priority' añadida.")
        except Exception as e:
            print(f"Error al actualizar: {e}")
        try:
            conn.execute(text("ALTER TABLE procedures ADD COLUMN IF NOT EXISTS finished_at TIMESTAMP"))
            conn.commit()
            print("Estructura actualizada: Columna 'finished_at' añadida.")
        except Exception as e:
            print(f"Error al actualizar: {e}")
        try:
            conn.execute(text("ALTER TABLE procedures ADD COLUMN IF NOT EXISTS partido INTEGER"))
            conn.commit()
            print("Estructura actualizada: Columna 'partido' añadida.")
        except Exception as e:
            print(f"Error al actualizar: {e}")
        try:
            conn.execute(text("ALTER TABLE procedures ADD COLUMN IF NOT EXISTS partida INTEGER"))
            conn.commit()
            print("Estructura actualizada: Columna 'partida' añadida.")
        except Exception as e:
            print(f"Error al actualizar: {e}")
        try:
            conn.execute(text("UPDATE users SET role = 3 WHERE username = 'admin' AND role = 2"))
            conn.commit()
            print("Datos actualizados: el usuario 'admin' fue migrado al rol Administrador.")
        except Exception as e:
            print(f"Error al migrar roles: {e}")

if __name__ == "__main__":
    update()
