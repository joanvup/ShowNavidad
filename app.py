import os
import json
import io
import datetime
from functools import wraps
import pandas as pd
from fpdf import FPDF
from flask import Flask, render_template, redirect, url_for, request, flash, send_file
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect

# Importamos los modelos definidos en models.py
from models import db, User, SystemConfig, TicketRange, Sale

# --- CONFIGURACIÓN DE LA APP ---
app = Flask(__name__)
app.config['SECRET_KEY'] = 'clave_secreta_super_segura_navidad_2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///navidad.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Inicializar extensiones
db.init_app(app)
csrf = CSRFProtect(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# --- CARGADOR DE USUARIO ---
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- DECORADOR: SOLO ADMIN ---
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash("Acceso denegado. Se requiere rol de Administrador.", "error")
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

# ==========================================
# RUTAS DE AUTENTICACIÓN
# ==========================================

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

# ==========================================
# DASHBOARD Y VENTAS (CORE)
# ==========================================

@app.route('/dashboard')
@login_required
def dashboard():
    # 1. Configuración y Rangos
    config = SystemConfig.query.first()
    ranges = TicketRange.query.order_by(TicketRange.start_num).all()
    
    # 2. Obtener todas las ventas
    all_sales_records = Sale.query.all()
    
    # 3. Separar Ventas Reales de Obsequios
    real_sales = [s for s in all_sales_records if not s.is_gift]
    gifts = [s for s in all_sales_records if s.is_gift]
    
    sold_count = len(real_sales)
    gift_count = len(gifts)
    
    # 4. Calcular Recaudo Desglosado (Contado vs Crédito)
    revenue_cash = sum(s.price_at_sale for s in real_sales if s.payment_type == 'contado')
    revenue_credit = sum(s.price_at_sale for s in real_sales if s.payment_type == 'credito')
    total_revenue = revenue_cash + revenue_credit
    
    # 5. Construir Mapa Visual para el Frontend
    status_map = {}
    for s in real_sales:
        status_map[s.ticket_number] = {'name': s.family_name, 'type': 'sale'}
    for g in gifts:
        status_map[g.ticket_number] = {'name': g.family_name, 'type': 'gift'}

    # 6. Calcular Ocupación
    total_tickets = 0
    for r in ranges:
        total_tickets += (r.end_num - r.start_num + 1)
        
    occupied_count = sold_count + gift_count
    progress = 0
    if total_tickets > 0:
        progress = int((occupied_count / total_tickets) * 100)

    # 7. Renderizar
    return render_template('dashboard.html', 
                           ranges=ranges, 
                           status_map=status_map,
                           all_sales=all_sales_records, # Para el modal de detalle
                           sold_count=sold_count,
                           gift_count=gift_count,
                           total_revenue=total_revenue,
                           revenue_cash=revenue_cash,
                           revenue_credit=revenue_credit,
                           total_tickets=total_tickets,
                           progress=progress,
                           config=config)

@app.route('/sale/process', methods=['POST'])
@login_required
def process_sale():
    try:
        # Recibir datos del formulario
        tickets_json = request.form.get('tickets')
        family_name = request.form.get('family_name')
        sale_type = request.form.get('sale_type') # 'sale' o 'gift'
        payment_type = request.form.get('payment_type', 'contado') # 'contado' o 'credito'
        
        if not tickets_json or not family_name:
            flash("Datos incompletos", "error")
            return redirect(url_for('dashboard'))

        selected_tickets = json.loads(tickets_json)
        config = SystemConfig.query.first()
        
        # Configurar variables según tipo de transacción
        if sale_type == 'gift':
            current_price = 0.0
            is_gift_val = True
            final_payment_type = 'cortesia'
            action_verb = "obsequiaron"
        else:
            current_price = config.ticket_price
            is_gift_val = False
            final_payment_type = payment_type
            action_verb = "vendieron"
        
        count_success = 0
        for num in selected_tickets:
            # Doble verificación: no vender si ya existe
            existing = Sale.query.filter_by(ticket_number=int(num)).first()
            if existing:
                continue 
            
            new_sale = Sale(
                ticket_number=int(num),
                family_name=family_name,
                price_at_sale=current_price,
                sold_by=current_user.id,
                is_gift=is_gift_val,
                payment_type=final_payment_type
            )
            db.session.add(new_sale)
            count_success += 1
            
        db.session.commit()
        
        if count_success > 0:
            flash(f"Se {action_verb} {count_success} manillas correctamente.", "success")
        else:
            flash("No se pudieron procesar las manillas (tal vez ya estaban vendidas).", "warning")
            
    except Exception as e:
        db.session.rollback()
        flash(f"Error crítico: {str(e)}", "error")
        
    return redirect(url_for('dashboard'))

@app.route('/sale/reverse', methods=['POST'])
@admin_required
def reverse_sale():
    try:
        tickets_json = request.form.get('tickets')
        if not tickets_json:
            flash("No seleccionaste manillas para reversar", "error")
            return redirect(url_for('dashboard'))

        tickets_to_reverse = json.loads(tickets_json)
        
        deleted_count = 0
        for num in tickets_to_reverse:
            sale = Sale.query.filter_by(ticket_number=int(num)).first()
            if sale:
                db.session.delete(sale)
                deleted_count += 1
        
        db.session.commit()
        
        if deleted_count > 0:
            flash(f"Se anularon {deleted_count} ventas correctamente.", "success")
            
    except Exception as e:
        db.session.rollback()
        flash(f"Error al reversar: {str(e)}", "error")
        
    return redirect(url_for('dashboard'))

# ==========================================
# REPORTES Y EXPORTACIÓN
# ==========================================

# --- RUTA DE VISTA DE REPORTES ---
@app.route('/reports')
@login_required
def reports():
    config = SystemConfig.query.first()
    # Traemos todo el historial
    sales_data = db.session.query(Sale, User).join(User, Sale.sold_by == User.id).order_by(Sale.sale_date.desc()).all()
    
    # CALCULAMOS LOS TOTALES PARA LA VISTA WEB
    # Solo sumamos si NO es regalo (is_gift=False)
    total_cash = sum(s.price_at_sale for s, u in sales_data if not s.is_gift and s.payment_type == 'contado')
    total_credit = sum(s.price_at_sale for s, u in sales_data if not s.is_gift and s.payment_type == 'credito')
    total_revenue = total_cash + total_credit

    return render_template('reports.html', 
                           sales=sales_data, 
                           config=config,
                           total_cash=total_cash,
                           total_credit=total_credit,
                           total_revenue=total_revenue)

# --- RUTA DE EXPORTACIÓN (EXCEL / PDF) ---
@app.route('/reports/export/<file_type>')
@login_required
def export_report(file_type):
    config = SystemConfig.query.first()
    event_name = config.event_name if config else "Evento"
    mode = request.args.get('mode', 'all') 

    # Consulta base
    query = db.session.query(Sale, User).join(User, Sale.sold_by == User.id).order_by(Sale.ticket_number)
    
    filename_prefix = "General"
    if mode == 'gifts':
        query = query.filter(Sale.is_gift == True)
        filename_prefix = "Obsequios"
    elif mode == 'sales':
        query = query.filter(Sale.is_gift == False)
        filename_prefix = "Ventas"

    sales_data = query.all()
    
    # --- CALCULAR TOTALES DE ESTA EXPORTACIÓN ---
    # Importante: calculamos sobre los datos filtrados
    sum_cash = 0
    sum_credit = 0
    
    data = []
    for sale, user in sales_data:
        # Sumar solo si no es regalo
        if not sale.is_gift:
            if sale.payment_type == 'contado':
                sum_cash += sale.price_at_sale
            elif sale.payment_type == 'credito':
                sum_credit += sale.price_at_sale

        data.append({
            "Tipo": "OBSEQUIO" if sale.is_gift else "VENTA",
            "Pago": sale.payment_type.upper(),
            "Boleta": sale.ticket_number,
            "Familia/Cliente": sale.family_name,
            "Vendedor": user.username,
            "Fecha": sale.sale_date.strftime('%Y-%m-%d %H:%M'),
            "Precio": sale.price_at_sale
        })
    
    sum_total = sum_cash + sum_credit

    # --- EXCEL ---
    if file_type == 'excel':
        df = pd.DataFrame(data)
        
        # Agregamos filas de totales al final del DataFrame
        # Creamos una fila vacía para separar
        empty_row = {k: '' for k in data[0].keys()} if data else {}
        
        # Filas de resumen
        row_cash = empty_row.copy(); row_cash['Familia/Cliente'] = 'TOTAL CONTADO'; row_cash['Precio'] = sum_cash
        row_credit = empty_row.copy(); row_credit['Familia/Cliente'] = 'TOTAL CREDITO'; row_credit['Precio'] = sum_credit
        row_total = empty_row.copy(); row_total['Familia/Cliente'] = 'GRAN TOTAL'; row_total['Precio'] = sum_total
        
        # Añadir al DF (Método compatible con pandas modernos)
        summary_df = pd.DataFrame([empty_row, row_cash, row_credit, row_total])
        df = pd.concat([df, summary_df], ignore_index=True)

        output = io.BytesIO()
        sheet_title = event_name[:30]
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name=sheet_title)
        
        output.seek(0)
        return send_file(output, download_name=f"{filename_prefix}_{event_name}.xlsx", as_attachment=True)

    # --- PDF ---
    elif file_type == 'pdf':
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Arial", size=10)
        
        # Título
        title_text = f"Reporte {filename_prefix} - {event_name}"
        try:
            safe_title = title_text.encode('latin-1', 'replace').decode('latin-1')
        except:
            safe_title = "Reporte de Ventas"
            
        pdf.cell(0, 10, txt=safe_title, ln=True, align='C')
        pdf.ln(5)
        
        # Header Tabla
        pdf.set_fill_color(200, 220, 255)
        pdf.set_font("Arial", 'B', 9)
        pdf.cell(20, 8, "Tipo", 1, 0, 'C', 1)
        pdf.cell(20, 8, "Pago", 1, 0, 'C', 1)
        pdf.cell(15, 8, "#", 1, 0, 'C', 1)
        pdf.cell(60, 8, "Familia", 1, 0, 'C', 1)
        pdf.cell(25, 8, "Vendedor", 1, 0, 'C', 1)
        pdf.cell(25, 8, "Fecha", 1, 0, 'C', 1)
        pdf.cell(25, 8, "Precio", 1, 1, 'C', 1)
        
        pdf.set_font("Arial", size=9)
        
        for row in data:
            tipo = row['Tipo']
            pdf.set_text_color(200, 0, 0) if tipo == "OBSEQUIO" else pdf.set_text_color(0, 0, 0)
            
            pdf.cell(20, 8, tipo, 1)
            pdf.cell(20, 8, row['Pago'], 1)
            pdf.cell(15, 8, str(row['Boleta']), 1)
            
            pdf.set_text_color(0, 0, 0)
            
            fam = str(row['Familia/Cliente'])[:28].encode('latin-1', 'replace').decode('latin-1')
            vend = str(row['Vendedor'])[:12].encode('latin-1', 'replace').decode('latin-1')
            
            pdf.cell(60, 8, fam, 1)
            pdf.cell(25, 8, vend, 1)
            pdf.cell(25, 8, row['Fecha'][:10], 1)
            pdf.cell(25, 8, f"${row['Precio']:,.0f}", 1, 1, 'R')

        # --- BLOQUE DE TOTALES PDF ---
        pdf.ln(10) # Salto de línea
        
        # Cuadro de resumen a la derecha
        # Margen izquierdo grande para empujar a la derecha (110)
        pdf.set_x(110)
        pdf.set_font("Arial", '', 10)
        pdf.cell(50, 8, "Total Contado:", 1, 0, 'R')
        pdf.set_font("Arial", 'B', 10)
        pdf.cell(30, 8, f"${sum_cash:,.0f}", 1, 1, 'R')
        
        pdf.ln(8)
        pdf.set_x(110)
        pdf.set_font("Arial", '', 10)
        pdf.cell(50, 8, "Total Credito:", 1, 0, 'R')
        pdf.set_font("Arial", 'B', 10)
        pdf.cell(30, 8, f"${sum_credit:,.0f}", 1, 1, 'R')
        
        pdf.ln(8)
        pdf.set_x(110)
        pdf.set_fill_color(230, 230, 230) # Gris claro
        pdf.set_font("Arial", 'B', 11)
        pdf.cell(50, 10, "GRAN TOTAL:", 1, 0, 'R', 1)
        pdf.cell(30, 10, f"${sum_total:,.0f}", 1, 1, 'R', 1)

        response = io.BytesIO(pdf.output(dest='S').encode('latin-1'))
        return send_file(response, download_name=f"{filename_prefix}_{event_name}.pdf", mimetype='application/pdf')

    return redirect(url_for('reports'))

# ==========================================
# GESTIÓN DE USUARIOS Y CONFIGURACIÓN
# ==========================================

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
        # Verificar superposición simple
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

    if not current_user.check_password(current_password):
        flash("La contraseña actual es incorrecta.", "error")
        return redirect(url_for('manage_users'))

    if new_password != confirm_password:
        flash("Las nuevas contraseñas no coinciden.", "error")
        return redirect(url_for('manage_users'))

    if len(new_password) < 4:
        flash("La nueva contraseña es muy corta.", "error")
        return redirect(url_for('manage_users'))

    current_user.set_password(new_password)
    db.session.commit()
    
    flash("Tu contraseña ha sido actualizada exitosamente.", "success")
    return redirect(url_for('manage_users'))

# ==========================================
# INICIALIZACIÓN
# ==========================================

def init_db():
    with app.app_context():
        db.create_all()
        # Admin Default
        if not User.query.filter_by(username='admin').first():
            admin = User(username='admin', role='admin')
            admin.set_password('admin123')
            db.session.add(admin)
        
        # Config Default
        if not SystemConfig.query.first():
            config = SystemConfig()
            db.session.add(config)
            
        db.session.commit()

if __name__ == '__main__':
    if not os.path.exists('instance/navidad.db'):
        print("Creando base de datos inicial...")
        init_db()
        
    print("Iniciando Sistema de Show Navidad...")
    app.run(host='0.0.0.0', port=5000, debug=True)