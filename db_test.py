import psycopg2
from app.core.config import settings

def test_connection():
    try:
        # Extraer parámetros de la URL de configuración
        # postgresql://user:pass@host:port/dbname
        url = settings.DATABASE_URL.replace("postgresql://", "")
        auth, rest = url.split("@")
        user, password = auth.split(":")
        host_port, dbname = rest.split("/")
        host, port = host_port.split(":")

        print(f"Probando conexión a: {host}:{port} ({dbname}) con usuario: {user}...")
        
        conn = psycopg2.connect(
            user=user,
            password=password,
            host=host,
            port=port,
            database=dbname,
            connect_timeout=3
        )
        print("¡CONEXIÓN EXITOSA!")
        conn.close()
    except Exception as e:
        print("-" * 50)
        print("ERROR AL CONECTAR:")
        try:
            # Intentar imprimir el error decodificando si falla
            print(str(e).encode('utf-8').decode('latin-1'))
        except:
            print(str(e))
        print("-" * 50)
        print("\nVerifica si:")
        print("1. El puerto 5432 ya está siendo usado por otra instancia de Postgres local.")
        print("2. Docker Desktop está corriendo y el contenedor 'gestor_tramites_db' está 'Up'.")
        print("3. Estás usando un firewall o antivirus que bloquee la conexión.")

if __name__ == "__main__":
    test_connection()
