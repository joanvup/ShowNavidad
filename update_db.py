import sqlite3
import os

# Ruta a la base de datos
db_path = os.path.join('instance', 'navidad.db')

if not os.path.exists(db_path):
    print(f"Error: No se encuentra la base de datos en {db_path}")
else:
    print("Conectando a la base de datos...")
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        # Intentamos agregar la columna 'payment_type'
        # Por defecto, los registros viejos quedarán como 'contado'
        cursor.execute("ALTER TABLE sale ADD COLUMN payment_type TEXT DEFAULT 'contado'")
        print("¡Éxito! Columna 'payment_type' agregada correctamente.")
    except sqlite3.OperationalError as e:
        if "duplicate column name" in str(e):
            print("Aviso: La columna 'payment_type' ya existía. No se hicieron cambios.")
        else:
            print(f"Error SQL: {e}")
            
    conn.commit()
    conn.close()
    print("Migración finalizada.")