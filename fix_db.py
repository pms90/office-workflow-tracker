from sqlalchemy import text
from app.db import engine

def fix_enum_values():
    with engine.connect() as conn:
        print("Corrigiendo valores de prioridad...")
        try:
            # 1. Actualizar registros existentes que tengan 'Normal' a 'NORMAL'
            conn.execute(text("UPDATE procedures SET priority = 'NORMAL' WHERE priority = 'Normal'"))
            conn.execute(text("UPDATE procedures SET priority = 'ALTA' WHERE priority = 'Alta'"))
            
            # 2. Cambiar el valor por defecto de la columna
            conn.execute(text("ALTER TABLE procedures ALTER COLUMN priority SET DEFAULT 'NORMAL'"))
            
            conn.commit()
            print("Sincronización completada: Valores actualizados a MAYÚSCULAS.")
        except Exception as e:
            print(f"Error al corregir: {e}")

if __name__ == "__main__":
    fix_enum_values()
