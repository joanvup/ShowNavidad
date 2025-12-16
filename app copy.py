import os
import json
from flask import Flask, render_template, redirect, url_for, request, flash, send_file
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from functools import wraps
from models import db, User, SystemConfig, TicketRange, Sale
import io # Para manejar archivos en memoria
import pandas as pd # Para Excel
from fpdf import FPDF # Para PDF

app = Flask(__name__)
app.config['SECRET_KEY'] = 'clave_secreta_super_segura_navidad_2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///navidad.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
csrf = CSRFProtect(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Decorador para rol de Admin ---
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash("Acceso denegado. Se requiere rol de Administrador.", "error")
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# --- Rutas de Autenticación ---
@app.route('/', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('dashboard'))
        else:
            flash("Usuario o contraseña incorrectos", "error")
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash("Sesión cerrada correctamente", "success")
    return redirect(url_for('login'))

# --- Rutas Principales ---
# --- Actualización en Dashboard ---
@app.route('/dashboard')
@login_required
def dashboard():
    config = SystemConfig.query.first()
    ranges = TicketRange.query.order_by(TicketRange.start_num).all()
    
    all_sales_records = Sale.query.all() # Traer todo (Ventas y Regalos)
    
    # Separar listas
    real_sales = [s for s in all_sales_records if not s.is_gift]
    gifts = [s for s in all_sales_records if s.is_gift]
    
    # Contadores
    sold_count = len(real_sales)
    gift_count = len(gifts)
    
    # Mapa visual: Guardamos el estado ('sale' o 'gift') para pintar colores distintos
    status_map = {}
    for s in real_sales:
        status_map[s.ticket_number] = {'name': s.family_name, 'type': 'sale'}
    for g in gifts:
        status_map[g.ticket_number] = {'name': g.family_name, 'type': 'gift'}

    total_revenue = sum(s.price_at_sale for s in real_sales)
    
    total_tickets = 0
    for r in ranges:
        total_tickets += (r.end_num - r.start_num + 1)
        
    # El progreso visual (ocupación) incluye ventas + regalos
    occupied_count = sold_count + gift_count
    progress = 0
    if total_tickets > 0:
        progress = int((occupied_count / total_tickets) * 100)

    # Pasamos 'gift_count' y 'status_map' actualizado
    return render_template('dashboard.html', 
                           ranges=ranges, 
                           status_map=status_map,
                           all_sales=all_sales_records,
                           sold_count=sold_count,
                           gift_count=gift_count, # Nuevo dato
                           total_revenue=total_revenue,
                           total_tickets=total_tickets,
                           progress=progress,
                           config=config)

# --- NUEVA RUTA: Reversar Venta ---
@app.route('/sale/reverse', methods=['POST'])
@admin_required
def reverse_sale():
    try:
        tickets_json = request.form.get('tickets')
        if not tickets_json:
            flash("No seleccionaste manillas para reversar", "error")
            return redirect(url_for('dashboard'))

        tickets_to_reverse = json.loads(tickets_json)
        
        # Eliminar las ventas correspondientes a esos números
        deleted_count = 0
        for num in tickets_to_reverse:
            sale = Sale.query.filter_by(ticket_number=int(num)).first()
            if sale:
                db.session.delete(sale)
                deleted_count += 1
        
        db.session.commit()
        
        if deleted_count > 0:
            flash(f"Se han reversado {deleted_count} ventas correctamente.", "success")
        else:
            flash("No se encontraron las ventas especificadas.", "warning")
            
    except Exception as e:
        db.session.rollback()
        flash(f"Error al reversar: {str(e)}", "error")
        
    return redirect(url_for('dashboard'))

# --- Actualización en Procesar Venta/Obsequio ---
@app.route('/sale/process', methods=['POST'])
@login_required
def process_sale():
    try:
        tickets_json = request.form.get('tickets')
        family_name = request.form.get('family_name')
        sale_type = request.form.get('sale_type') # 'sale' o 'gift'
        
        if not tickets_json or not family_name:
            flash("Datos incompletos", "error")
            return redirect(url_for('dashboard'))

        selected_tickets = json.loads(tickets_json)
        config = SystemConfig.query.first()
        
        # Determinar precio y flag
        if sale_type == 'gift':
            current_price = 0.0
            is_gift_val = True
            action_verb = "obsequiaron"
        else:
            current_price = config.ticket_price
            is_gift_val = False
            action_verb = "vendieron"
        
        count_success = 0
        for num in selected_tickets:
            existing = Sale.query.filter_by(ticket_number=int(num)).first()
            if existing:
                continue 
            
            new_sale = Sale(
                ticket_number=int(num),
                family_name=family_name,
                price_at_sale=current_price,
                sold_by=current_user.id,
                is_gift=is_gift_val # Guardamos el flag
            )
            db.session.add(new_sale)
            count_success += 1
            
        db.session.commit()
        
        if count_success > 0:
            flash(f"Se {action_verb} {count_success} manillas a {family_name}", "success")
            
    except Exception as e:
        db.session.rollback()
        flash(f"Error: {str(e)}", "error")
        
    return redirect(url_for('dashboard'))

@app.route('/settings')
@admin_required
def settings():
    config = SystemConfig.query.first()
    ranges = TicketRange.query.order_by(TicketRange.start_num).all()
    return render_template('settings.html', config=config, ranges=ranges)

@app.route('/settings/update', methods=['POST'])
@admin_required
def update_settings():
    config = SystemConfig.query.first()
    config.event_name = request.form.get('event_name')
    config.ticket_price = float(request.form.get('ticket_price'))
    db.session.commit()
    flash("Configuración general actualizada", "success")
    return redirect(url_for('settings'))

@app.route('/settings/range/add', methods=['POST'])
@admin_required
def add_range():
    start = int(request.form.get('start_num'))
    end = int(request.form.get('end_num'))
    
    if start >= end:
        flash("El número inicial debe ser menor al final", "error")
    else:
        # Verificar superposición simple (opcional pero recomendado)
        overlap = TicketRange.query.filter(
            (TicketRange.start_num <= end) & (TicketRange.end_num >= start)
        ).first()
        
        if overlap:
             flash(f"El rango choca con uno existente ({overlap.start_num}-{overlap.end_num})", "error")
        else:
            new_range = TicketRange(start_num=start, end_num=end)
            db.session.add(new_range)
            db.session.commit()
            flash("Rango agregado correctamente", "success")
            
    return redirect(url_for('settings'))

@app.route('/settings/range/delete/<int:range_id>', methods=['POST'])
@admin_required
def delete_range(range_id):
    r = TicketRange.query.get(range_id)
    if r:
        db.session.delete(r)
        db.session.commit()
        flash("Rango eliminado", "success")
    return redirect(url_for('settings'))

# --- Gestión de Usuarios (CRUD) ---
@app.route('/users')
@admin_required
def manage_users():
    users = User.query.all()
    return render_template('users.html', users=users)

@app.route('/users/create', methods=['POST'])
@admin_required
def create_user():
    username = request.form.get('username')
    password = request.form.get('password')
    role = request.form.get('role')

    if User.query.filter_by(username=username).first():
        flash("El usuario ya existe", "error")
    else:
        new_user = User(username=username, role=role)
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
        flash(f"Usuario {username} creado exitosamente", "success")
    
    return redirect(url_for('manage_users'))

@app.route('/users/delete/<int:user_id>', methods=['POST'])
@admin_required
def delete_user(user_id):
    user = User.query.get(user_id)
    if user:
        if user.username == 'admin':
             flash("No se puede eliminar al superadmin", "error")
        else:
            db.session.delete(user)
            db.session.commit()
            flash("Usuario eliminado", "success")
    return redirect(url_for('manage_users'))

@app.route('/users/change_password', methods=['POST'])
@admin_required
def change_password():
    current_password = request.form.get('current_password')
    new_password = request.form.get('new_password')
    confirm_password = request.form.get('confirm_password')

    # 1. Validar que la contraseña actual sea correcta
    if not current_user.check_password(current_password):
        flash("La contraseña actual es incorrecta.", "error")
        return redirect(url_for('manage_users'))

    # 2. Validar que la nueva contraseña coincida con la confirmación
    if new_password != confirm_password:
        flash("Las nuevas contraseñas no coinciden.", "error")
        return redirect(url_for('manage_users'))

    # 3. Validar longitud mínima (seguridad básica)
    if len(new_password) < 4:
        flash("La nueva contraseña es muy corta.", "error")
        return redirect(url_for('manage_users'))

    # 4. Actualizar contraseña
    current_user.set_password(new_password)
    db.session.commit()
    
    flash("Tu contraseña ha sido actualizada exitosamente.", "success")
    return redirect(url_for('manage_users'))

# --- Inicialización ---
def init_db():
    with app.app_context():
        db.create_all()
        if not User.query.filter_by(username='admin').first():
            admin = User(username='admin', role='admin')
            admin.set_password('admin123')
            db.session.add(admin)
            
        if not SystemConfig.query.first():
            config = SystemConfig()
            db.session.add(config)
            
        db.session.commit()
# --- MÓDULO DE REPORTES (Actualizado) ---

# --- Actualización Reportes (Lógica de filtrado) ---
@app.route('/reports')
@login_required
def reports():
    config = SystemConfig.query.first()
    # Traemos todo y en el template filtramos tabs
    sales_data = db.session.query(Sale, User).join(User, Sale.sold_by == User.id).order_by(Sale.sale_date.desc()).all()
    return render_template('reports.html', sales=sales_data, config=config)

# --- Actualización Exportar (Separar excel/pdf por tipo?) ---
# Para simplificar, exportaremos TODO pero añadiremos una columna "Tipo" (Venta/Obsequio)
@app.route('/reports/export/<file_type>')
@login_required
def export_report(file_type):
    config = SystemConfig.query.first()
    event_name = config.event_name if config else "Evento"
    
    # Filtro opcional por URL ?mode=gifts
    mode = request.args.get('mode', 'all') 

    query = db.session.query(Sale, User).join(User, Sale.sold_by == User.id).order_by(Sale.ticket_number)
    
    if mode == 'gifts':
        query = query.filter(Sale.is_gift == True)
        filename_prefix = "Obsequios"
    elif mode == 'sales':
        query = query.filter(Sale.is_gift == False)
        filename_prefix = "Ventas"
    else:
        filename_prefix = "General"

    sales_data = query.all()
    
    data = []
    for sale, user in sales_data:
        data.append({
            "Tipo": "OBSEQUIO" if sale.is_gift else "VENTA",
            "Boleta": sale.ticket_number,
            "Familia/Cliente": sale.family_name,
            "Vendedor": user.username,
            "Fecha": sale.sale_date.strftime('%Y-%m-%d %H:%M'),
            "Precio": sale.price_at_sale
        })

    if file_type == 'excel':
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False)
        output.seek(0)
        return send_file(output, download_name=f"{filename_prefix}_{event_name}.xlsx", as_attachment=True)

    elif file_type == 'pdf':
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Arial", size=10)
        
        pdf.cell(0, 10, txt=f"Reporte {filename_prefix} - {event_name}", ln=True, align='C')
        pdf.ln(5)
        
        # Header
        pdf.set_fill_color(200, 220, 255)
        pdf.cell(25, 8, "Tipo", 1, 0, 'C', 1)
        pdf.cell(15, 8, "#", 1, 0, 'C', 1)
        pdf.cell(60, 8, "Familia", 1, 0, 'C', 1)
        pdf.cell(30, 8, "Vendedor", 1, 0, 'C', 1)
        pdf.cell(30, 8, "Precio", 1, 1, 'C', 1)
        
        total = 0
        for row in data:
            tipo = row['Tipo']
            # Colores para tipo
            pdf.set_text_color(200, 0, 0) if tipo == "OBSEQUIO" else pdf.set_text_color(0, 0, 0)
            
            pdf.cell(25, 8, tipo, 1)
            pdf.cell(15, 8, str(row['Boleta']), 1)
            
            pdf.set_text_color(0, 0, 0) # Reset color
            
            # Sanitizar
            fam = str(row['Familia/Cliente'])[:25].encode('latin-1', 'replace').decode('latin-1')
            pdf.cell(60, 8, fam, 1)
            pdf.cell(30, 8, str(row['Vendedor']), 1)
            pdf.cell(30, 8, f"${row['Precio']:,.0f}", 1, 1, 'R')
            total += row['Precio']

        pdf.ln(5)
        pdf.set_font("Arial", 'B', 10)
        pdf.cell(160, 8, "TOTAL DINERO RECAUDADO:", 0, 0, 'R')
        pdf.cell(30, 8, f"${total:,.0f}", 0, 1, 'R')

        response = io.BytesIO(pdf.output(dest='S').encode('latin-1'))
        return send_file(response, download_name=f"{filename_prefix}_{event_name}.pdf", mimetype='application/pdf')

    return redirect(url_for('reports'))

if __name__ == '__main__':
    if not os.path.exists('instance/navidad.db'):
        init_db()
    app.run(host='0.0.0.0', port=5000)