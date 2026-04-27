import os
import random
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_mail import Mail, Message
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta

basedir = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-secret-key' 

# Configuración de Flask-Mail
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'electrycontrol26@gmail.com' # Correo desde el que se enviará
# IMPORTANTE: Reemplazar con la contraseña de aplicación de Google, NO tu contraseña normal.
app.config['MAIL_PASSWORD'] = 'rqbzhbdslyggulwf' 
mail = Mail(app)

# Garantizar que las carpetas existan (muy importante para entornos de producción)
os.makedirs(os.path.join(basedir, 'instance'), exist_ok=True)
UPLOAD_FOLDER = os.path.join(basedir, 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'instance', 'ecommerce.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'home' # We use modal, so we just redirect home

# --- Models ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    products = db.relationship('Product', backref='seller', lazy=True)

    def __init__(self, name, email, password_hash, phone=None, **kwargs):
        super().__init__(**kwargs)
        self.name = name
        self.email = email
        self.password_hash = password_hash
        self.phone = phone

    @property
    def average_rating(self):
        ratings = Rating.query.filter_by(ratee_id=self.id).all()
        if not ratings:
            return 0
        total_stars = sum(r.stars for r in ratings)
        return float(f"{float(total_stars) / len(ratings):.1f}")

    @property
    def rating_count(self):
        return Rating.query.filter_by(ratee_id=self.id).count()

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Integer, nullable=False) # Store in COP as int
    description = db.Column(db.Text, nullable=False)
    condition = db.Column(db.String(50), nullable=False)
    category = db.Column(db.String(50), nullable=False, default='Proyectos')
    stock = db.Column(db.Integer, nullable=False, default=1)
    is_hidden = db.Column(db.Boolean, default=False)
    image_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    reports = db.relationship('Report', backref='product', lazy=True, cascade="all, delete")

    def __init__(self, name, price, description, condition, category='Proyectos', stock=1, image_url=None, user_id=None, **kwargs):
        super().__init__(**kwargs)
        self.name = name
        self.price = price
        self.description = description
        self.condition = condition
        self.category = category
        self.stock = stock
        self.image_url = image_url
        self.user_id = user_id


class Rating(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rater_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    ratee_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    stars = db.Column(db.Integer, nullable=False)
    message = db.Column(db.String(100), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, rater_id, ratee_id, stars, message=None, **kwargs):
        super().__init__(**kwargs)
        self.rater_id = rater_id
        self.ratee_id = ratee_id
        self.stars = stars
        self.message = message

class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('product.id'), nullable=False)
    reason = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, reporter_id, product_id, reason, **kwargs):
        super().__init__(**kwargs)
        self.reporter_id = reporter_id
        self.product_id = product_id
        self.reason = reason

class PasswordResetToken(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    code = db.Column(db.String(6), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

# --- Routes ---
@app.route("/")
def home():
    products = Product.query.filter_by(is_hidden=False).filter(Product.stock > 0).order_by(Product.created_at.desc()).all()
    return render_template("index.html", products=products)

@app.route("/register", methods=['POST'])
def register():
    name = request.form.get('name')
    email = request.form.get('email')
    password = request.form.get('password')
    phone = request.form.get('phone')

    if not email or not email.lower().endswith('@campusucc.edu.co'):
        return jsonify({'success': False, 'message': 'Solo se permiten correos institucionales (@campusucc.edu.co).'})

    user = User.query.filter_by(email=email).first()
    if user:
        return jsonify({'success': False, 'message': 'El correo ya está registrado.'})

    # Generar código y guardar info en sesión
    code = str(random.randint(100000, 999999))
    session['pending_user'] = {
        'name': name,
        'email': email,
        'password_hash': generate_password_hash(password),
        'phone': phone,
        'code': code
    }
    
    # Enviar correo de verificación
    try:
        msg = Message('Verificación de Registro - ElectryControl', 
                      sender=app.config['MAIL_USERNAME'], 
                      recipients=[email])
        msg.body = f"Hola {name},\n\nTu código de verificación para crear tu cuenta es: {code}\n\nSi no fuiste tú, por favor ignora este mensaje."
        mail.send(msg)
        return jsonify({'success': True, 'message': 'Código enviado. Revisa tu correo institucional.'})
    except Exception as e:
        print(f"Error enviando correo de registro: {e}")
        return jsonify({'success': False, 'message': 'Error al enviar código. Por favor verifica los ajustes de correo.'}), 500

@app.route("/verify_registration", methods=['POST'])
def verify_registration():
    code = request.form.get('code')
    pending_user = session.get('pending_user')
    
    if not pending_user:
        return jsonify({'success': False, 'message': 'No hay un registro pendiente. Inicia el proceso nuevamente.'})
        
    if str(code).strip() != pending_user['code']:
        return jsonify({'success': False, 'message': 'El código es incorrecto.'})
        
    # Crear el usuario permanentemente
    new_user = User(
        name=pending_user['name'],
        email=pending_user['email'],
        password_hash=pending_user['password_hash'],
        phone=pending_user['phone']
    )
    db.session.add(new_user)
    db.session.commit()
    
    session.pop('pending_user', None)
    login_user(new_user)
    
    return jsonify({'success': True, 'message': 'Cuenta creada y sesion iniciada exitosamente.'})

@app.route("/login", methods=['POST'])
def login():
    email = request.form.get('email')
    password = request.form.get('password')

    user = User.query.filter_by(email=email).first()
    if user and check_password_hash(user.password_hash, password):
        login_user(user)
    else:
        flash('Revisa tus credenciales e intenta de nuevo.')
        
    return redirect(url_for('home'))

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))

@app.route("/sell", methods=['GET', 'POST'])
@login_required
def sell():
    if request.method == 'POST':
        name = request.form.get('name')
        price = request.form.get('price')
        description = request.form.get('description')
        condition = request.form.get('condition')
        category = request.form.get('category', 'Proyectos')
        stock = request.form.get('stock', 1)
        
        try:
            stock = int(stock)
            if stock < 1: stock = 1
        except ValueError:
            stock = 1
        
        # Default image if not provided
        image_url = "https://images.unsplash.com/photo-1518770660439-4636190af475?ixlib=rb-4.0.3&auto=format&fit=crop&w=400&q=80"
        
        # Handle File Upload
        if 'image' in request.files:
            file = request.files['image']
            if file and file.filename != '':
                filename = secure_filename(file.filename)
                # Ensure filename is unique by prefixing timestamp
                unique_filename = f"{int(datetime.utcnow().timestamp())}_{filename}"
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
                file.save(file_path)
                image_url = url_for('static', filename=f'uploads/{unique_filename}')

        # Clean price (remove dots if any)
        try:
            price = int(str(price).replace('.', '').replace(',', ''))
        except ValueError:
            price = 0

        new_product = Product(
            name=name,
            price=price,
            description=description,
            condition=condition,
            category=category,
            stock=stock,
            image_url=image_url,
            user_id=current_user.id
        )
        db.session.add(new_product)
        db.session.commit()
        return redirect(url_for('home'))
        
    return render_template("sell.html")

@app.route("/delete_product/<int:product_id>", methods=['POST'])
@login_required
def delete_product(product_id):
    product = Product.query.get_or_404(product_id)
    if product.user_id != current_user.id:
        flash('No tienes permiso para eliminar esta publicación.')
        return redirect(url_for('home'))
        
    db.session.delete(product)
    db.session.commit()
    flash('Publicación eliminada exitosamente.')
    return redirect(url_for('home'))

@app.route("/edit_product/<int:product_id>", methods=['GET', 'POST'])
@login_required
def edit_product(product_id):
    product = Product.query.get_or_404(product_id)
    if product.user_id != current_user.id:
        flash('No tienes permiso para editar esta publicación.')
        return redirect(url_for('home'))
        
    if request.method == 'POST':
        product.name = request.form.get('name')
        
        try:
            price = request.form.get('price')
            product.price = int(str(price).replace('.', '').replace(',', ''))
        except ValueError:
            pass # Keep old price if error
            
        product.description = request.form.get('description')
        product.condition = request.form.get('condition')
        product.category = request.form.get('category')
        
        try:
            stock = int(request.form.get('stock', 1))
            product.stock = stock if stock > 0 else 1
        except ValueError:
            pass
            
        if 'image' in request.files:
            file = request.files['image']
            if file and file.filename != '':
                filename = secure_filename(file.filename)
                unique_filename = f"{int(datetime.utcnow().timestamp())}_{filename}"
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
                file.save(file_path)
                product.image_url = url_for('static', filename=f'uploads/{unique_filename}')
                
        db.session.commit()
        flash('Publicación actualizada exitosamente.')
        return redirect(url_for('home'))
        
    return render_template("edit_product.html", product=product)

@app.route("/edit_profile", methods=['POST'])
@login_required
def edit_profile():
    phone = request.form.get('phone')
    if phone:
        current_user.phone = phone
        db.session.commit()
        flash('Perfil actualizado con éxito.')
    else:
        flash('El número de teléfono no puede estar vacío.')
    return redirect(url_for('home'))

@app.route("/report_product/<int:product_id>", methods=['POST'])
@login_required
def report_product(product_id):
    product = Product.query.get_or_404(product_id)
    reason = request.form.get('reason')
    
    if not reason:
        flash('Debe seleccionar un motivo para el reporte.')
        return redirect(url_for('home'))
        
    new_report = Report(
        reporter_id=current_user.id,
        product_id=product.id,
        reason=reason
    )
    db.session.add(new_report)
    db.session.commit()
    
    # Enviar correo cada vez que se hace un reporte
    try:
        report_msg = Message('Nuevo Reporte Recibido - ElectryControl', 
                             sender=app.config['MAIL_USERNAME'], 
                             recipients=['electrycontrol26@gmail.com'])
        report_msg.body = f"El usuario {current_user.name} ({current_user.email}) ha reportado el artículo '{product.name}' (ID: {product.id}) del vendedor {product.seller.email}.\n\nMotivo del reporte:\n{reason}"
        mail.send(report_msg)
    except Exception as e:
        print(f"Error enviando correo de nuevo reporte: {e}")
    
    # Moderación automática: Si acumula 3 o más reportes, se oculta
    if Report.query.filter_by(product_id=product.id).count() >= 3:
        product.is_hidden = True
        db.session.commit()
        try:
            msg = Message('Alerta de Sistema de Reportes - ElectryControl', 
                          sender=app.config['MAIL_USERNAME'], 
                          recipients=['electrycontrol26@gmail.com'])
            msg.body = f"Moderación Automática: El artículo '{product.name}' (ID: {product.id}) del vendedor {product.seller.email} ha sido OCULTADO automáticamente tras alcanzar 3 reportes."
            mail.send(msg)
        except:
            pass

    flash('Publicación reportada. Gracias por ayudarnos a mantener la comunidad segura.')
    return redirect(url_for('home'))

@app.route("/rate_seller/<int:seller_id>", methods=['POST'])
@login_required
def rate_seller(seller_id):
    seller = User.query.get_or_404(seller_id)
    if seller.id == current_user.id:
        flash('No puedes calificarte a ti mismo.')
        return redirect(url_for('home'))
        
    stars = request.form.get('stars', type=int)
    message = request.form.get('message')
    
    if not stars or stars < 1 or stars > 5:
        flash('Calificación de estrellas inválida.')
        return redirect(url_for('home'))
        
    existing_rating = Rating.query.filter_by(rater_id=current_user.id, ratee_id=seller.id).first()
    if existing_rating:
        existing_rating.stars = stars
        existing_rating.message = message
    else:
        new_rating = Rating(
            rater_id=current_user.id,
            ratee_id=seller.id,
            stars=stars,
            message=message
        )
        db.session.add(new_rating)
        
    db.session.commit()
    flash(f'Has calificado a {seller.name} exitosamente.')
    return redirect(url_for('home'))

@app.route("/forgot_password", methods=['POST'])
def forgot_password():
    email = request.form.get('email')
    user = User.query.filter_by(email=email).first()
    
    if user:
        # Generar código de 6 dígitos
        code = str(random.randint(100000, 999999))
        expires = datetime.utcnow() + timedelta(minutes=10) # 10 minutos
        
        # Eliminar tokens anteriores para el usuario
        PasswordResetToken.query.filter_by(user_id=user.id).delete()
        
        new_token = PasswordResetToken(user_id=user.id, code=code, expires_at=expires)
        db.session.add(new_token)
        db.session.commit()
        
        try:
            msg = Message('Código de Verificación - ElectryControl', 
                          sender=app.config['MAIL_USERNAME'], 
                          recipients=[email])
            msg.body = f"Hola {user.name},\n\nTu código para restablecer la contraseña es: {code}\n\nEste código expirará en 10 minutos.\n\nSi no solicitaste este cambio, simplemente ignora este correo."
            mail.send(msg)
            return jsonify({'success': True, 'message': 'Código enviado al correo.'})
        except Exception as e:
            print(f"Error enviando correo: {e}")
            return jsonify({'success': False, 'message': 'No se pudo enviar el correo. Verifica tu configuración de contraseña de aplicación en Gmail.'}), 500
    else:
        # Por seguridad no revelamos si existe (opcional), devolver éxito o error amigable:
        msg = 'Código enviado. si este correo se encuentra registrado en nuestro sistema recibirá un código de verificación en breves minutos.'
        return jsonify({'success': True, 'message': msg})

@app.route("/reset_password", methods=['POST'])
def reset_password():
    email = request.form.get('email')
    code = request.form.get('code')
    new_password = request.form.get('new_password')
    
    user = User.query.filter_by(email=email).first()
    if not user:
        return jsonify({'success': False, 'message': 'Usuario no encontrado.'})
        
    token = PasswordResetToken.query.filter_by(user_id=user.id, code=code).first()
    
    if not token:
        return jsonify({'success': False, 'message': 'Código incorrecto.'})
        
    if token.expires_at < datetime.utcnow():
        db.session.delete(token)
        db.session.commit()
        return jsonify({'success': False, 'message': 'El código ha expirado. Por favor, solicita uno nuevo.'})
        
    # Cambiar contraseña y limpiar tokens
    user.password_hash = generate_password_hash(new_password)
    PasswordResetToken.query.filter_by(user_id=user.id).delete()
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Contraseña actualizada. Ya puedes iniciar sesión.'})

@app.route("/search")
def search():
    query = request.args.get('q', '').lower()
    if not query:
        return jsonify([])
    
    # Simple search in name and description
    products = Product.query.filter(
        db.or_(
            Product.name.ilike(f'%{query}%'),
            Product.description.ilike(f'%{query}%')
        )
    ).limit(5).all()
    
    results = [{
        'id': p.id,
        'name': p.name,
        'price': p.price,
        'image_url': p.image_url
    } for p in products]
    
    return jsonify(results)

@app.context_processor
def inject_cart():
    cart_items = []
    cart_total = 0
    cart_count = 0
    if 'cart' in session:
        for pid, qty in session['cart'].items():
            product = db.session.get(Product, int(pid))
            if product:
                cart_items.append({'product': product, 'qty': qty})
                cart_total += product.price * qty
                cart_count += qty
    return dict(cart_items=cart_items, cart_total=cart_total, cart_count=cart_count)

@app.route("/add_cart", methods=['POST'])
@login_required
def add_cart():
    product_id = request.form.get('product_id')
    qty = int(request.form.get('qty', 1))
    
    if 'cart' not in session:
        session['cart'] = {}
        
    cart = session['cart']
    # If exists, we add
    if product_id in cart:
        cart[product_id] += qty
    else:
        cart[product_id] = qty
        
    session.modified = True
    flash('Añadido al carrito con éxito.')
    return redirect(url_for('home'))

@app.route("/remove_cart/<product_id>")
@login_required
def remove_cart(product_id):
    if 'cart' in session and product_id in session['cart']:
        del session['cart'][product_id]
        session.modified = True
        flash('Producto removido del carrito.')
    return redirect(url_for('home'))

@app.route("/checkout", methods=['POST'])
@login_required
def checkout():
    if 'cart' not in session or not session['cart']:
        flash('Tu carrito está vacío.')
        return redirect(url_for('home'))
        
    # Group products by seller
    sellers = {}
    cart_summary = []
    
    for pid, qty in session['cart'].items():
        product = db.session.get(Product, int(pid))
        if product:
            cart_summary.append(f"{qty}x {product.name}")
            seller_email = product.seller.email
            if seller_email not in sellers:
                sellers[seller_email] = []
            sellers[seller_email].append({'product': product, 'qty': qty})
            
            # Decrease stock
            product.stock = max(0, product.stock - qty)
            
    db.session.commit()
    
    # Send emails sync since threading in flask dev can drop context sometimes
    # But for speed, let's just do it directly.
    for s_email, order_items in sellers.items():
        try:
            lines = [f"- {item['qty']}x {item['product'].name}" for item in order_items]
            body = f"Hola,\n\nEl estudiante {current_user.name} está interesado en comprarte los siguientes productos:\n\n" + "\n".join(lines)
            body += f"\n\nPor favor contáctalo a su WhatsApp: {current_user.phone} o a su correo institucional: {current_user.email}"
            
            msg = Message('¡Nuevo Pedido en ElectryControl!', 
                            sender=app.config['MAIL_USERNAME'], 
                            recipients=[s_email])
            msg.body = body
            mail.send(msg)
        except Exception as e:
            print(f"Error mandando correo a proveedor {s_email}: {e}")
            
    try:
        body = "Resumen de tu lista de artículos solicitados:\n\n" + "\n".join(cart_summary)
        body += "\n\nSe ha enviado un correo directo a cada uno de los proveedores notificándoles de tu interés. Ellos se pondrán en contacto contigo."
        msg = Message('Resumen de tu Pedido - ElectryControl', 
                        sender=app.config['MAIL_USERNAME'], 
                        recipients=[current_user.email])
        msg.body = body
        mail.send(msg)
    except Exception as e:
        print(f"Error mandando correo de resumen al comprador: {e}")

    session.pop('cart', None)
    flash('¡Pedido enviado exitosamente al proveedor(es)! Revisa tu correo.')
    return redirect(url_for('home'))



# Create tables within app context if they don't exist
with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True)
