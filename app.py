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
@app.route('/dashboard')
@login_required
def dashboard():
    config = SystemConfig.query.first()
    ranges = TicketRange.query.order_by(TicketRange.start_num).all()
    
    # Obtenemos TODAS las ventas ordenadas por fecha reciente
    # Usamos .options(db.joinedload('user')) si tuvieras relación definida, 
    # pero aquí lo haremos simple.
    all_sales = Sale.query.order_by(Sale.sale_date.desc()).all()
    
    # Mapa para pintar la grilla { numero: 'Familia' }
    sold_map = {sale.ticket_number: sale.family_name for sale in all_sales}
    
    sold_count = len(all_sales)
    total_revenue = sum(sale.price_at_sale for sale in all_sales)
    
    total_tickets = 0
    for r in ranges:
        total_tickets += (r.end_num - r.start_num + 1)
        
    progress = 0
    if total_tickets > 0:
        progress = int((sold_count / total_tickets) * 100)

    # Pasamos 'all_sales' al template para el modal de detalle
    return render_template('dashboard.html', 
                           ranges=ranges, 
                           sold_map=sold_map,
                           all_sales=all_sales, # <--- NUEVO: Historial completo
                           sold_count=sold_count,
                           total_revenue=total_revenue,
                           total_tickets=total_tickets,
                           progress=progress)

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

@app.route('/sale/process', methods=['POST'])
@login_required
def process_sale():
    try:
        # Los tickets vienen como un string JSON desde el input hidden: "[1, 2, 5]"
        tickets_json = request.form.get('tickets')
        family_name = request.form.get('family_name')
        
        if not tickets_json or not family_name:
            flash("Datos incompletos", "error")
            return redirect(url_for('dashboard'))

        selected_tickets = json.loads(tickets_json)
        
        if not selected_tickets:
            flash("No seleccionaste ninguna manilla", "error")
            return redirect(url_for('dashboard'))

        config = SystemConfig.query.first()
        current_price = config.ticket_price
        
        # Procesar cada ticket
        count_success = 0
        for num in selected_tickets:
            # Verificar si ya está vendido (doble check de seguridad)
            existing = Sale.query.filter_by(ticket_number=int(num)).first()
            if existing:
                flash(f"La manilla #{num} ya fue vendida a {existing.family_name}", "error")
                continue # Saltar esta, seguir con las otras
            
            new_sale = Sale(
                ticket_number=int(num),
                family_name=family_name,
                price_at_sale=current_price,
                sold_by=current_user.id
            )
            db.session.add(new_sale)
            count_success += 1
            
        db.session.commit()
        
        if count_success > 0:
            flash(f"¡Venta exitosa! {count_success} manillas registradas para {family_name}", "success")
            
    except Exception as e:
        db.session.rollback()
        flash(f"Error al procesar venta: {str(e)}", "error")
        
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

@app.route('/reports')
@login_required
def reports():
    # 1. Obtener configuración para el título
    config = SystemConfig.query.first() 
    
    # 2. Consultar ventas
    sales_data = db.session.query(Sale, User).join(User, Sale.sold_by == User.id).order_by(Sale.sale_date.desc()).all()
    
    # Pasamos 'config' al template
    return render_template('reports.html', sales=sales_data, config=config)

@app.route('/reports/export/<file_type>')
@login_required
def export_report(file_type):
    # Obtener configuración para el nombre del evento
    config = SystemConfig.query.first()
    event_name = config.event_name if config else "Evento"

    sales_data = db.session.query(Sale, User).join(User, Sale.sold_by == User.id).order_by(Sale.ticket_number).all()
    
    data = []
    for sale, user in sales_data:
        data.append({
            "Boleta": sale.ticket_number,
            "Familia/Cliente": sale.family_name,
            "Vendedor": user.username,
            "Fecha": sale.sale_date.strftime('%Y-%m-%d %H:%M'),
            "Precio": sale.price_at_sale
        })

    if file_type == 'excel':
        df = pd.DataFrame(data)
        output = io.BytesIO()
        # Nombre de la hoja con el evento (limitado a 31 chars por regla de Excel)
        sheet_title = event_name[:30] 
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name=sheet_title)
        
        output.seek(0)
        return send_file(output, download_name=f"Ventas_{event_name}.xlsx", as_attachment=True)

    elif file_type == 'pdf':
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Arial", size=12)
        
        # --- TÍTULO DINÁMICO ---
        pdf.set_font("Arial", 'B', 16)
        
        # Truco para tildes en FPDF estándar: encode('latin-1', 'replace')
        title_text = f"Reporte de Ventas - {event_name}"
        try:
            safe_title = title_text.encode('latin-1', 'replace').decode('latin-1')
        except:
            safe_title = "Reporte de Ventas"

        pdf.cell(0, 10, txt=safe_title, ln=True, align='C')
        pdf.ln(10)
        
        # Encabezados
        pdf.set_font("Arial", 'B', 10)
        pdf.set_fill_color(200, 220, 255)
        pdf.cell(20, 10, "Bol #", 1, 0, 'C', 1)
        pdf.cell(60, 10, "Familia", 1, 0, 'C', 1)
        pdf.cell(30, 10, "Vendedor", 1, 0, 'C', 1)
        pdf.cell(40, 10, "Fecha", 1, 0, 'C', 1)
        pdf.cell(30, 10, "Precio", 1, 1, 'C', 1)
        
        # Filas
        pdf.set_font("Arial", size=10)
        total = 0
        for row in data:
            # Sanitizar textos para evitar error de encoding en PDF
            fam = str(row['Familia/Cliente'])[:25].encode('latin-1', 'replace').decode('latin-1')
            vend = str(row['Vendedor']).encode('latin-1', 'replace').decode('latin-1')
            
            pdf.cell(20, 10, str(row['Boleta']), 1)
            pdf.cell(60, 10, fam, 1)
            pdf.cell(30, 10, vend, 1)
            pdf.cell(40, 10, str(row['Fecha']), 1)
            pdf.cell(30, 10, f"${row['Precio']:,.0f}", 1, 1, 'R')
            total += row['Precio']
            
        # Total
        pdf.set_font("Arial", 'B', 10)
        pdf.cell(150, 10, "TOTAL RECAUDADO", 1, 0, 'R')
        pdf.cell(30, 10, f"${total:,.0f}", 1, 1, 'R')

        response = io.BytesIO(pdf.output(dest='S').encode('latin-1'))
        return send_file(response, download_name=f"Reporte_{event_name}.pdf", mimetype='application/pdf')

    return redirect(url_for('reports'))

if __name__ == '__main__':
    if not os.path.exists('instance/navidad.db'):
        init_db()
    app.run(host='0.0.0.0', port=5000)