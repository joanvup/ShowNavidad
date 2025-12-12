# Sistema de Control de Ventas - Show de Navidad

Aplicación web progresiva (PWA) para la gestión y venta de manillas (tickets) numerados.

## Requisitos Previos
1. Tener instalado **Python 3.x**.
2. Navegador web moderno (Chrome, Edge, Safari).

## Instalación

1. Descomprimir la carpeta del proyecto.
2. Abrir una terminal en la carpeta del proyecto.
3. Crear un entorno virtual (opcional pero recomendado):
   ```bash
   python -m venv venv
   .\venv\Scripts\activate  # En Windows
   source venv/bin/activate  # En Linux/Mac
   ```
4. Instalar las dependencias:
   ```bash
   pip install -r requirements.txt
   ```
5. Ejecutar el servidor:
   ```bash
   python app.py
   ```
6. El sistema indicará que está corriendo en http://127.0.0.1:5000
7. Abrir el navegador y acceder a http://127.0.0.1:5000

## Credenciales de Acceso

El sistema crea automáticamente un usuario administrador la primera vez:

- Usuario: admin
- Contraseña: admin123

## Funcionalidades

1. Configuración (Solo Admin)
- Ir al menú "Configuración".
- Definir nombre del evento y precio por manilla.
- Crear rangos de boletas (Ej: 1-100, 200-300).
2. Gestión de Usuarios (Solo Admin)
- Ir al menú "Usuarios".
- Crear nuevos usuarios con rol de operador (solo ventas) o admin.
3. Dashboard / Ventas
- Muestra estadísticas de recaudo y progreso.
- Venta:
   - Hacer clic en las manillas disponibles (blancas) para seleccionarlas (se ponen verdes).
   - Aparecerá una barra inferior. Clic en "Vender".
   - Ingresar el nombre de la familia y confirmar.
Las manillas vendidas aparecen tachadas en gris.

## Instalación en Móvil (PWA)
Si accede a la aplicación desde un dispositivo móvil conectado a la misma red local (usando la IP de su PC, ej: http://192.168.1.X:5000:
- Abra el menú del navegador.
- Seleccione "Instalar aplicación" o "Agregar a pantalla de inicio".
