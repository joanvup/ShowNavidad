from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

db = SQLAlchemy()

# 1. Tabla de Usuarios (Requisito: Roles admin/operador)
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), nullable=False) # 'admin' o 'operador'

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

# 2. Configuración del Sistema (Nombre evento, Precio)
class SystemConfig(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    event_name = db.Column(db.String(100), default="Show de Navidad")
    ticket_price = db.Column(db.Float, default=0.0)

# 3. Rangos de Manillas (Ej: 1-100, 200-300)
class TicketRange(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    start_num = db.Column(db.Integer, nullable=False)
    end_num = db.Column(db.Integer, nullable=False)

# 4. Registro de Ventas (Quién compró, qué número, quién vendió)
class Sale(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ticket_number = db.Column(db.Integer, nullable=False, unique=True) # El número de manilla
    family_name = db.Column(db.String(100), nullable=False)
    sale_date = db.Column(db.DateTime, default=datetime.now)
    sold_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False) # ID del vendedor
    price_at_sale = db.Column(db.Float, nullable=False) # Precio al momento de venta
    # NUEVO CAMPO: Identifica si es regalo (True) o venta (False)
    is_gift = db.Column(db.Boolean, default=False)
    # NUEVO CAMPO (Debe coincidir con lo que hicimos en el script)
    payment_type = db.Column(db.String(20), default='contado') # 'contado' o 'credito'
    