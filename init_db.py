from sqlalchemy.orm import Session
from app.db import SessionLocal, engine
from app.models.models import Base, Sector, User, Role, SystemSetting
from app.core.security import get_password_hash

def init():
    # Crear tablas
    Base.metadata.create_all(bind=engine)
    
    db = SessionLocal()
    try:
        # 1. Crear Sectores si no existen
        sectors_names = ["Sector A", "Sector B", "Sector C", "Sector D"]
        sector_objs = {}
        for name in sectors_names:
            sector = db.query(Sector).filter(Sector.name == name).first()
            if not sector:
                sector = Sector(name=name)
                db.add(sector)
                db.commit()
                db.refresh(sector)
            sector_objs[name] = sector

        # 2. Crear Usuario Administrador Inicial
        if not db.query(User).filter(User.username == "admin").first():
            admin_user = User(
                username="admin",
                hashed_password=get_password_hash("admin123"),
                role=Role.ADMIN
            )
            db.add(admin_user)
            db.commit()
            print("Usuario 'admin' creado (pass: admin123).")

        # 3. Crear 2 Trabajadores para el Sector A
        sector_a_id = sector_objs["Sector A"].id
        workers = [
            {"username": "trabajador1", "password": "user123"},
            {"username": "trabajador2", "password": "user123"}
        ]
        
        for w_info in workers:
            if not db.query(User).filter(User.username == w_info["username"]).first():
                worker = User(
                    username=w_info["username"],
                    hashed_password=get_password_hash(w_info["password"]),
                    role=Role.GESTOR,
                    sector_id=sector_a_id
                )
                db.add(worker)
                print(f"Usuario '{w_info['username']}' creado en Sector A (pass: {w_info['password']}).")
        
        # 4. Configuración inicial del sistema
        if not db.query(SystemSetting).filter(SystemSetting.key == "timezone").first():
            db.add(SystemSetting(key="timezone", value="America/Argentina/Buenos_Aires"))
            print("Configuración inicial creada: timezone = America/Argentina/Buenos_Aires")

        db.commit()
        print("\nBase de datos inicializada correctamente.")
            
    except Exception as e:
        print(f"Error inicializando: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    init()
