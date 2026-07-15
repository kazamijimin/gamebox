from flask import Flask, Response, render_template, request, redirect, url_for, flash, session, current_app, jsonify,send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
import os
import db_connector as db
from flask_login import LoginManager, login_user, login_required, current_user, UserMixin, logout_user
from flask_mail import Mail, Message
from itsdangerous import URLSafeTimedSerializer
from smtplib import SMTPException
import random
import smtplib
from flask_dance.contrib.google import make_google_blueprint, google
from flask_dance.contrib.facebook import make_facebook_blueprint, facebook
import re
from flask_socketio import SocketIO, join_room, leave_room, send, emit
from functools import wraps
from markupsafe import escape
from decimal import Decimal
from fpdf import FPDF
from PIL import Image
import requests, time, os
from io import BytesIO, StringIO
import pandas as pd
import csv
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
socketio = SocketIO(app)
os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = os.getenv('OAUTHLIB_INSECURE_TRANSPORT', '1')
app.secret_key = os.getenv('FLASK_SECRET_KEY', 'change-this-secret-key')
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif'}
app.config['SUPABASE_URL'] = os.getenv('SUPABASE_URL', '').rstrip('/')
app.config['SUPABASE_STORAGE_BUCKET'] = os.getenv('SUPABASE_STORAGE_BUCKET', 'product-images')
app.config['SUPABASE_SERVICE_ROLE_KEY'] = os.getenv('SUPABASE_SERVICE_ROLE_KEY')
app.config['MAIL_SERVER'] = os.getenv('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.getenv('MAIL_PORT', '587'))
app.config['MAIL_USE_TLS'] = os.getenv('MAIL_USE_TLS', 'true').lower() == 'true'
app.config['MAIL_USERNAME'] = os.getenv('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.getenv('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.getenv('MAIL_DEFAULT_SENDER', app.config['MAIL_USERNAME'])
app.config['SERVER_NAME'] = os.getenv('SERVER_NAME', 'localhost:5000')
app.jinja_env.globals.update(escapejs=escape)

def supabase_storage_url(object_path):
    if not object_path:
        return ''
    if object_path.startswith(('http://', 'https://')):
        return object_path
    supabase_url = app.config['SUPABASE_URL']
    bucket = app.config['SUPABASE_STORAGE_BUCKET']
    if not supabase_url:
        return ''
    clean_path = object_path.lstrip('/').replace('\\', '/')
    return f"{supabase_url}/storage/v1/object/public/{bucket}/{clean_path}"


def asset_url(path, prefix=''):
    if not path:
        path = 'default.png'
    if path.startswith(('http://', 'https://')):
        return path
    clean_path = path.lstrip('/').replace('\\', '/')
    if prefix and not clean_path.startswith(f'{prefix}/'):
        clean_path = f"{prefix.strip('/')}/{clean_path}"
    return supabase_storage_url(clean_path)


def upload_to_supabase_storage(file_storage, prefix):
    service_key = app.config['SUPABASE_SERVICE_ROLE_KEY']
    supabase_url = app.config['SUPABASE_URL']
    bucket = app.config['SUPABASE_STORAGE_BUCKET']
    if not service_key or not supabase_url:
        raise RuntimeError('SUPABASE_SERVICE_ROLE_KEY and SUPABASE_URL are required for uploads.')

    filename = secure_filename(file_storage.filename)
    object_path = f"{prefix.strip('/')}/{int(time.time())}_{filename}"
    upload_url = f"{supabase_url}/storage/v1/object/{bucket}/{object_path}"
    content_type = file_storage.mimetype or 'application/octet-stream'
    response = requests.post(
        upload_url,
        headers={
            'Authorization': f'Bearer {service_key}',
            'apikey': service_key,
            'Content-Type': content_type,
            'x-upsert': 'true',
        },
        data=file_storage.read(),
        timeout=30,
    )
    if response.status_code not in (200, 201):
        raise RuntimeError(f'Supabase upload failed: {response.text}')
    return supabase_storage_url(object_path)


def upload_bytes_to_supabase_storage(content, filename, prefix, content_type='application/octet-stream'):
    service_key = app.config['SUPABASE_SERVICE_ROLE_KEY']
    supabase_url = app.config['SUPABASE_URL']
    bucket = app.config['SUPABASE_STORAGE_BUCKET']
    if not service_key or not supabase_url:
        raise RuntimeError('SUPABASE_SERVICE_ROLE_KEY and SUPABASE_URL are required for uploads.')

    safe_filename = secure_filename(filename)
    object_path = f"{prefix.strip('/')}/{int(time.time())}_{safe_filename}"
    upload_url = f"{supabase_url}/storage/v1/object/{bucket}/{object_path}"
    response = requests.post(
        upload_url,
        headers={
            'Authorization': f'Bearer {service_key}',
            'apikey': service_key,
            'Content-Type': content_type,
            'x-upsert': 'true',
        },
        data=content,
        timeout=30,
    )
    if response.status_code not in (200, 201):
        raise RuntimeError(f'Supabase upload failed: {response.text}')
    return supabase_storage_url(object_path)


app.jinja_env.globals.update(asset_url=asset_url, supabase_storage_url=supabase_storage_url)
# Configure Google Login
google_bp = make_google_blueprint(
    client_id=os.getenv('GOOGLE_CLIENT_ID'),
    client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
    scope=["https://www.googleapis.com/auth/userinfo.profile", 
           "https://www.googleapis.com/auth/userinfo.email", 
           "openid"],    
    redirect_to="google_login"
    
)
app.register_blueprint(google_bp, url_prefix="/login")

# Configure Facebook Login
facebook_bp = make_facebook_blueprint(
    client_id=os.getenv('FACEBOOK_CLIENT_ID'),
    client_secret=os.getenv('FACEBOOK_CLIENT_SECRET'),
    
    redirect_to="facebook_login"

)
app.register_blueprint(facebook_bp, url_prefix="/login")

mail = Mail(app)
# messages = []

# Initialize Flask-Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'auth_page'  # Set the login view

def get_db_connection():
    try:
        conn = db.connect()
        return conn
    except db.Error as e:
        print(f"Error connecting to database: {e}")
        return None


def generate_invoice(order_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute('''
    SELECT `order`.id, `order`.quantity, `order`.price, `order`.status, `order`.payment_id, `order`.payment_method,
           product.product_name, product.product_picture, product.current_price, users.address AS customer_address, users.email AS customer_email
    FROM `order`
    JOIN product ON `order`.product_link = product.id
    JOIN users ON `order`.customer_link = users.id
    WHERE `order`.id = %s
    ''', (order_id,))
    
    order = cursor.fetchone()
    cursor.close()
    conn.close()

    if not order:
        return None

    pdf = FPDF()
    pdf.add_page()

    # Add title
    pdf.set_font("Arial", 'B', 16)
    pdf.cell(200, 10, txt="Order Invoice", ln=True, align='C')

    # Add a line break
    pdf.ln(10)

    # Add order details
    pdf.set_font("Arial", size=12)
    pdf.cell(100, 10, txt=f"Order ID: {order['id']}", ln=True)
    pdf.cell(100, 10, txt=f"Customer Email: {order['customer_email']}", ln=True)
    pdf.cell(100, 10, txt=f"Customer Address: {order['customer_address']}", ln=True)
    pdf.cell(100, 10, txt=f"Payment Method: {order['payment_method']}", ln=True)
    pdf.cell(100, 10, txt=f"Order Status: {order['status']}", ln=True)

    # Add a line break
    pdf.ln(10)

    # Add product details header
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(40, 10, txt="Product Picture", border=1)
    pdf.cell(80, 10, txt="Product Name", border=1)
    pdf.cell(30, 10, txt="Quantity", border=1)
    pdf.cell(30, 10, txt="Price", border=1)
    pdf.cell(30, 10, txt="Total", border=1)
    pdf.ln()

    # Add product details
    pdf.set_font("Arial", size=12)
    
    # Check if the product picture URL is complete or relative
    product_picture_url = order['product_picture']
    if not product_picture_url.startswith(('http://', 'https://')):
        product_picture_url = asset_url(product_picture_url)
    
    # Download the product picture
    response = requests.get(product_picture_url)
    img = Image.open(BytesIO(response.content))
    img_path = f"static/invoices/product_{order_id}.jpg"
    img.save(img_path)
    
    # Add product picture to PDF
    pdf.image(img_path, x=10, y=pdf.get_y(), w=30, h=30)
    pdf.cell(40, 30, border=1)
    pdf.cell(80, 30, txt=order['product_name'], border=1)
    pdf.cell(30, 30, txt=str(order['quantity']), border=1)
    pdf.cell(30, 30, txt=f"${order['price']}", border=1)
    pdf.cell(30, 30, txt=f"${order['quantity'] * order['price']}", border=1)
    pdf.ln(30)

    # Add a line break
    pdf.ln(10)

    # Add total amount
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(140, 10, txt="Total Amount", border=1)
    pdf.cell(30, 10, txt=f"${order['quantity'] * order['price']}", border=1)
    pdf.ln()

    # Ensure the directory exists
    os.makedirs('static/invoices', exist_ok=True)

    # Save the PDF
    pdf_file_path = f"static/invoices/invoice_{order_id}.pdf"
    pdf.output(pdf_file_path)

    return pdf_file_path

@app.route('/download_invoice/<int:order_id>', methods=['GET'])
@login_required
def download_invoice(order_id):
    pdf_file_path = generate_invoice(order_id)
    if pdf_file_path:
        return send_from_directory(directory='static/invoices', path=f'invoice_{order_id}.pdf', as_attachment=True)
    else:
        flash('Order not found', category='error')
        return redirect(url_for('order_history'))
@app.route('/profile/<path:filename>')  
def get_image(filename):
    return send_from_directory(os.path.join(current_app.root_path, 'profile'), filename)
@app.errorhandler(404)
def page_not_found(e):
    return render_template('404.html', user=current_user), 404
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']
@app.route('/chat/<int:user_id>')
@login_required  # Only logged-in users can access the chat
def chat(user_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Fetch recipient information
        cursor.execute("SELECT first_name FROM users WHERE id = %s", (user_id,))
        recipient = cursor.fetchone()

        if recipient:
            # Fetch the chat messages between the current user and the recipient
            cursor.execute("""
                SELECT m.content, m.timestamp, u.first_name as sender_name, u.image_path
                FROM messages m
                JOIN users u ON m.sender_id = u.id
                WHERE (m.sender_id = %s AND m.receiver_id = %s) OR (m.sender_id = %s AND m.receiver_id = %s)
                ORDER BY m.timestamp ASC
            """, (current_user.id, user_id, user_id, current_user.id))

            messages = cursor.fetchall()
            cursor.execute("SELECT id, first_name, image_path FROM users WHERE id != %s", (current_user.id,))
            users = cursor.fetchall()
            recipient_image = asset_url(recipient.get('image_path', 'default.png'))

            return render_template('chat.html', 
                                   user=current_user, 
                                   recipient_name=recipient['first_name'], 
                                   recipient_image=recipient_image,
                                   recipient_id=user_id,
                                   users=users,
                                   messages=messages)  # Pass messages to the template

        else:
            return "User not found", 404

    except db.Error as e:
        print(f"Database error: {e}")
        return "Database error", 500
    finally:
        cursor.close()
        conn.close()
@socketio.on('join')
def join(data):
    room = f"chat_{min(current_user.id, data['receiver_id'])}_{max(current_user.id, data['receiver_id'])}"
    join_room(room)
    send(f"{data['username']} has entered the room", to=room)


@socketio.on('leave')
def on_leave(data):
    username = data['username']
    room = data['room']
    leave_room(room)
    send(f"{username} has left the room.", to=room)

@socketio.on('message')
def handle_message(data):
    room = f"chat_{min(current_user.id, data['receiver_id'])}_{max(current_user.id, data['receiver_id'])}"
    message_content = data['message']
    sender_id = current_user.id
    receiver_id = data['receiver_id']

    # Save the message to the database
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        query = """
            INSERT INTO messages (sender_id, receiver_id, content, timestamp)
            VALUES (%s, %s, %s, %s)
        """
        cursor.execute(query, (sender_id, receiver_id, message_content, datetime.now()))
        conn.commit()
    except db.Error as e:
        print(f"Database error: {e}")
    finally:
        cursor.close()
        conn.close()

    # Emit the message to the specific room and also notify the receiver
    emit('new_message', {
        'username': data['username'],
        'message': message_content,
        'image_path': data['image_path'],
        'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }, to=room)

    # Notify the recipient if they are in a different room
    emit('receive_notification', {
        'sender_id': sender_id,
        'message': message_content,
        'timestamp': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }, room=f"chat_{receiver_id}")

@app.route('/get_messages/<int:user_id>')
@login_required  # Ensures only authenticated users can access this route
def get_messages(user_id):
    logged_in_user_id = current_user.id

    # Fetch messages between the logged-in user and the specified user using `conn`
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        query = """
            SELECT id, sender_id, receiver_id, content, timestamp
            FROM messages
            WHERE (sender_id = %s AND receiver_id = %s) OR (sender_id = %s AND receiver_id = %s)
            ORDER BY timestamp ASC
        """
        cursor.execute(query, (logged_in_user_id, user_id, user_id, logged_in_user_id))
        messages = cursor.fetchall()

        return jsonify(messages)

    except db.Error as e:
        print(f"Database error: {e}")
        return "Database error", 500
    finally:
        cursor.close()
        conn.close()

def get_all_products_with_categories():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    query = '''
        SELECT p.*, c.category_name
        FROM product p
        JOIN category c ON p.category_id = c.id
        ORDER BY c.category_name, p.product_name
    '''
    cursor.execute(query)
    products = cursor.fetchall()
    cursor.close()
    connection.close()
    return products         
# Google login route
@app.route("/google_login")
def google_login():
    conn = get_db_connection()
    if not google.authorized:
        return redirect(url_for("google.login"))

    response = google.get("/oauth2/v1/userinfo")
    if not response.ok:
        return "Could not fetch user information from Google.", 400

    user_info = response.json()
    email = user_info.get("email")
    name = user_info.get("name", "User")
    google_id = user_info.get("id")
    picture_url = user_info.get("picture")

    if not email:
        return "Error: Email not provided by Google.", 400

    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
    existing_user = cursor.fetchone()

    if existing_user:
        # Only update profile picture if current one is default.png
        if picture_url and existing_user['image_path'] == 'default.png':
            profile_pic = download_profile_picture(picture_url, existing_user["id"])
            cursor.execute("UPDATE users SET image_path = %s WHERE id = %s", 
                         (profile_pic, existing_user["id"]))
            conn.commit()

        session["user_id"] = existing_user["id"]
        session["first_name"] = existing_user["first_name"]
        session["google_login"] = True
        login_user(User.get_by_id(existing_user["id"]))
        flash(f"Welcome back, {existing_user['first_name']}!", "success")
    else:
        try:
            # New user - always get profile picture from Google
            profile_pic = 'default.png'
            if picture_url:
                profile_pic = download_profile_picture(picture_url, 0)

            cursor.execute(
                "INSERT INTO users (first_name, email, google_id, verified, image_path) VALUES (%s, %s, %s, %s, %s)",
                (name, email, google_id, True, profile_pic)
            )
            conn.commit()
            user_id = cursor.lastrowid

            if picture_url and profile_pic != 'default.png':
                new_profile_pic = download_profile_picture(picture_url, user_id)
                cursor.execute("UPDATE users SET image_path = %s WHERE id = %s", 
                             (new_profile_pic, user_id))
                conn.commit()

            session["user_id"] = user_id
            session["first_name"] = name
            session["google_login"] = True
            login_user(User.get_by_id(user_id))
            flash(f"Hello, {name}! You have been registered and logged in with Google.", "success")
        except db.Error as err:
            conn.rollback()
            print("Database Error:", err)
            return "Failed to store user in database.", 500

    cursor.close()
    conn.close()
    return redirect(url_for("home"))
def download_profile_picture(url, user_id):
    """Download profile picture from URL and upload it to Supabase Storage."""
    try:
        response = requests.get(url)
        if response.status_code == 200:
            filename = f"profile_{user_id}_{int(time.time())}.jpg"
            return upload_bytes_to_supabase_storage(
                response.content,
                filename,
                'profiles',
                response.headers.get('Content-Type', 'image/jpeg')
            )
    except Exception as e:
        print(f"Error downloading profile picture: {e}")
    return 'default.png'
# Facebook login route
@app.route("/facebook_login")
def facebook_login():
    conn = get_db_connection()
    
    # Check if authorized by Facebook OAuth
    if not facebook.authorized:
        return redirect(url_for("facebook.login"))

    # Attempt to get user info from Facebook
    response = facebook.get("/me?fields=id,name,email")
    if not response.ok:
        return "Could not fetch user information from Facebook.", 400

    try:
        user_info = response.json()
        email = user_info.get("email")
        name = user_info.get("name", "User")
        facebook_id = user_info.get("id")
    except ValueError:
        return "Error: Facebook did not return JSON data.", 400

    # Ensure email exists
    if not email:
        return "Error: Email not provided by Facebook.", 400

    # Check if the user exists in the database
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
    existing_user = cursor.fetchone()

    if existing_user:
        # Log in existing user
        session["user_id"] = existing_user["id"]
        session["first_name"] = existing_user["first_name"]
        session["login_source"] = "Facebook"
        
        # Call login_user for Flask-Login integration
        login_user(User.get_by_id(existing_user["id"]))  # Assumes `User.get_by_id` method exists
        
        flash(f"Welcome back, {existing_user['first_name']}! Logged in with Facebook.", "success")
    else:
        # Register new user if not found
        try:
            cursor.execute(
                "INSERT INTO users (first_name, email, facebook_id, verified) VALUES (%s, %s, %s, %s)",
                (name, email, facebook_id, True)  # Verified by Facebook
            )
            conn.commit()
            user_id = cursor.lastrowid
            session["user_id"] = user_id
            session["first_name"] = name
            session["login_source"] = "Facebook"
            
            # Call login_user for new user
            login_user(User.get_by_id(user_id))  # Assumes `User.get_by_id` method exists
            
            flash(f"Hello, {name}! You have been registered and logged in with Facebook.", "success")
        except db.Error as err:
            conn.rollback()
            print("Database Error:", err)
            return "Failed to store user in database.", 500

    cursor.close()
    return redirect(url_for("home"))

@app.route('/dashboard')
def dashboard():
    conn = get_db_connection()
    admin_id = session.get('user_id')
    
    cursor = conn.cursor(dictionary=True)
    
    # Check if the user is admin
    cursor.execute("SELECT is_admin FROM users WHERE id = %s", (admin_id,))
    admin_result = cursor.fetchone()
    
    if not admin_result or not admin_result['is_admin']:
        flash("Unauthorized access. Admins only.", "danger")
        return redirect(url_for('home'))  # Redirect non-admins to the home page

    # Fetch users if admin check passes
    query = "SELECT * FROM users"
    cursor.execute(query)
    users = cursor.fetchall()

    # Fetch total sales data for the chart
    sales_query = """
    SELECT p.product_name AS product_name, 
           SUM(o.price * o.quantity) AS total_sales
    FROM `order` o
    JOIN product p ON o.product_link = p.id
    GROUP BY p.product_name
    ORDER BY total_sales DESC;
"""

    # Execute the query
    cursor.execute(sales_query)
    sales_result = cursor.fetchall()
    labels = [row['product_name'] for row in sales_result]
    data = [row['total_sales'] for row in sales_result]
    cursor.close()
    conn.close()

    return render_template('dashboard/index.html', users=users, labels=labels, data=data)

def seller_required(f):
    @wraps(f)
    def decorated_fucntions(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth_page', next=request.url))
        if not current_user.is_seller:
            flash('You must be a seller to access this page', 'danger')
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_fucntions
@app.route('/vendor_dashboard')
@seller_required
def vendor_dashboard():
    user_id = current_user.id  # Assuming 'id' is the field in your user model
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Sales Data
    cursor.execute("""
        SELECT SUM(`order`.quantity) as total_units_sold, SUM(`order`.price * `order`.quantity) as total_revenue 
        FROM `order` 
        JOIN product ON `order`.product_link = product.id
        WHERE product.user_id = %s
    """, (user_id,))
    sales_data = cursor.fetchone()

    # Products Overview
    cursor.execute("""
        SELECT id, product_name, current_price, in_stock, product_picture, date_added
        FROM product 
        WHERE user_id = %s
    """, (user_id,))
    products = cursor.fetchall()

    # Orders Overview - Only fetch orders linked to products from this vendor
    cursor.execute("""
        SELECT `order`.id, `order`.quantity, `order`.status, `order`.price,
                users.image_path ,product.product_picture, users.first_name as customer_name
        FROM `order`
        JOIN product ON `order`.product_link = product.id
        JOIN users ON `order`.customer_link = users.id
        WHERE product.user_id = %s
    """, (user_id,))
    orders = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template('vendors_dashboard.html', sales_data=sales_data, products=products, orders=orders, user=current_user)
@app.route('/seller_dashboard')
@seller_required
def seller_dashboard():
    user_id = current_user.id
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT id, product_name, current_price, in_stock, product_picture, date_added
        FROM product 
        WHERE user_id = %s
    """, (user_id,))
    products = cursor.fetchall()

    # Fetch total sales data for the chart
    sales_query = """
    SELECT p.product_name AS product_name, 
           SUM(o.price * o.quantity) AS total_sales
    FROM `order` o
    JOIN product p ON o.product_link = p.id
    WHERE p.user_id = %s
    GROUP BY p.product_name
    ORDER BY total_sales DESC;
    """
    cursor.execute(sales_query, (user_id,))
    sales_result = cursor.fetchall()
    labels = [row['product_name'] for row in sales_result]
    data = [row['total_sales'] for row in sales_result]
    total_revenue = sum(data)
    cursor.close()
    conn.close()
    return render_template('vendor_seller_dashboard.html',total_revenue=total_revenue, products=products, labels=labels, data=data, user=current_user)
@app.route('/vendor_dashproducts')
@seller_required
def vendor_dashproducts():
    user_id = current_user.id  # Assuming 'id' is the field in your user model
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Sales Data
    cursor.execute("""
        SELECT SUM(`order`.quantity) as total_units_sold, SUM(`order`.price * `order`.quantity) as total_revenue 
        FROM `order` 
        JOIN product ON `order`.product_link = product.id
        WHERE product.user_id = %s
    """, (user_id,))
    sales_data = cursor.fetchone()

    # Products Overview
    cursor.execute("""
        SELECT id, product_name, current_price, in_stock, product_picture, date_added
        FROM product 
        WHERE user_id = %s
    """, (user_id,))
    products = cursor.fetchall()

    # Orders Overview - Only fetch orders linked to products from this vendor
    cursor.execute("""
        SELECT `order`.id, `order`.quantity, `order`.status, `order`.price,
                users.image_path ,product.product_picture, users.first_name as customer_name
        FROM `order`
        JOIN product ON `order`.product_link = product.id
        JOIN users ON `order`.customer_link = users.id
        WHERE product.user_id = %s
    """, (user_id,))
    orders = cursor.fetchall()

    cursor.close()
    conn.close()

    return render_template('vendor_dashproducts.html', sales_data=sales_data, products=products, orders=orders, user=current_user)
@app.route('/vendor_earnings')
@seller_required
def vendor_earnings():
    user_id = current_user.id  # Assuming 'id' is the field in your user model
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Fetch total earnings
    cursor.execute("""
        SELECT SUM(`order`.price * `order`.quantity) as total_earnings
        FROM `order`
        JOIN product ON `order`.product_link = product.id
        WHERE product.user_id = %s AND `order`.status = 'delivered'
    """, (user_id,))
    earnings_data = cursor.fetchone()

    # Fetch pending payouts
    cursor.execute("""
        SELECT SUM(amount) as pending_payouts
        FROM payouts
        WHERE user_id = %s AND status = 'pending'
    """, (user_id,))
    pending_payouts = cursor.fetchone()

    # Fetch payout history
    cursor.execute("""
        SELECT amount, status, request_date, payout_date
        FROM payouts
        WHERE user_id = %s
        ORDER BY request_date DESC
    """, (user_id,))
    payout_history = cursor.fetchall()

    cursor.close()
    conn.close()

    # Handle None case for pending_payouts
    pending_payouts_amount = pending_payouts['pending_payouts'] if pending_payouts['pending_payouts'] is not None else 0

    return render_template('vendor_earnings.html', earnings_data=earnings_data, pending_payouts={'pending_payouts': pending_payouts_amount}, payout_history=payout_history, user=current_user)
@app.route('/request_payout', methods=['POST'])
@seller_required
def request_payout():
    user_id = current_user.id  # Assuming 'id' is the field in your user model
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Fetch total earnings
    cursor.execute("""
        SELECT SUM(`order`.price * `order`.quantity) as total_earnings
        FROM `order`
        JOIN product ON `order`.product_link = product.id
        WHERE product.user_id = %s AND `order`.status = 'delivered'
    """, (user_id,))
    earnings_data = cursor.fetchone()

    # Fetch pending payouts
    cursor.execute("""
        SELECT SUM(amount) as pending_payouts
        FROM payouts
        WHERE user_id = %s AND status = 'pending'
    """, (user_id,))
    pending_payouts = cursor.fetchone()

    # Calculate available balance
    total_earnings = earnings_data['total_earnings'] or 0
    pending_payouts_amount = pending_payouts['pending_payouts'] or 0
    available_balance = total_earnings - pending_payouts_amount

    if available_balance > 0:
        # Insert a new payout request
        cursor.execute("""
            INSERT INTO payouts (user_id, amount, status, request_date)
            VALUES (%s, %s, 'pending', NOW())
        """, (user_id, available_balance))
        conn.commit()
        flash('Payout request submitted successfully!', 'success')
    else:
        flash('No available balance for payout.', 'error')

    cursor.close()
    conn.close()

    return redirect(url_for('vendor_earnings'))

@app.route('/bulk_upload', methods=['GET', 'POST'])
@seller_required
def bulk_upload():
    if request.method == 'POST':
        if 'csv_file' not in request.files:
            flash('No file uploaded', 'error')
            return redirect(request.url)
        
        file = request.files['csv_file']
        
        if file.filename == '':
            flash('No file selected', 'error')
            return redirect(request.url)
        
        if not file.filename.endswith('.csv'):
            flash('Please upload a CSV file', 'error')
            return redirect(request.url)
        
        try:
            # Read CSV file
            csv_data = StringIO(file.stream.read().decode("UTF-8"))
            df = pd.read_csv(csv_data)
            
            # Validate required columns
            required_columns = ['product_name', 'current_price', 'description', 'category_id', 'in_stock', 'image_url']
            missing_columns = [col for col in required_columns if col not in df.columns]
            
            if missing_columns:
                flash(f'Missing required columns: {", ".join(missing_columns)}', 'error')
                return redirect(request.url)
            
            successful_uploads = 0
            failed_uploads = 0
            conn = get_db_connection()
            cursor = conn.cursor()
            
            # Process each row
            for index, row in df.iterrows():
                try:
                    image_filename = None
                    if row['image_url']:
                        try:
                            response = requests.get(row['image_url'], timeout=5)
                            if response.status_code == 200:
                                ext = row['image_url'].split('.')[-1].lower()
                                if ext not in ['jpg', 'jpeg', 'png', 'gif']:
                                    ext = 'jpg'
                                filename = f"product_{int(time.time())}_{index}.{ext}"
                                image_filename = upload_bytes_to_supabase_storage(
                                    response.content,
                                    filename,
                                    'products',
                                    response.headers.get('Content-Type', 'image/jpeg')
                                )
                        except Exception as e:
                            print(f"Error downloading image for row {index}: {str(e)}")
                            
                    cursor.execute("""
                        INSERT INTO product (
                            product_name, current_price, previous_price,
                            in_stock, description, category_id, user_id,
                            date_added, product_picture
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, NOW(), %s)
                    """, (
                        row['product_name'],
                        row['current_price'],
                        row.get('previous_price', None),  # Optional field
                        row['in_stock'],
                        row['description'],
                        row['category_id'],
                        current_user.id,
                        image_filename
                    ))
                    successful_uploads += 1
                except Exception as e:
                    print(f"Error uploading row {index}: {str(e)}")
                    failed_uploads += 1
                    continue
            
            conn.commit()
            cursor.close()
            conn.close()
            
            flash(f'Upload complete. {successful_uploads} products added successfully. {failed_uploads} failures.', 'success')
            return redirect(url_for('your_products'))
            
        except Exception as e:
            flash(f'Error processing CSV: {str(e)}', 'error')
            return redirect(request.url)

    # GET request - show upload form and provide template download
    return render_template('bulk_upload.html', user=current_user)
@app.route('/download_csv_template')
@seller_required
def download_csv_template():
    # Create CSV template with headers and example data
    output = StringIO()
    writer = csv.writer(output)
    
    # Headers
    headers = [
        'product_name',
        'current_price',
        'previous_price',
        'in_stock',
        'description',
        'category_id',
        'image_url'
    ]
    writer.writerow(headers)
    
    # Example row
    example_row = [
        'Game Title',           # Product name
        '59.99',               # Current price
        '69.99',               # Previous price (optional)
        '100',                 # In stock quantity
        'Game description',    # Product description
        '1',                   # Category ID (1: Action, 2: Adventure, etc)
        'https://example.com/game-image.jpg'  # Image URL
    ]
    writer.writerow(example_row)

    # Create the response with updated filename
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={
            'Content-Disposition': 'attachment; filename=gamebox_product_template.csv',
            'Content-Type': 'text/csv; charset=utf-8'
        }
    )
@app.route('/update_order_status', methods=['POST'])
@login_required
def update_order_status():
    if 'update_order' in request.form:
        order_id = request.form['update_order']
        new_status = request.form.get(f'status_{order_id}')
        
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        
        try:
            # First get the order and product details including seller information
            cursor.execute("""
                SELECT o.*, p.product_name, p.user_id as seller_id, p.product_picture,
                       u.email as seller_email, u.first_name as seller_name,
                       c.email as customer_email, c.first_name as customer_name
                FROM `order` o
                JOIN product p ON o.product_link = p.id
                JOIN users u ON p.user_id = u.id
                JOIN users c ON o.customer_link = c.id
                WHERE o.id = %s
            """, (order_id,))
            
            order_details = cursor.fetchone()
            
            # Update order status
            cursor.execute("UPDATE `order` SET status = %s WHERE id = %s", (new_status, order_id))
            conn.commit()
            
            # If the new status is 'delivered', send email to seller
            if new_status.lower() == 'delivered':
                try:
                    msg = Message(
                        subject=f"Order #{order_id} Has Been Delivered",
                        sender=app.config['MAIL_DEFAULT_SENDER'],
                        recipients=[order_details['seller_email']]
                    )
                    
                    msg.html = render_template(
                        'email_delivery_notification.html',
                        seller_name=order_details['seller_name'],
                        order_id=order_id,
                        product_name=order_details['product_name'],
                        product_image=asset_url(order_details['product_picture']),
                        quantity=order_details['quantity'],
                        price=order_details['price'],
                        customer_name=order_details['customer_name'],
                        delivery_date=datetime.now().strftime('%B %d, %Y'),
                        dashboard_url=url_for('order_details', order_id=order_id, _external=True),
                        current_year=datetime.now().year
                    )                    
                    mail.send(msg)
                    flash("Order status updated and seller notified via email.", "success")
                except Exception as e:
                    print(f"Error sending email: {e}")
                    flash("Order status updated but failed to send email notification.", "warning")
            else:
                flash("Order status updated successfully!", "success")
                
        except Exception as e:
            conn.rollback()
            print(f"Database error: {e}")
            flash("Error updating order status.", "error")
        finally:
            cursor.close()
            conn.close()
            
    return redirect(url_for('vendor_dashboard'))

@login_manager.user_loader
def load_user(user_id):
    return User.get_by_id(user_id)
def generate_reset_token(email):
    serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])
    return serializer.dumps(email, salt='password-reset-salt')

def verify_reset_token(token, expiration=3600):
    serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])
    try:
        email = serializer.loads(token, salt='password-reset-salt', max_age=expiration)
    except Exception as e:
        current_app.logger.error(f"Error verifying token: {e}")
        return False
    return email

@app.route('/reset_password_request', methods=['GET', 'POST'])
def reset_password_request():
    if request.method == 'POST':
        email = request.form['email']
        conn = get_db_connection()
        cursor = conn.cursor()

        # Check if the user exists
        query = "SELECT * FROM users WHERE email = %s"
        cursor.execute(query, (email,))
        user = cursor.fetchone()

        if user:
            try:
                token = generate_reset_token(email)
                reset_link = url_for('reset_password', token=token, _external=True)

                msg = Message('Password Reset Request', recipients=[email])
                msg.body =f"""Subject: Password Reset Request
Dear GameBox User,

We received a request to reset the password for your account associated with this email address. If you made this request, please click the link below to reset your password:

[Password Reset Link]

For your security, this link will expire in 30 minutes. If you did not request a password reset, you can safely ignore this email, and no changes will be made to your account.

If you need further assistance, feel free to contact our support team.

Best regards,
GameBox Support Team {reset_link}"""

                print(f"Attempting to send email to {email}...")  # Debug line
                mail.send(msg)
                flash('A password reset link has been sent to your email. Kindly check your spam or inbox', category='success')
                print(f"Email sent to {email} successfully!")  # Debug line
                
            except Exception as e:
                current_app.logger.error(f"Error sending email: {e}")
                flash("There was an error sending the email. Please try again later.", category='danger')
                print(f"SMTP error: {e}")  # Debugging SMTP errors

            return redirect(url_for('home'))  # Redirect to login instead of logout

        cursor.close()
        conn.close()

    return render_template('reset_password_request.html', user=current_user)


@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    email = verify_reset_token(token)
    if not email:
        flash('The reset link is invalid or has expired.', category='info')
        return redirect(url_for('reset_password_request'))

    conn = None
    cursor = None
    try:
        if request.method == 'POST':
            new_password = request.form['password']

            # Establish a connection to the database
            conn = get_db_connection()
            cursor = conn.cursor()

            # Update the password in the database
            hashed_password = generate_password_hash(new_password)
            update_query = "UPDATE users SET password = %s WHERE email = %s"
            cursor.execute(update_query, (hashed_password, email))

            # Commit the changes to the database
            conn.commit()

            flash('Your password has been updated!', 'success')
            return redirect(url_for('login'))

    except Exception as e:
        current_app.logger.error(f"Database error: {e}")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    # Pass the token to the template
    return render_template('reset_token.html', user=current_user, token=token)


from flask_dance.contrib.google import google

@app.route("/logout")
def logout():
    session.clear()
    logout_user()
    flash("You have been logged out successfully.", "success")
    return redirect(url_for("home"))

@app.route('/update_profile', methods=['GET', 'POST'])
@login_required
def update_profile():
    if request.method == 'POST':
        # Retrieve form data
        email = request.form.get('email')
        username = request.form.get('username')
        first_name = request.form.get('first_name')
        bio = request.form.get('bio')
        address = request.form.get('address')
        # Check if profile_picture is in request files
        if 'profile_picture' in request.files:
            file = request.files['profile_picture']
            if file.filename != '' and allowed_file(file.filename):
                try:
                    image_path = upload_to_supabase_storage(file, 'profiles')
                    print("Profile picture saved successfully to Supabase Storage.")
                except Exception as e:
                    print(f"Error saving profile picture: {str(e)}")
                    image_path = current_user.image_path  # Use the current image if there's an error
            else:
                print("Invalid file or no file selected, using the current image path.")
                image_path = current_user.image_path  # Use the current image if the file is invalid
        else:
            print("No profile_picture in request.files, using the current image path.")
            image_path = current_user.image_path  # Fallback to current user's image path

        # Get the database connection
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT id FROM users WHERE username = %s AND id != %s", (username, current_user.id))
                existing_user = cursor.fetchone()
                if existing_user:
                    flash('Username already exists. Please choose a different username.', category='error')
                    return redirect(url_for('update_profile'))

                # Update user information in the database
                cursor.execute("""
                    UPDATE users SET email = %s, username = %s, first_name = %s, bio = %s, image_path = %s, address = %s WHERE id = %s
                """, (email, username, first_name, bio, image_path, address, current_user.id))
                conn.commit()

                # Reflect changes in the current_user object for the current session
                current_user.email = email
                current_user.username = username
                current_user.first_name = first_name
                current_user.bio = bio
                current_user.image_path = image_path
                current_user.address = address


                flash('Profile updated successfully!', category='success')
                print("Profile updated successfully in the database.")
            except db.Error as e:
                conn.rollback()
                print(f"Database error: {str(e)}")
                flash(f'An error occurred: {str(e)}', category='error')
            finally:
                cursor.close()
                conn.close()

        return redirect(url_for('profile'))

    return render_template('update_profile.html', user=current_user)
@app.route('/featured_products')
def featured_products():
    # conn = get_db_connection()
    # cursor = conn.cursor()
    # cursor.execute("SELECT * FROM products WHERE featured = 1")
    # featured_products = cursor.fetchall()
    return render_template('featured_products.html', user=current_user)
@app.route('/profile')
@login_required
def profile():
    # Assuming 'current_user.id' holds the logged-in user's ID
    conn = get_db_connection()  # Make sure to use your database connection method
    cursor = conn.cursor(dictionary=True)

    page = request.args.get('page', 1, type=int)
    per_page = 5
    offset = (page - 1)* per_page

    # Query to fetch all products added by the current user
    cursor.execute('''
        SELECT p.*
        FROM product p
        WHERE p.user_id = %s
    ''', (current_user.id,))
    
    # Fetch all products for the user
    user_products = cursor.fetchall()
    cursor.execute('''
        SELECT COUNT(*) AS recent_orders
        FROM `order`
        WHERE customer_link = %s
    ''', (current_user.id,))
    
    recent_orders = cursor.fetchone()['recent_orders']   

    cursor.execute('''
        SELECT COUNT(*) AS total_products
        FROM product
        WHERE user_id = %s
    ''', (current_user.id,))
    total_products = cursor.fetchone()['total_products']
    cursor.close()
    conn.close()
    total_pages = (total_products + per_page - 1) // per_page

    # Pass user_products to the template
    return render_template('viewprofile.html', user=current_user, user_products=user_products, recent_orders=recent_orders, total_pages=total_pages, current_page=page, 
)

@app.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password  = request.form.get('current_password')
        new_password =  request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')

        if not check_password_hash(current_user.password, current_password):
            flash('Current password is incorrect', category='error')
            return render_template('change_pass.html', user=current_user)

        elif new_password != confirm_password:
            flash("New or Confirm password doesn't match", "error")
            return render_template('change_pass.html', user=current_user)

        elif len(new_password) < 7:
            flash('Password is too short', 'error')
        else:
            hash_password = generate_password_hash(new_password,  method='pbkdf2:sha256')
            
            conn = get_db_connection()
            if conn:
                cursor = conn.cursor()
                try:
                    cursor.execute(""" UPDATE users SET password = %s WHERE id = %s """, (hash_password, current_user.id))
                    conn.commit()
                    flash('Password updated successfully', category='success')
                    return redirect(url_for('profile'))
                except db.Error as e:
                    conn.rollback()
                    flash(f'An error occurred: {str(e)}', category='error')
                finally:
                    cursor.close()
                    conn.close()
        return redirect(url_for('profile'))

    return render_template('change_pass.html', user=current_user)

@app.route('/', methods=['GET', 'POST'])
def home():
    search_query = request.args.get('query', '')  # Get the search query
    conn = get_db_connection()
    products_by_category = {}
    products = []
    featured_products = []
    flash_sale = []
    if conn:
        cursor = conn.cursor(dictionary=True)
        
        # Modify query based on search input
        if search_query:
            cursor.execute('''
                SELECT p.*, c.NAME AS category_name
                FROM product p
                JOIN categories c ON p.category_id = c.id
                WHERE (p.product_name ILIKE %s OR c.NAME ILIKE %s)
            ''', (f'%{search_query}%', f'%{search_query}%'))
        else:
            cursor.execute('''
                SELECT p.*, c.NAME AS category_name
                FROM product p
                JOIN categories c ON p.category_id = c.id
                
            ''')

        products = cursor.fetchall()

        # Group products by category
        for product in products:
            category = product['category_name']
            if category not in products_by_category:
                products_by_category[category] = []
            products_by_category[category].append(product)

            # Fetch all products, including featured ones
        cursor.execute('''
            SELECT p.*, c.NAME AS category_name
            FROM product p
            JOIN categories c ON p.category_id = c.id
            WHERE p.is_featured = TRUE
        ''')
        featured_products = cursor.fetchall()
        cursor.execute('''
            SELECT p.*, c.NAME AS category_name, fs.sale_price, fs.start_time, fs.end_time
            FROM product p
            JOIN categories c ON p.category_id = c.id
            JOIN flash_sales fs ON p.id = fs.product_id
            WHERE fs.start_time <= NOW() AND fs.end_time >= NOW()
        ''')
        flash_sale = cursor.fetchall()
        cursor.close()
        conn.close()

    profile_image = current_user.image_path if current_user.is_authenticated and current_user.image_path else 'default_profile.png'

    # Pass products_by_category to the template
    return render_template('home.html', user=current_user, profile_image=profile_image, products_by_category=products_by_category, featured_products=featured_products, flash_sale=flash_sale, products=products)
def create_flash_sale_record(product_id, sale_price, start_time, end_time):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO flash_sales (product_id, sale_price, start_time, end_time)
            VALUES (%s, %s, %s, %s)
        """, (product_id, sale_price, start_time, end_time))
        conn.commit()
    except db.Error as e:
        print(f"Database error: {e}")
        conn.rollback()
    finally:
        cursor.close()
        conn.close()
@app.route('/create_flash_sale', methods=['GET', 'POST'])
@seller_required
def create_flash_sale():
    if request.method == 'POST':
        product_id = request.form.get('product_id')
        sale_price = request.form.get('sale_price')
        start_time = request.form.get('start_time')
        end_time = request.form.get('end_time')
        
        create_flash_sale_record(product_id, sale_price, start_time, end_time)
        return redirect(url_for('vendor_dashboard'))
    
    return render_template('create_flash_sale.html', user=current_user)
@app.route('/seller/reviews')
@seller_required
def seller_reviews():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Get reviews for products sold by the seller
    cursor.execute("""
        SELECT r.*, u.first_name as buyer_name, u.image_path as buyer_image,
               p.product_name, p.product_picture, p.id as product_id
        FROM reviews r
        JOIN users u ON r.user_id = u.id
        JOIN product p ON r.product_id = p.id
        WHERE p.user_id = %s
        ORDER BY r.created_at DESC
    """, (current_user.id,))
    reviews = cursor.fetchall()
    
    # Get average rating
    cursor.execute("""
        SELECT AVG(r.rating) as avg_rating, COUNT(*) as total_reviews
        FROM reviews r
        JOIN product p ON r.product_id = p.id
        WHERE p.user_id = %s
    """, (current_user.id,))
    stats = cursor.fetchone()
    
    cursor.close()
    conn.close()
    
    return render_template('seller_reviews.html', 
                         reviews=reviews, 
                         stats=stats,
                         user=current_user)
 # Ensure user is always passed
def send_email(recipient, subject, body):
    sender_email = app.config['MAIL_USERNAME']
    sender_password = app.config['MAIL_PASSWORD']

    with smtplib.SMTP(app.config['MAIL_SERVER'], app.config['MAIL_PORT']) as server:
        server.starttls()
        server.login(sender_email, sender_password)
        message = f'Subject: {subject}\n\n{body}'
        server.sendmail(sender_email, recipient, message)
@app.route('/add_user', methods=['POST'])
def add_user():
        email = request.form.get('email')
        first_name = request.form.get('first_name')
        username = request.form.get('username')
        password = request.form.get('password')
        date_joined = request.form.get('date_joined')

        hashed_password = generate_password_hash(password, method='pbkdf2:sha256')
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO users (email, first_name, username, password, date_joined) VALUES (%s, %s, %s, %s, %s)
                ''', (email, first_name,  username, hashed_password, date_joined))
            conn.commit()
            flash('User Added successfully!', category='success')
        except Exception as e:
            flash(f'Error adding user: {e}', category='error')
        finally:
            cursor.close()
        return redirect(url_for('dashboard'))
@app.route('/delete_user/<int:user_id>', methods=['POST'])
def delete_user(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Execute delete query
        cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))
        conn.commit()
        flash('User deleted successfully.', 'success')
    except Exception as e:
        conn.rollback()
        flash('Error deleting user: ' + str(e), 'danger')
    finally:
        cursor.close()
        
    return redirect(url_for('dashboard'))

@app.route('/edit_user/<int:user_id>', methods=['POST'])
def edit_user(user_id):
    email = request.form.get('email')
    first_name = request.form.get('first_name')
    username = request.form.get('username')

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE users SET first_name = %s, email = %s, username = %s WHERE id = %s
        """, (first_name, email, username, user_id))
        conn.commit()
        flash('Updated user successfully!', category='success')
    except Exception as e:
        flash(f'Error updating user: {e}', category='error')
    finally:
        cursor.close()
    return redirect(url_for('dashboard'))
            
@app.route('/login', methods=['GET', 'POST'])
def auth_page():
    if "facebook_login" in session:
        flash(f"Welcome, {session.get('first_name')}!", category='success')
        return redirect(url_for('home'))
    if "google_login" in session:
        # User is authenticated through Google
        flash(f"Welcome, {session.get('first_name')}!", category='success')
        return redirect(url_for("home"))
    if request.method == 'POST':
        if 'login' in request.form:
            email_or_username = request.form.get('email_or_username')
            password = request.form.get('password')  # Get the password field as well

            

            if '@' in email_or_username: 
                user = User.get_by_email(email_or_username)
            else:
                user = User.get_by_username(email_or_username)
            if user:
                if check_password_hash(user.password, password):
                    if user.verified:  # Check if the user is verified
                        session['user_id'] = user.id
                        login_user(user, remember=True)

                        flash('Logged in successfully!', category='success')
                        if user.is_admin:
                            return redirect(url_for('dashboard'))
                        elif user.is_seller:
                            return redirect(url_for('seller_dashboard'))
                        else:
                            return redirect(url_for('home'))  # Redirect to home
                    else:
                        flash('Your account is not verified. Please check your email for the OTP.', category='error')
                else:
                    flash('Invalid email or password.', category='error')
            else:
                flash('No user found with this email.', category='error')
            

        elif 'sign_up' in request.form:
            email = request.form.get('email')
            first_name = request.form.get('firstName')
            username = request.form.get('username')
            password1 = request.form.get('password1')
            password2 = request.form.get('password2')
            
            
            existing_user = User.get_by_email(email)
            existing_username = User.get_by_email(username)

            
            if existing_user:
                flash('Email already exists', category='error')
            if existing_username:
                flash('Email username exists', category='error')
            elif len(email) < 4:
                flash('Email must be greater than 4 characters', category='error')
            elif len(first_name) < 2:
                flash('First Name must be greater than 2 characters', category='error')
            elif password1 != password2:
                flash('Passwords do not match', category='error')
            elif len(password1) < 7:
                flash('Password must be at least 7 characters', category='error')
            elif " " in password1:
                flash('Password cannot contain spaces', category='error')
            

            else:
                hashed_password = generate_password_hash(password1, method='pbkdf2:sha256')

                connection = get_db_connection()
                cursor = connection.cursor()
                try:
                    # Insert the user without OTP first, and set verified to False
                    cursor.execute(""" 
                        INSERT INTO users (email, username, first_name, password, date_joined, image_path, verified) 
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """, (email, username, first_name, hashed_password, datetime.now(), 'default.png', False))  # Set verified to False
                    connection.commit()

                    otp = str(random.randint(100000, 999999))
                    otp_expiration = datetime.now() + timedelta(minutes=10)
                    cursor.execute("""UPDATE users SET otp = %s, otp_expiration = %s WHERE email = %s """, (otp, otp_expiration, email))
                    connection.commit()
                    send_email(email, "Your OTP Code", f"Your OTP code is {otp}. It is valid for 10 minutes.")
                    flash('Account created! Please check your email for the OTP.', category='success')
                    return redirect(url_for('verify_otp', email=email))
                except Exception as e:
                    connection.rollback()
                    flash(f'An error occurred: {str(e)}', category='error')
                finally:
                    cursor.close()
                    connection.close()

    return render_template('register.html', user=current_user)

@app.route('/verify_otp/<email>', methods=['GET', 'POST'])
def verify_otp(email):
    if request.method == 'POST':
        entered_otp = request.form.get('otp')
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if user:
            if user['otp'] == entered_otp and datetime.now() < user['otp_expiration']:
                # OTP is valid, mark user as verified
                cursor.execute("UPDATE users SET otp = NULL, otp_expiration = NULL, verified = TRUE WHERE email = %s", (email,))
                connection.commit()
                try:
                    msg = Message(
                        subject="Congratulations! You are now verified",
                        sender=app.config['MAIL_DEFAULT_SENDER'],
                        recipients=[email]
                    )
                    msg.html = render_template('congrats_email.html')
                    mail.send(msg)
                except Exception as e:
                    current_app.logger.error(f"Error sending email: {e}")
              
                flash('Your email has been verified! You can now log in.', category='success')
                return redirect(url_for('auth_page'))  # Redirect to login page
            else:
                flash('Invalid or expired OTP.', category='error')

        cursor.close()

    return render_template('verify_otp.html', email=email, user=current_user)
@app.route('/resend_otp/<email>', methods=['POST'])
def resend_otp(email):
    connection = get_db_connection()
    cursor = connection.cursor()

    # Generate new OTP and set expiration
    otp = str(random.randint(100000, 999999))
    otp_expiration = datetime.now() + timedelta(minutes=10)

    try:
        # Update the user's OTP and expiration in the database
        cursor.execute("""
            UPDATE users 
            SET otp = %s, otp_expiration = %s 
            WHERE email = %s
        """, (otp, otp_expiration, email))
        connection.commit()

        # Send the new OTP email
        send_email(email, "Your New OTP Code", f"Your new OTP code is {otp}. It is valid for 10 minutes.")

        flash('A new OTP has been sent to your email.', category='success')
    except Exception as e:
        connection.rollback()
        flash(f'An error occurred while resending OTP: {str(e)}', category='error')
    finally:
        cursor.close()
        connection.close()

    return redirect(url_for('verify_otp', email=email))

@app.route('/add_product', methods=['GET', 'POST'])
@seller_required
def add_product():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    # Fetch all categories from the database
    cursor.execute("SELECT id, name FROM categories")
    categories = cursor.fetchall()  # Fetching the list of categories from the DB

    if request.method == 'POST':
        product_names = request.form.getlist('product_name')
        current_prices = request.form.getlist('current_price')
        previous_prices = request.form.getlist('previous_price')
        in_stocks = request.form.getlist('in_stock')
        flash_sales = request.form.getlist('flash_sale')  # This will only contain checked values
        date_addeds = request.form.getlist('date_added')
        descriptions = request.form.getlist('description')
        category_ids = request.form.getlist('category_id')

        # Handle multiple product pictures
        product_pictures = request.files.getlist('product_picture')

        # Use zip to safely iterate over multiple lists
        for i, (product_name, current_price, previous_price, in_stock, date_added, description, category_id) in enumerate(zip(product_names, current_prices, previous_prices, in_stocks, date_addeds, descriptions, category_ids)):
            # Check if flash_sale is checked
            flash_sale = flash_sales[i] if i < len(flash_sales) else 'no'  # Set default if not checked

            print(f"Adding product: {product_name}, Current Price: {current_price}, Previous Price: {previous_price}, In Stock: {in_stock}, Flash Sale: {flash_sale}, Date Added: {date_added}, Description: {description}, Category: {category_id}")

            # Handle product picture
            if product_pictures[i].filename != '' and allowed_file(product_pictures[i].filename):
                try:
                    product_picture = upload_to_supabase_storage(product_pictures[i], 'products')
                except Exception as e:
                    product_picture = 'default_product.png'
                    print(f"Error saving product picture: {e}")
            else:
                product_picture = 'default_product.png'

            # Insert into the database for each product
            Product.add_products(
                product_name,
                current_price,
                previous_price,
                in_stock,
                product_picture,
                flash_sale,
                date_added,
                description,
                current_user.id,
                category_id
            )

        flash('Product added successfully', category='success')
        return redirect(url_for('add_product'))

    cursor.close()
    connection.close()

    return render_template('add_product.html', user=current_user, categories=categories)

@app.route('/add_to_cart/<int:product_id>', methods=['POST'])
@login_required
def add_to_cart(product_id):
    #para malaman kung ilan kasi bawal mag 0 pag quantity dapat default nya is 1
    quantity = int(request.form.get('quantity', 1))
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    query = "SELECT * FROM cart WHERE customer_link = %s AND product_link = %s"
    cursor.execute(query, (current_user.id, product_id))
    cart_item = cursor.fetchone()

    if cart_item:
        new_quantity = cart_item['quantity'] + quantity
        update_query = "UPDATE cart SET quantity = %s WHERE customer_link = %s AND product_link = %s"
        cursor.execute(update_query, (new_quantity, current_user.id, product_id))
    else:
        insert_query = "INSERT INTO cart (customer_link, product_link, quantity) VALUES (%s, %s, %s)"
        cursor.execute(insert_query, (current_user.id, product_id, quantity))
    connection.commit()

    cursor.close()
    flash('Product added to cart succesfully', category='success')
    return redirect(url_for('view_cart', user=current_user))
@app.route('/cart', methods=['GET', 'POST'])
@login_required
def view_cart():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    if request.method == 'POST':
        quantities = request.form.getlist('quantity')
        for item_id, quantity in request.form.items():
            if item_id.startswith('quantity[') and item_id.endswith(']'):
                item_id = item_id[9:-1]  # Extract the item ID from the input name
                query = "UPDATE cart SET quantity = %s WHERE product_link = %s AND customer_link = %s"
                cursor.execute(query, (quantity, item_id, current_user.id))
        connection.commit()
        return redirect(url_for('view_cart'))

    query = """
    SELECT p.id, p.product_name, p.current_price, p.product_picture, c.quantity, (p.current_price * c.quantity) as total_price
    FROM product p
    JOIN cart c ON p.id = c.product_link
    WHERE customer_link = %s
    """
    cursor.execute(query, (current_user.id,))
    cart_items = cursor.fetchall()

    total_cost = sum(item['total_price'] for item in cart_items)

    return render_template('cart.html', cart_items=cart_items, total_cost=total_cost, user=current_user)
@app.route('/update_cart/<int:product_id>', methods=['POST'])
@login_required
def update_cart(product_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Handle bracketed form field name
        quantity_key = f'quantity[{product_id}]'
        quantity = int(request.form.get(quantity_key, 0))
        
        if quantity > 0:
            query = "UPDATE cart SET quantity = %s WHERE customer_link = %s AND product_link = %s"
            cursor.execute(query, (quantity, current_user.id, product_id))
            conn.commit()
            flash('Cart quantity updated successfully', category='success')
        else:
            flash('Quantity must be greater than 0', category='error')
            
    except ValueError:
        flash('Invalid quantity provided', category='error')
    except Exception as e:
        flash(f'Error updating cart: {str(e)}', category='error')
    finally:
        cursor.close()
        conn.close()
    
    return redirect(url_for('view_cart'))
@app.route('/remove_from_cart/<int:product_id>', methods=['POST'])
@login_required
def remove_from_cart(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Remove the item from the cart
        cursor.execute("DELETE FROM cart WHERE customer_link = %s AND product_link = %s", (current_user.id, product_id))
        conn.commit()
        flash('Item removed from cart successfully', category='success')
    except Exception as e:
        conn.rollback()
        flash(f'Error removing item from cart: {e}', category='error')
    finally:
        cursor.close()
        conn.close()
    
    return redirect(url_for('view_cart'))
@app.route('/product/<int:product_id>', methods=['GET'])
def product_detail(product_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Query for product details including user email and profile picture
    cursor.execute('''
        SELECT p.*, u.email AS user_email, u.image_path AS user_image_path,
                COALESCE(p.in_stock, 0) as available_quantity
        FROM product p
        LEFT JOIN users u ON p.user_id = u.id
        WHERE p.id = %s
    ''', (product_id,))
    product = cursor.fetchone()

    if not product:
        cursor.close()
        conn.close()
        return render_template('404.html'), 404

    related_products = Product.get_related_products(
        product_id=product_id,
        category_id=product['category_id']
    )
    cursor.execute('''
            SELECT IFNULL(SUM(quantity), 0) AS total_quantity
            FROM `order`
            WHERE product_link = %s AND status = 'delivered'
    ''', (product['id'],))
    total_order = cursor.fetchone()['total_quantity']
    cursor.execute('''
            SELECT IFNULL(AVG(rating), 0) AS avg_rating
            FROM `reviews`
            WHERE product_id = %s
    ''', (product['id'],))
    avg_rating = cursor.fetchone()['avg_rating']
    product['avg_rating'] = avg_rating

    # Query for product variants
    cursor.execute(''' 
        SELECT id, game_type, edition, platform, region, dlc_available, stock 
        FROM product_variants 
        WHERE product_id = %s
    ''', (product_id,))
    variants = cursor.fetchall()

    # Query for product reviews
    cursor.execute(''' 
        SELECT reviews.review_text, reviews.rating, reviews.created_at, reviews.image_paths,
               users.email, users.image_path
        FROM reviews 
        JOIN users ON reviews.user_id = users.id 
        WHERE reviews.product_id = %s
    ''', (product_id,))
    reviews = cursor.fetchall()

    # Check if the current user has any delivered orders for the product
    if current_user.is_authenticated:
        cursor.execute('''
            SELECT COUNT(*) AS delivered_count
            FROM `order`
            WHERE product_link = %s AND customer_link = %s AND status = 'delivered'
        ''', (product_id, current_user.id))
        delivered_count = cursor.fetchone()['delivered_count']
    else:
        delivered_count = 0
    cursor.close()
    conn.close()

    return render_template('product_detail.html', user=current_user, product=product, variants=variants, reviews=reviews, total_order=total_order, related_products=related_products, can_review=delivered_count > 0)
@app.route('/update_privacy', methods=['GET', 'POST'])
@login_required
def update_privacy():
    if request.method == 'POST':
        allow_promotions = request.form.get('allow_promotions')== 'on'
        is_data_shared = request.form.get('is_data_shared') == 'on'

        conn =get_db_connection()
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE users
            SET allow_promotions = %s, is_data_shared = %s
            WHERE id = %s
        ''', (allow_promotions, is_data_shared, current_user.id))
        conn.commit()
        cursor.close()
        conn.close()
        flash("Privacy settings updated successfully!", "success")
        return redirect(url_for('update_privacy'))
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT allow_promotions, is_data_shared FROM users WHERE id = %s', (current_user.id,))
    user_data = cursor.fetchone()
    cursor.close()
    conn.close()
    return render_template('user_privacy.html', user=current_user, user_data=user_data)
def send_promotional_emails():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT email FROM users WHERE allow_promotions = TRUE")
        users = cursor.fetchall()

        for user in users:
            send_email(user['email'], "Promotional Email", "This is a promotional email.")
            socketio.emit('promotional_email_sent', {'email': user['email']}, namespace='/notifications')
    except db.Error as err:
        current_app.logger.error(f"Error: {err}")   
    finally:
        cursor.close()
        conn.close()
@app.route('/send_promotions', methods=['POST'])
def send_promotions():
    send_promotional_emails()
    return jsonify({'status': 'Promotional emails sent successfully!'})
@socketio.on('connect', namespace='/notifications')
def handle_connect():
    print('Client connected')

@socketio.on('disconnect', namespace='/notifications')
def handle_disconnect():
    print('Client disconnected')
@app.route('/privacy-settings', methods=['GET', 'POST'])
@login_required
def privacy_settings():
    if request.method == 'POST':
        # Get the form data
        allow_promotions = 'allow_promotions' in request.form
        is_data_shared = 'is_data_shared' in request.form
        conn = get_db_connection()
        # Update user data in the database
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE users
            SET allow_promotions = %s, is_data_shared = %s
            WHERE id = %s
        ''', (allow_promotions, is_data_shared, current_user.id))
        conn.commit()
        cursor.close()

        return redirect(url_for('privacy_settings'))  # Redirect back to the privacy settings page
    
    return render_template('privacy_settings.html', user=current_user)
@app.route('/user/<int:user_id>', methods=['GET'])
def user_profile(user_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM  users WHERE id = %s", (user_id,))
    users = cursor.fetchone()

    cursor.execute("SELECT * FROM product WHERE  user_id = %s", (user_id,))
    products = cursor.fetchall()
  
    cursor.close()
    conn.close()
    return render_template("user_profile.html", users=users, products=products, user=current_user)


@app.route('/confirm', methods=['GET', 'POST'])
@login_required
def confirm():
    total_cost = 0  
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)  
    
    if not current_user.address:
        flash('Please update your profile with delivery information')
        return redirect(url_for('update_profile'))

    if request.method == 'POST':
        payment_method = request.form.get('payment_method')
        product_id = request.form.get('product_id')
        quantity = int(request.form.get('quantity', 1))
        address = request.form.get('address')

        cursor.execute("UPDATE users SET address = %s WHERE id = %s", (address, current_user.id))
        conn.commit()

        # Handle single product purchase
        if product_id:
            try:
                product_id = int(product_id)
                cursor.execute("SELECT * FROM product WHERE id = %s", (product_id,))
                product = cursor.fetchone()

                if product:
                    if product['in_stock'] < quantity:
                        flash('Not enough stock available.', 'error')
                        return redirect(url_for('product_detail', product_id=product_id))

                    total_cost = product['current_price'] * quantity
                    cursor.execute("UPDATE product SET in_stock = in_stock - %s WHERE id = %s", 
                                 (quantity, product_id))

                    # Create order
                    order_query = """
                    INSERT INTO `order` (quantity, price, status, payment_id, 
                                       customer_link, product_link, payment_method, address) 
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """
                    cursor.execute(order_query, (quantity, total_cost, 'Pending', 
                                               'dummy_payment_id', current_user.id, 
                                               product_id, payment_method, address))
                    conn.commit()
                    order_id = cursor.lastrowid

                    # Send confirmation email
                    try:
                        msg = Message(
                            subject=f"Order Confirmation #{order_id}",
                            sender=app.config['MAIL_DEFAULT_SENDER'],
                            recipients=[current_user.email]
                        )
                        
                        msg.html = render_template(
                            'email_confirmation.html',
                            user=current_user,
                            order_id=order_id,
                            items=[{
                                'product_name': product['product_name'],
                                'quantity': quantity,
                                'price': product['current_price'],
                                'total_price': total_cost
                            }],
                            total_cost=total_cost,
                            address=address,
                            payment_method=payment_method
                        )
                        
                        mail.send(msg)
                    except Exception as e:
                        print(f"Error sending email: {e}")

                    flash('Order confirmed! Check your email for details.', 'success')
                    return redirect(url_for('order_details', order_id=order_id))

            except ValueError:
                flash('Invalid product ID provided.', 'error')
                return redirect(url_for('view_cart'))

        # Handle cart checkout
        selected_products = request.form.getlist('selected_products')
        
        try:
            selected_product_ids = [int(pid) for pid in selected_products]
        except ValueError:
            flash('Invalid product selection.', 'error')
            return redirect(url_for('view_cart'))

        if not selected_product_ids:
            flash('No items selected for checkout.', 'warning')
            return redirect(url_for('view_cart'))

        placeholders = ', '.join(['%s'] * len(selected_product_ids))
        query = f"""
        SELECT p.id, p.product_name, p.current_price, p.product_picture, 
               c.quantity, (p.current_price * c.quantity) as total_price,
               p.in_stock
        FROM product p
        JOIN cart c ON p.id = c.product_link
        WHERE c.customer_link = %s AND p.id IN ({placeholders})
        """
        cursor.execute(query, (current_user.id, *selected_product_ids))
        cart_items = cursor.fetchall()
        
        if not cart_items:
            flash('No valid items found in cart.', 'warning')
            return redirect(url_for('view_cart'))

        total_cost = sum(item['total_price'] for item in cart_items)
        order_ids = []

        # Process each cart item
        for item in cart_items:
            if item['in_stock'] < item['quantity']:
                flash(f'Not enough stock for {item["product_name"]}.', 'error')
                return redirect(url_for('view_cart'))

            # Update inventory
            cursor.execute("""
                UPDATE product 
                SET in_stock = in_stock - %s 
                WHERE id = %s""", 
                (item['quantity'], item['id']))

            # Create order
            order_query = """
            INSERT INTO `order` (
                quantity, price, status, payment_id,
                customer_link, product_link, payment_method, address
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            cursor.execute(order_query, 
                         (item['quantity'], item['total_price'], 'Pending',
                          'dummy_payment_id', current_user.id, item['id'],
                          payment_method, address))
            order_ids.append(cursor.lastrowid)

        # Clear cart
        delete_query = f"""
        DELETE FROM cart 
        WHERE customer_link = %s AND product_link IN ({placeholders})
        """
        cursor.execute(delete_query, (current_user.id, *selected_product_ids))
        conn.commit()

        # Send confirmation email for cart items
        try:
            msg = Message(
                subject=f"Order Confirmation",
                sender=app.config['MAIL_DEFAULT_SENDER'],
                recipients=[current_user.email]
            )

            msg.html = render_template(
                'email_confirmation.html',
                user=current_user,
                items=cart_items,
                total_cost=total_cost,
                address=address,
                payment_method=payment_method,
                order_ids=order_ids
            )

            mail.send(msg)
        except Exception as e:
            print(f"Error sending email: {e}")

        flash(f'Orders confirmed! Check your email for details.', 'success')
        return redirect(url_for('order_details', order_id=order_ids[0]))

    # GET request - show cart summary
    fetch_cart_query = """
    SELECT p.id, p.product_name, p.current_price, p.product_picture, 
           SUM(c.quantity) as total_quantity, 
           (p.current_price * SUM(c.quantity)) as total_price
    FROM product p
    JOIN cart c ON p.id = c.product_link
    WHERE c.customer_link = %s
    GROUP BY p.id, p.product_name, p.current_price, p.product_picture
    """

    cursor.execute(fetch_cart_query, (current_user.id,))
    selected_cart_items = cursor.fetchall()

    if not selected_cart_items:
        flash('Your cart is empty.', 'info')
        return redirect(url_for('view_cart'))

    total_cost = sum(item['total_price'] for item in selected_cart_items)
    cursor.close()
    conn.close()

    return render_template('checkout.html',
                         user=current_user,
                         selected_cart_items=selected_cart_items, 
                         total_cost=total_cost)
@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    total_cost = 0  
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)  
    
    if request.method == 'POST':
        # Handle Buy Now functionality
        product_id = request.form.get('product_id')
        quantity = request.form.get('quantity', 1)  # Default to 1 if not specified
        
        if product_id:  # If the product_id is provided, handle the Buy Now scenario
            try:
                product_id = int(product_id)

                # Fetch the product details for the selected product
                cursor.execute("SELECT * FROM product WHERE id = %s", (product_id,))
                product = cursor.fetchone()

                if product:
                    # Calculate total cost
                    total_cost = product['current_price'] * int(quantity)

                    # Prepare the product for email
                    product['product_picture'] = asset_url(product['product_picture'])

                    # Send confirmation email
                    msg = Message("Order Confirmation",
                                  sender="your_email@gmail.com",
                                  recipients=[current_user.email])
                    msg.body = f"Thank you for your order of {quantity} x {product['product_name']}! Your total is ${total_cost}."
                    msg.html = render_template('email_confirmation.html', total_cost=total_cost, items=[product], quantity=quantity, product=product)
                    mail.send(msg)

                    # Insert the order into the database with status set to 'Pending'
                    order_query = """
                    INSERT INTO `order` (quantity, price, status, payment_id, customer_link, product_link) 
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """
                    payment_id = "dummy_payment_id"  # Replace this with actual payment processing logic
                    cursor.execute(order_query, (quantity, total_cost, 'Pending', payment_id, current_user.id, product_id))
                    
                    # Commit the transaction to save the order
                    conn.commit()

                    # Get the last inserted order ID for redirection
                    order_id = cursor.lastrowid

                    flash('Checkout successful! Your total is $' + str(total_cost), 'success')
                    return redirect(url_for('order_details', order_id=order_id))
            except ValueError:
                flash('Invalid product ID provided.', 'error')
                return redirect(url_for('view_cart'))

        # Handle cart-based checkout
        selected_products = request.form.getlist('selected_products')

        try:
            # Convert product IDs to integers directly and validate input
            selected_product_ids = [int(product_id) for product_id in selected_products]
        except ValueError:
            flash('Invalid product selection.', 'error')
            return redirect(url_for('view_cart'))

        if not selected_product_ids:
            flash('No items selected for checkout. Please select items from your cart.', 'warning')
            return redirect(url_for('view_cart'))

        if selected_product_ids:
            # Fetch only the selected products from the cart
            placeholders = ', '.join(['%s'] * len(selected_product_ids))
            query = f"""
            SELECT p.id, p.product_name, p.current_price, p.product_picture, c.quantity, 
                   (p.current_price * c.quantity) as total_price
            FROM product p
            JOIN cart c ON p.id = c.product_link
            WHERE c.customer_link = %s AND p.id IN ({placeholders})
            """
            cursor.execute(query, (current_user.id, *selected_product_ids))
            selected_cart_items = cursor.fetchall()
            
            if not selected_cart_items:
                flash('No valid items found in the cart for checkout.', 'warning')
                return redirect(url_for('view_cart'))

            total_cost = sum(item['total_price'] for item in selected_cart_items)
            
            # Render the `checkout.html` page with only the selected items
            return render_template('checkout.html', user=current_user, selected_cart_items=selected_cart_items, total_cost=total_cost)

    # GET request handling remains unchanged
    fetch_cart_query = """
    SELECT p.id, p.product_name, p.current_price, p.product_picture, 
           SUM(c.quantity) as total_quantity, 
           (p.current_price * SUM(c.quantity)) as total_price
    FROM product p
    JOIN cart c ON p.id = c.product_link
    WHERE c.customer_link = %s
    GROUP BY p.id, p.product_name, p.current_price, p.product_picture
    """

    cursor.execute(fetch_cart_query, (current_user.id,))
    selected_cart_items = cursor.fetchall()

    if not selected_cart_items:
        flash('Your cart is empty. Add some products to proceed to checkout.', 'info')
        return redirect(url_for('view_cart'))

    total_cost = sum(item['total_price'] for item in selected_cart_items)
    cursor.close()

    return render_template('checkout.html', user=current_user, selected_cart_items=selected_cart_items, total_cost=total_cost)
@app.route('/buy_now', methods=['POST'])
@login_required
def buy_now():
    if not current_user.address:
        flash('Please update your profile with delivery information')
        return redirect(url_for('update_profile'))

    product_id = request.form.get('product_id')
    quantity = int(request.form.get('quantity', 1))
    payment_method = request.form.get('payment_method')

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        # Fetch product details
        cursor.execute("SELECT * FROM product WHERE id = %s", (product_id,))
        product = cursor.fetchone()

        if not product:
            flash('Product not found.', 'error')
            return redirect(url_for('home'))

        # Check stock availability
        if product['in_stock'] < quantity:
            flash('Not enough stock available.', 'error')
            return redirect(url_for('product_detail', product_id=product_id))

        # Calculate total cost
        total_cost = product['current_price'] * quantity

        if request.method == 'POST' and payment_method:
            try:
                # Decrease stock
                cursor.execute(
                    "UPDATE product SET in_stock = in_stock - %s WHERE id = %s",
                    (quantity, product_id)
                )

                # Create order
                order_query = """
                INSERT INTO `order` (
                    quantity, price, status, payment_id, 
                    customer_link, product_link, payment_method, address
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """
                payment_id = "direct_" + str(datetime.now().timestamp())
                cursor.execute(
                    order_query,
                    (quantity, total_cost, 'Pending', payment_id,
                     current_user.id, product_id, payment_method, current_user.address)
                )
                
                conn.commit()
                order_id = cursor.lastrowid

                flash('Order placed successfully!', 'success')
                return redirect(url_for('order_details', order_id=order_id))

            except Exception as e:
                conn.rollback()
                flash(f'Error processing order: {str(e)}', 'error')
                return redirect(url_for('product_detail', product_id=product_id))

        # Prepare product for display
        product['product_picture'] = asset_url(product['product_picture'])
        
        # Render buy now template for payment
        return render_template(
            'buy_now.html',
            user=current_user,
            product=product,
            quantity=quantity,
            total_cost=total_cost
        )

    except Exception as e:
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('home'))
    finally:
        cursor.close()
        conn.close()
@app.context_processor
def inject_counts():
    if current_user.is_authenticated:
        conn = get_db_connection()
        if conn is None:
            return dict(wishlist_count=0, cart_count=0)
        cursor = conn.cursor(dictionary=True)
        
        # Fetch wishlist count
        cursor.execute("SELECT COUNT(*) AS wishlist_count FROM wishlist WHERE user_id = %s", (current_user.id,))
        wishlist_count = cursor.fetchone()['wishlist_count']
        
        # Fetch cart count
        cursor.execute("SELECT COUNT(*) AS cart_count FROM cart WHERE customer_link = %s", (current_user.id,))
        cart_count = cursor.fetchone()['cart_count']
        
        cursor.close()
        conn.close()
        
        return dict(wishlist_count=wishlist_count, cart_count=cart_count)
    return dict(wishlist_count=0, cart_count=0)
@app.route('/wishlist/add/<int:product_id>', methods=['POST'])
def wishlist(product_id):
    if not current_user.is_authenticated:
        flash("Please login to add items to wishlist", "error")
        return redirect(url_for('auth_page'))
    
    user_id = current_user.id  # Get user_id from current_user
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM wishlist WHERE user_id = %s AND  product_id = %s",(user_id, product_id))
    wishlist_item = cursor.fetchone()

    if wishlist_item:
        flash("Product is already in your wishlist", category="info")
    else:
        cursor.execute("INSERT INTO wishlist (user_id, product_id) VALUES(%s, %s)",(user_id, product_id))
        conn.commit()
        flash("Product added to wishlist successfully", category="success")
    
    cursor.close()
    conn.close()
    return redirect(request.referrer or url_for('home'))
@app.route('/wishlist/remove/<int:product_id>', methods=['POST'])
def remove_wishlist(product_id):
    user_id = session.get('user_id')
    if not user_id:
        return redirect(url_for('auth_page'))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM wishlist WHERE user_id = %s AND product_id = %s", (user_id, product_id))
    conn.commit()
    
    cursor.close()
    conn.close()
    flash("Product removed from wishlist successfully", category="success")
    return redirect(url_for('view_wishlist'))
@app.route('/wishlist')
@login_required
def view_wishlist():
    user_id = current_user.id
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Query to get wishlist products for the user, including product_id
    cursor.execute("""
        SELECT product.id AS product_id, product.product_name, product.current_price, product.product_picture 
        FROM wishlist 
        JOIN product ON wishlist.product_id = product.id 
        WHERE wishlist.user_id = %s
    """, (user_id,))
    wishlist_items = cursor.fetchall()

    cursor.close()
    conn.close()
    return render_template('wishlist.html', user=current_user, wishlist_items=wishlist_items)
@app.route('/order_history')
@login_required
def order_history():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Fetch all orders for the logged-in user
    cursor.execute('''
        SELECT order.id, order.quantity, order.price, order.status, product.product_name, product.product_picture
        FROM `order`
        JOIN product ON order.product_link = product.id
        WHERE order.customer_link = %s
        ORDER BY order.id DESC
    ''', (current_user.id,))
    orders = cursor.fetchall()

    # Debug: Print the orders data
    print("Orders:", orders)

    cursor.close()
    return render_template('order_history.html', orders=orders, user=current_user)



@app.route('/order_details/<int:order_id>')
@login_required
def order_details(order_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute('''
    SELECT `order`.id, `order`.quantity, `order`.price, `order`.status, `order`.payment_id, `order`.payment_method,
           product.product_name, product.product_picture, product.current_price, users.address AS customer_address, users.email AS customer_email,
            `order`.confirmed
    FROM `order`
    JOIN product ON `order`.product_link = product.id
    JOIN users ON `order`.customer_link = users.id
    WHERE `order`.id = %s
    ''', (order_id,))
    
    order = cursor.fetchone()
    cursor.execute('''
    SELECT COUNT(*) AS feedback_count
    FROM feedback
    WHERE order_id = %s AND user_id = %s
    ''', (order_id, current_user.id))
    
    feedback_count = cursor.fetchone()['feedback_count']
    feedback_submitted = feedback_count > 0
    cursor.close()

    if not order:
        flash('Order not found', category="error")
        return redirect(url_for('order_history'))

    if order['customer_email'] != current_user.email:
        flash('You do not have permission to view this order', category="error")
        return redirect(url_for('order_history'))
    price_factor = Decimal('0.1')  # 0.1 as a Decimal

    # Perform multiplication with Decimal values
    price = Decimal(order['price'])
    calculated_price = price * price_factor 
    return render_template('order_details.html', user=current_user, order=order, price=calculated_price, feedback_submitted=feedback_submitted)
@app.route('/confirm_receipt/<int:order_id>', methods=['POST'])
@login_required
def confirm_receipt(order_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Update the order to mark it as confirmed
    cursor.execute('''
    UPDATE `order`
    SET confirmed = TRUE
    WHERE id = %s AND customer_link = %s
    ''', (order_id, current_user.id))
    
    # Fetch order details to notify the seller
    cursor.execute('''
    SELECT `order`.id, `order`.quantity, `order`.price, `order`.status, `order`.payment_id, `order`.payment_method,
           product.product_name, product.product_picture, product.current_price, users.email AS seller_email, users.first_name AS seller_name
    FROM `order`
    JOIN product ON `order`.product_link = product.id
    JOIN users ON product.user_id = users.id
    WHERE `order`.id = %s
    ''', (order_id,))
    
    order = cursor.fetchone()
    
    # Notify the seller
    if order:
        seller_email = order['seller_email']
        seller_name = order['seller_name']
        send_email(seller_email, f"Order #{order_id} Confirmed", f"Dear {seller_name},\n\nThe buyer has confirmed receipt of the product. The funds have been released to your account.\n\nThank you for using our platform.\n\nBest regards,\nGameBox Team")
    
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Receipt confirmed. Funds have been released to the seller.', 'success')
    return redirect(url_for('order_details', order_id=order_id))
@app.route('/submit_feedback/<int:order_id>', methods=['POST'])
@login_required
def submit_feedback(order_id):
    rating = request.form.get('rating')
    feedback = request.form.get('feedback')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute('''
    INSERT INTO feedback (order_id, user_id, rating, feedback)
    VALUES (%s, %s, %s, %s)
    ''', (order_id, current_user.id, rating, feedback))
    
    conn.commit()
    cursor.close()
    conn.close()
    
    flash('Thank you for your feedback!', 'success')
    return redirect(url_for('order_details', order_id=order_id))
@app.route('/cancel_order/<int:order_id>', methods=['POST'])
@login_required
def cancel_order(order_id):
    conn = get_db_connection()
    user_id = current_user.id
    data = request.get_json()
    reason = data.get('reason')

    if not reason:
        return jsonify({'success': False, 'message': 'Reason for cancellation is required.'})

    cursor = conn.cursor(dictionary=True)
    try:
        # First get the order details
        cursor.execute("""
            SELECT quantity, product_link, status 
            FROM `order` 
            WHERE id = %s AND customer_link = %s
        """, (order_id, user_id))
        
        order = cursor.fetchone()
        
        if not order:
            return jsonify({'success': False, 'message': 'Order not found.'})
            
        # Check if order is already cancelled
        if order['status'] == 'cancelled':
            return jsonify({'success': False, 'message': 'Order is already cancelled.'})
            
        # Update the product's stock quantity
        cursor.execute("""
            UPDATE product 
            SET in_stock = in_stock + %s 
            WHERE id = %s
        """, (order['quantity'], order['product_link']))
        
        # Update order status to cancelled
        cursor.execute("""
            UPDATE `order` 
            SET status = 'cancelled', 
                cancel_reason = %s 
            WHERE id = %s AND customer_link = %s
        """, (reason, order_id, user_id))
        
        conn.commit()
        return jsonify({'success': True})
        
    except Exception as e:
        conn.rollback()
        return jsonify({'success': False, 'message': str(e)})
    finally:
        cursor.close()
        conn.close()
@app.route('/admin/order_tracking', methods=['GET', 'POST'])
@login_required
def order_tracking():
    if not current_user.is_admin:
        flash('Access denied.', 'danger')
        return redirect(url_for('home'))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Fetch all orders for tracking
    cursor.execute("""
    SELECT o.id, o.quantity, o.price, o.status, o.payment_id, o.customer_link, o.product_link,
           p.product_name, p.product_picture, u.email AS customer_email
    FROM `order` o
    JOIN product p ON o.product_link = p.id
    JOIN users u ON o.customer_link = u.id
    """)
    order = cursor.fetchall()

    # Handle status update if the form is submitted
    if request.method == 'POST':
        order_id = request.form.get('order_id')
        new_status = request.form.get('status')
        
        if order_id and new_status:
            cursor.execute("UPDATE `order` SET status = %s WHERE id = %s", (new_status, order_id))
            conn.commit()
            flash('Order status updated successfully.', 'success')
            return redirect(url_for('order_tracking'))
    sales_query = """
    SELECT p.product_name AS product_name, SUM(o.price * o.quantity) AS total_sales
    FROM `order` o
    JOIN product p ON o.product_link = p.id
    GROUP BY product_name
    ORDER BY total_sales DESC;
    """
    cursor.execute(sales_query)
    sales_result = cursor.fetchall()

    # Extract labels and data for the chart
    labels = [row['product_name'] for row in sales_result]
    data = [row['total_sales'] for row in sales_result]
    cursor.close()
    return render_template('dashboard/admin_order_tracking.html', user=current_user, order=order, labels=labels, data=data)


@app.route('/update_product/<int:product_id>', methods=['GET', 'POST'])
@seller_required
def update_product(product_id):
    # Get the product by its ID
    product = Product.get_by_id(product_id)
    print(f"Updating product ID: {product_id}")  # Debugging statement
    
    if not product:
        flash('Product not found', category='error')
        return redirect(url_for('products'))
    if  product.user_id != current_user.id:
        flash(f"You are not a seller  to this product with ID: {product_id}")
        return redirect(url_for('products'))

    if request.method == 'POST':
        # Retrieve form data
        product_name = request.form.get('product_name')
        current_price = request.form.get('current_price')
        previous_price = request.form.get('previous_price')
        in_stock = request.form.get('in_stock')
        flash_sale = request.form.get('flash_sale') == 'on'
        date_added = request.form.get('date_added')
        description = request.form.get('description')
        print(f"Form data received: {product_name}, {current_price}, {previous_price}, {in_stock}, {flash_sale}, {date_added}, {description}")  # Debugging statement
        
        # Check if product_picture is in request files
        if 'product_picture' in request.files:
            file = request.files['product_picture']
            if file.filename != '' and allowed_file(file.filename):
                try:
                    image_path = upload_to_supabase_storage(file, 'products')
                    print("Product picture saved successfully to Supabase Storage.")  # Debugging statement
                except Exception as e:
                    print(f"Error saving product picture: {str(e)}")  # Debugging statement
                    image_path = product.product_picture  # Use the current image if there's an error
            else:
                print("Invalid file or no file selected, using the current product image.")  # Debugging statement
                image_path = product.product_picture  # Use the current image if the file is invalid
        else:
            print("No product_picture in request.files, using the current product image.")  # Debugging statement
            image_path = product.product_picture  # Fallback to current product's image path

        # Get the database connection
        conn = get_db_connection()
        print("Attempting to connect to the database...")  # Debugging statement

        if conn:
            print("Database connection successful.")  # Debugging statement
            cursor = conn.cursor()
            try:
                # Update product information in the database
                cursor.execute(""" 
                    UPDATE product SET product_name = %s, current_price = %s, previous_price = %s, 
                        in_stock = %s, flash_sale = %s, date_added = %s, product_picture = %s, description = %s
                    WHERE id = %s
                """, (product_name, current_price, previous_price, in_stock, flash_sale, date_added, image_path, description, product_id))

                conn.commit()
                print("SQL executed. Committing changes.")  # Debugging statement

                # Reflect changes in the product object for the current session (if applicable)
                product.product_name = product_name
                product.current_price = current_price
                product.previous_price = previous_price
                product.in_stock = in_stock
                product.flash_sale = flash_sale
                product.date_added = date_added
                product.product_picture = image_path
                product.description = description


                flash('Product updated successfully!', category='success')
                print("Product updated successfully in the database.")  # Debugging statement
            except db.Error as e:
                conn.rollback()
                print(f"Database error: {str(e)}")  # Debugging statement
                flash(f'An error occurred: {str(e)}', category='error')
            finally:
                cursor.close()
                conn.close()
        else:
            print("Database connection failed.")  # Debugging statement

        # Redirect using the passed product_id directly
        return redirect(url_for('home', product_id=product_id))

    return render_template('update_product.html', product=product, user=current_user, )
@app.route('/delete_product/<int:product_id>', methods=['POST'])
@login_required
def delete_product(product_id):
    # Get the product by its ID
    product = Product.get_by_id(product_id)
    
    if not product:
        flash('Product not found!', category='error')
        return redirect(url_for('products'))

    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            # Delete product from the database
            cursor.execute("DELETE FROM product WHERE id = %s", (product_id,))
            conn.commit()

            flash('Product deleted successfully!', category='success')
        except db.Error as e:
            conn.rollback()
            print(f"Database error: {str(e)}")  # Debugging statement
            flash(f'An error occurred: {str(e)}', category='error')
        finally:
            cursor.close()
            conn.close()
    else:
        flash('Database connection failed.', category='error')

    return redirect(url_for('your_products'))

@app.route('/info')
def info():
    return render_template('info.html', user=current_user)
# Add this function in app.py
def get_site_statistics():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    stats = {}
    
    try:
        # Get active users count
        cursor.execute("""
            SELECT COUNT(DISTINCT id) as active_users 
            FROM users 
            WHERE verified = TRUE
        """)
        stats['active_users'] = cursor.fetchone()['active_users']
        
        # Get total games/products available
        cursor.execute("""
            SELECT COUNT(id) as total_games 
            FROM product 
            WHERE in_stock > 0
        """)
        stats['total_games'] = cursor.fetchone()['total_games']
        
        # Calculate customer satisfaction based on average rating
        cursor.execute("""
            SELECT ROUND(AVG(rating) * 20, 1) as satisfaction 
            FROM reviews
        """)
        satisfaction = cursor.fetchone()['satisfaction']
        stats['satisfaction'] = satisfaction if satisfaction else 0
        
    except Exception as e:
        print(f"Error fetching statistics: {e}")
        stats = {
            'active_users': 0,
            'total_games': 0,
            'satisfaction': 0
        }
    finally:
        cursor.close()
        conn.close()
        
    return stats

# Update the about_us route
@app.route('/about_us')
def about_us():
    stats = get_site_statistics()
    return render_template('about_us.html', user=current_user, stats=stats)
@app.route('/community')
def community():
    return render_template('community.html', user=current_user)

# In your 
# In your Flask app file (e.g., app.py)
@app.route('/apply_seller', methods=['POST'])
@login_required
def apply_seller():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Handle file upload
    if 'valid_id' not in request.files:
        flash('No file part', 'danger')
        return redirect(request.url)
    
    file = request.files['valid_id']
    
    if file.filename == '':
        flash('No selected file', 'danger')
        return redirect(request.url)
    
    if file and allowed_file(file.filename):
        file_path = upload_to_supabase_storage(file, 'seller-valid-ids')
        cursor.execute("UPDATE users SET seller_request = %s, valid_id_path = %s WHERE id = %s", 
                       (1, file_path, current_user.id))
        conn.commit()
        
        flash("Your application to become a seller has been submitted.", "info")
        cursor.close()
        conn.close()
        return redirect(url_for('profile'))
    else:
        flash('Invalid file type. Only images and PDFs are allowed.', 'danger')
        cursor.close()
        conn.close()
        return redirect(request.url)



@app.route('/seller-verification', methods=['GET', 'POST'])
@login_required
def seller_verification():
    if current_user.is_seller:
        flash("You are already a seller or your verification is pending.", "warning")
        return redirect(url_for('home'))
    conn = get_db_connection()
    user_id = current_user.id  # Assuming you're using Flask-Login
    if request.method == 'POST':
        # Set the user's status to "pending verification" in the database
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET is_seller = %s WHERE id = %s", ('pending', user_id))
        conn.commit()
        cursor.close()
        flash("Seller verification request submitted. Awaiting admin approval.", "info")
        return redirect(url_for('home'))

    return render_template('seller_verification.html', user=current_user)

@app.route('/admin/seller_requests')
def seller_requests():
    conn = get_db_connection()
    admin_id = session.get('user_id')
    
    cursor = conn.cursor(dictionary=True)

    # Check if the user is admin
    cursor.execute("SELECT is_admin FROM users WHERE id = %s", (admin_id,))
    admin_result = cursor.fetchone()
    
    if not admin_result or not admin_result['is_admin']:
        flash("Unauthorized access. Admins only.", "danger")
        cursor.close()
        conn.close()
        return redirect(url_for('home'))  # Redirect non-admins to the home page

    # Query for users with pending seller requests if admin check passes
    cursor.execute("SELECT id, first_name, username, email, valid_id_path FROM users WHERE seller_request = %s", (1,))
    pending_sellers = cursor.fetchall()
    sales_query = """
    SELECT p.product_name AS product_name, SUM(o.price * o.quantity) AS total_sales
    FROM `order` o
    JOIN product p ON o.product_link = p.id
    GROUP BY product_name
    ORDER BY total_sales DESC;
    """
    cursor.execute(sales_query)
    sales_result = cursor.fetchall()
    labels = [row['product_name'] for row in sales_result]
    data = [row['total_sales'] for row in sales_result]
    cursor.close()
    conn.close()

    return render_template('dashboard/seller_requests.html', pending_requests=pending_sellers, user=current_user, labels=labels, data=data)

@app.route('/admin/sales_report')
def sales_report():
    conn = get_db_connection()
    if not  current_user.is_admin:
        return redirect('errors')
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
    SELECT product.product_name, SUM(`order`.quantity) AS total_sold, SUM(`order`.price) AS total_revenue
    FROM `order`
    JOIN `product` ON `order`.product_link = product.id
    GROUP BY product.id
""")

    sales_data = cursor.fetchall()

    cursor.execute("SELECT SUM(price * quantity) AS total_revenue, COUNT(id) AS total_orders FROM `order`")
    summary = cursor.fetchone()
    sales_query = """
    SELECT p.product_name AS product_name, SUM(o.price) AS price
    FROM `order` o
    JOIN product p ON o.product_link = p.id
    GROUP BY product_name
    ORDER BY price DESC;
    """
    cursor.execute(sales_query)
    sales_result = cursor.fetchall()
    labels = [row['product_name'] for row in sales_result]
    data = [row['price'] for row in sales_result]
    cursor.close()
    conn.close()

    return render_template('dashboard/admin_sales_report.html', sales_data=sales_data, summary=summary, user=current_user, labels=labels, data=data)
@app.route('/errors')
def errors():
    return render_template('dashboard/401.html')
@app.route('/admin/approve_seller/<int:user_id>', methods=['POST'])
def approve_seller(user_id):
    # Ensure only admins can access
    conn = get_db_connection()
    admin_id = session.get('user_id')
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT is_admin FROM users WHERE id = %s", (admin_id,))
    admin_result = cursor.fetchone()

    # Verify admin status
    if not admin_result or not admin_result['is_admin']:
        cursor.close()
        conn.close()
        return redirect(url_for('errors'))

    # SQL Query to update the user's seller status
    update_query = "UPDATE users SET is_seller = %s, seller_request = %s WHERE id = %s"
    cursor.execute(update_query, (1, 0, user_id))  # Set is_seller to 1 and seller_request to 0
    conn.commit()
    cursor.close()
    conn.close()

    flash('Seller has been approved successfully.', 'success')
    return redirect(url_for('seller_requests'))

@app.route('/admin/deny_seller/<int:user_id>', methods=['POST'])
def deny_seller(user_id):
    # Ensure only admins can access
    conn = get_db_connection()
    admin_id = session.get('user_id')
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT is_admin FROM users WHERE id = %s", (admin_id,))
    admin_result = cursor.fetchone()

    # Verify admin status
    if not admin_result or not admin_result['is_admin']:
        cursor.close()
        conn.close()
        return redirect(url_for('errors'))

    # SQL Query to deny the seller request
    deny_query = "UPDATE users SET seller_request = %s WHERE id = %s"
    cursor.execute(deny_query, (0, user_id))  # Set seller_request to 0
    conn.commit()
    cursor.close()
    conn.close()

    flash('Seller request denied!', category='info')
    return redirect(url_for('seller_requests'))



@app.route('/sell', methods=['GET'])
@login_required
def sell():
    return render_template('sell_on_gamebox.html', user=current_user)
@app.route('/labs')
def labs():
    return render_template('labs.html', user=current_user)
@app.route('/products', methods=['GET'])
@login_required
def products():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM product")
    
    products = cursor.fetchall()
    cursor.close()
    conn.close()

    
    return render_template('products.html', products=products, user=current_user)
@app.route('/your_products')
@seller_required
def your_products():
    conn=get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT p.*, u.username 
        FROM product p 
        JOIN users u ON p.user_id = u.id
        WHERE p.user_id = %s
    """, (current_user.id,))
    products = cursor.fetchall()
    cursor.close()
    conn.close()
    
    return render_template('your_product.html', user=current_user, products=products)
@app.route('/privacy')
def privacy():
    return render_template('privacy.html', user=current_user)
@app.route('/terms')
def terms():
    return render_template('terms.html', user=current_user)
@app.route('/submit_review/<int:product_id>', methods=['POST'])
@login_required
def submit_review(product_id):
    review_text = request.form.get('review_text')
    rating = request.form['rating']
    image = request.files.get('image')
    image_paths = None
    if image and allowed_file(image.filename):
        image_paths = upload_to_supabase_storage(image, 'reviews')
    user_id = current_user.id
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute('INSERT INTO reviews (product_id, user_id, rating, review_text, image_paths) VALUES (%s, %s, %s, %s, %s)',
                 (product_id, user_id, rating, review_text, image_paths))
    conn.commit()
    cursor.close()
    conn.close()
    flash('Review submitted successfully', category="success")
    return redirect(url_for('product_detail', product_id=product_id))
def your_view(request):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name FROM categories')
    categories = cursor.fetchall()
    cursor.close()
    conn.close()
    return render_template('base.html', categories=categories)
@app.route('/search', methods=['GET'])
def search():
    # Get query parameters from the form
    conn = get_db_connection()
    query = request.args.get('query', '')
    min_price = request.args.get('min_price', 0)
    max_price = request.args.get('max_price', 10000)
    sort_by = request.args.get('sort_by', 'product_name')
    order = request.args.get('order', 'asc')

    # Retrieve the overall min and max price for setting dynamic limits in the form
    overall_min_price, overall_max_price = Product.get_price_range()

    # Check if the user entered a query; if not, fetch all products
    if query:
        products = Product.search(query, min_price, max_price, sort_by, order)
    else:
        products = Product.get_all_search(min_price, max_price, sort_by, order)
    cursor = conn.cursor(dictionary=True)
    for product in products:
        cursor.execute('''
            SELECT IFNULL(SUM(quantity), 0) AS total_quantity
            FROM `order`
            WHERE product_link = %s AND status = 'delivered'
        ''', (product['id'],))
        total_ordered = cursor.fetchone()['total_quantity']
        product['total_ordered'] = total_ordered  # Add total_ordered to each product
        cursor.execute('''
            SELECT IFNULL(AVG(rating), 0) AS avg_rating
            FROM `reviews`
            WHERE product_id = %s
        ''', (product['id'],))
        avg_rating = cursor.fetchone()['avg_rating']
        product['avg_rating'] = avg_rating  # Add avg_rating to each product
        cursor.execute('''
            SELECT 
                IFNULL(AVG(rating), 0) AS avg_rating,
                COUNT(*) AS review_count
            FROM `reviews`
            WHERE product_id = %s
        ''', (product['id'],))
        review_data = cursor.fetchone()
        product['review_count'] = review_data['review_count']

    return render_template('search_result.html', user=current_user, products=products,
                           min_price=overall_min_price, max_price=overall_max_price)
@app.route('/search_sellers', methods=['GET'])
def search_sellers():
    query = request.args.get('query', '')

    if not query:
        flash('Please enter a search term.', 'warning')
        return redirect(url_for('home'))

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    # Modified query to include product count for each seller
    cursor.execute("""
        SELECT u.id, u.username, u.first_name, u.email, u.image_path,
               COUNT(p.id) as product_count
        FROM users u
        LEFT JOIN product p ON u.id = p.user_id
        WHERE u.is_seller = TRUE
        AND (u.username ILIKE %s OR u.first_name ILIKE %s)
        GROUP BY u.id, u.username, u.first_name, u.email, u.image_path
    """, (f'%{query}%', f'%{query}%'))

    sellers = cursor.fetchall()
    cursor.close()
    conn.close()

    return render_template('search_results.html', user=current_user, sellers=sellers, query=query)
@app.route('/get-suggestions', methods=['GET'])
def get_suggestions():
    query = request.args.get('query', '').lower()
    if not query:
        return jsonify([])  # Return an empty list if no query

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    # Fetch matching product names
    cursor.execute("SELECT * FROM product WHERE product_name ILIKE %s LIMIT 5", (f"%{query}%",))
    results = cursor.fetchall()
    cursor.close()
    return jsonify(results)
# Add this route to app.py
@app.route('/library')
@login_required
def library():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Fetch delivered orders and their products
    cursor.execute('''
        SELECT DISTINCT p.*, o.order_date
        FROM `order` o
        JOIN product p ON o.product_link = p.id
        WHERE o.customer_link = %s 
        AND o.status = 'delivered'
        ORDER BY o.order_date DESC
    ''', (current_user.id,))
    
    library_items = cursor.fetchall()
    
    cursor.close()
    conn.close()
    
    return render_template('library.html', 
                         user=current_user, 
                         library_items=library_items)
@app.route('/category/<category_name>')
def category_page(category_name):
    # Fetch products grouped by category
    products_by_category = get_products_by_category(category_name)

    # Pass products_by_category to the template
    return render_template('category_page.html', 
                           category_name=category_name, 
                           products_by_category=products_by_category, 
                           user=current_user)

def get_products_by_category(category_name):
    print(f"Fetching products for category: {category_name}")  # Debugging line
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    
    # Corrected query to use the column `name` from the `categories` table for filtering
    query = """
    SELECT p.id, p.product_name, p.current_price, p.product_picture, p.in_stock, p.previous_price, p.flash_sale, p.date_added, c.name AS category_name
    FROM product p
    JOIN categories c ON p.category_id = c.id
    WHERE c.name = %s
    """
    
    cursor.execute(query, (category_name,))
    products = cursor.fetchall()
    print(f"Found products: {products}")  # Debugging line
    
    # Group products by category
    products_by_category = {}
    for product in products:
        category = product['category_name']
        if category not in products_by_category:
            products_by_category[category] = []
        products_by_category[category].append(product)

    return products_by_category
# In app.py, add this function
def get_category_counts():
    conn = get_db_connection()
    if conn is None:
        return {}
    cursor = conn.cursor(dictionary=True)
    
    # Query to count products in each category
    query = """
        SELECT c.name AS category_name, COUNT(p.id) as product_count
        FROM categories c
        LEFT JOIN product p ON c.id = p.category_id
        GROUP BY c.id, c.name
        ORDER BY c.name
    """
    
    cursor.execute(query)
    category_counts = {row['category_name']: row['product_count'] for row in cursor.fetchall()}
    
    cursor.close()
    conn.close()
    return category_counts

# Modify your route that renders base.html to include category counts
@app.context_processor
def inject_category_counts():
    return dict(category_counts=get_category_counts())

class User(UserMixin):
    def __init__(self, id, email, username, first_name, password, date_joined, image_path, bio, verified, is_admin, is_seller, valid_id_path, address):
        self.id = id
        self.email = email
        self.username = username
        self.first_name = first_name
        self.password = password
        self.date_joined = date_joined
        self.image_path = image_path
        self.bio = bio
        self.verified = verified 
        self.is_admin = is_admin
        self.is_seller = is_seller
        self.valid_id_path = valid_id_path
        self.address = address

        

    @staticmethod
    def get_by_email(email):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
            user_data = cursor.fetchone()
            if user_data:
                return User(
                    user_data['id'], 
                    user_data['email'], 
                    user_data['username'], 
                    user_data['first_name'], 
                    user_data['password'],
                    user_data['date_joined'],
                    user_data['image_path'],
                    user_data['bio'],
                    user_data['verified'],
                    user_data['is_admin'],
                    user_data['is_seller'],
                    user_data['valid_id_path'],
                    user_data['address']
                )
            return None
        finally:
            cursor.close()
            connection.close()
    @staticmethod
    def get_by_username(username):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM users WHERE username = %s", (username,))
            user_data = cursor.fetchone()
            if user_data:
                return User(
                    user_data['id'], 
                    user_data['email'], 
                    user_data['username'], 
                    user_data['first_name'], 
                    user_data['password'],
                    user_data['date_joined'],
                    user_data['image_path'],
                    user_data['bio'],
                    user_data['verified'],
                    user_data['is_admin'],
                    user_data['is_seller'],
                    user_data['valid_id_path'],
                    user_data['address']
                )
            return None
        finally:
            cursor.close()
            connection.close()
    @staticmethod
    def get_by_id(user_id):
        connection = get_db_connection()  # Get a new connection
        cursor = connection.cursor(dictionary=True)  # Create a cursor
        try:
            cursor.execute("SELECT * FROM users WHERE id = %s", (user_id,))
            user_data = cursor.fetchone()
            if user_data:
                return User(
                    user_data['id'], 
                    user_data['email'], 
                    user_data['username'], 
                    user_data['first_name'], 
                    user_data['password'],
                    user_data['date_joined'],
                    user_data['image_path'],
                    user_data['bio'],
                    user_data['verified'],
                    user_data['is_admin'],
                    user_data['is_seller'],
                    user_data['valid_id_path'],
                    user_data['address']
                )
            return None
        finally:
            cursor.close() 
            connection.close()
class Product:
    def __init__(self, id, product_name, current_price, previous_price, in_stock, product_picture, flash_sale, date_added, description, user_id, category_id):
        self.id = id
        self.product_name = product_name
        self.current_price = current_price
        self.previous_price = previous_price
        self.in_stock = in_stock
        self.product_picture = product_picture
        self.flash_sale = flash_sale
        self.date_added = date_added
        self.description = description
        self.user_id = user_id
        self.category_id = category_id

    @staticmethod
    def get_all(limit=None, offset=None):
        query = "SELECT * FROM product"
        if limit:
            query += " LIMIT %s OFFSET %s"  # Add pagination clause

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        if limit:
            cursor.execute(query, (limit, offset))
        else:
            cursor.execute(query)

        products = cursor.fetchall()
        cursor.close()
        connection.close()
        return products
    @staticmethod
    def get_by_id(product_id):
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM product WHERE id = %s", (product_id,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if row:
            return Product(
                id=row['id'], product_name=row['product_name'],
                current_price=row['current_price'], previous_price=row['previous_price'],
                in_stock=row['in_stock'], product_picture=row['product_picture'],
                flash_sale=row['flash_sale'], date_added=row['date_added'],
                description=row['description'], user_id=row['user_id'],
                category_id=row['category_id']
            )

    @staticmethod
    def add_products(product_name, current_price, previous_price, in_stock, product_picture, flash_sale, date_added, description, user_id, category_id):

        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            cursor.execute(
                "INSERT INTO product (product_name, current_price, previous_price, in_stock, product_picture, flash_sale, date_added, description, user_id, category_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (product_name, current_price, previous_price, in_stock, product_picture, flash_sale, date_added, description, user_id, category_id)
            )
            connection.commit()
        except Exception as e:
            print(f"Error inserting product: {e}")  # Log the error
            connection.rollback()  # Rollback if there's an error
        finally:
            cursor.close()
            connection.close()
    @staticmethod
    def search(query, min_price=0, max_price=10000, sort_by='product_name', order='asc'):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        
        # Ensure the sort_by column is valid to avoid SQL injection
        allowed_sort_columns = ['product_name', 'current_price', 'popularity', 'ratings']
        if sort_by not in allowed_sort_columns:
            sort_by = 'product_name'
        
        try:
            if sort_by == 'ratings':
                # Always use descending order for ratings to show highest first
                order = 'DESC'
                sql_query = f"""
                    SELECT p.*, COALESCE(r.avg_rating, 0) AS ratings
                    FROM product p
                    LEFT JOIN (
                        SELECT product_id, AVG(rating) AS avg_rating
                        FROM reviews
                        GROUP BY product_id
                    ) r ON p.id = r.product_id
                    WHERE p.product_name LIKE %s 
                    AND p.current_price BETWEEN %s AND %s
                    ORDER BY r.avg_rating {order}
                """
            elif sort_by == 'popularity':
                # Always use descending order for popularity to show most popular first
                order = 'DESC'
                sql_query = f"""
                    SELECT p.*, COALESCE(o.order_count, 0) AS popularity
                    FROM product p
                    LEFT JOIN (
                        SELECT product_link, COUNT(*) AS order_count
                        FROM `order`
                        WHERE status = 'delivered'
                        GROUP BY product_link
                    ) o ON p.id = o.product_link
                    WHERE p.product_name LIKE %s 
                    AND p.current_price BETWEEN %s AND %s
                    ORDER BY o.order_count {order}
                """
            else:
                sql_query = f"""
                    SELECT * FROM product 
                    WHERE product_name LIKE %s 
                    AND current_price BETWEEN %s AND %s
                    ORDER BY {sort_by} {order}
                """
            
            cursor.execute(sql_query, (f'%{query}%', min_price, max_price))
            return cursor.fetchall()
        finally:
            cursor.close()
            connection.close()

    @staticmethod
    def get_all_search(min_price=0, max_price=10000, sort_by='product_name', order='asc'):
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        
        # Ensure the sort_by column is valid to avoid SQL injection
        allowed_sort_columns = ['product_name', 'current_price', 'popularity', 'ratings']
        if sort_by not in allowed_sort_columns:
            sort_by = 'product_name'
        
        try:
            if sort_by == 'ratings':
                # Always use descending order for ratings to show highest first
                order = 'DESC'
                sql_query = f"""
                    SELECT p.*, COALESCE(r.avg_rating, 0) AS ratings
                    FROM product p
                    LEFT JOIN (
                        SELECT product_id, AVG(rating) AS avg_rating
                        FROM reviews
                        GROUP BY product_id
                    ) r ON p.id = r.product_id
                    WHERE p.current_price BETWEEN %s AND %s
                    ORDER BY r.avg_rating {order}
                """
            elif sort_by == 'popularity':
                # Always use descending order for popularity to show most popular first
                order = 'DESC'
                sql_query = f"""
                    SELECT p.*, COALESCE(o.order_count, 0) AS popularity
                    FROM product p
                    LEFT JOIN (
                        SELECT product_link, COUNT(*) AS order_count
                        FROM `order`
                        GROUP BY product_link
                    ) o ON p.id = o.product_link
                    WHERE p.current_price BETWEEN %s AND %s
                    ORDER BY o.order_count {order}
                """
            else:
                sql_query = f"""
                    SELECT * FROM product 
                    WHERE current_price BETWEEN %s AND %s
                    ORDER BY {sort_by} {order}
                """
            
            cursor.execute(sql_query, (min_price, max_price))
            return cursor.fetchall()
        finally:
            cursor.close()
            connection.close()
    @staticmethod
    def get_price_range():
        connection = get_db_connection()
        cursor = connection.cursor()
        try:
            # Fetch the minimum and maximum price from the database
            cursor.execute("SELECT MIN(current_price), MAX(current_price) FROM product")
            min_price, max_price = cursor.fetchone()
            return min_price or 0, max_price or 10000
        finally:
            cursor.close()
            connection.close()
    @staticmethod
    def get_related_products(product_id, category_id, limit=4):
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            query = """
            SELECT p.*, 
                   IFNULL(AVG(r.rating), 0) as avg_rating,
                   COUNT(DISTINCT o.id) as total_orders
            FROM product p
            LEFT JOIN reviews r ON p.id = r.product_id
            LEFT JOIN `order` o ON p.id = o.product_link AND o.status = 'delivered'
            WHERE p.category_id = %s
            AND p.id != %s
            GROUP BY p.id
            ORDER BY RAND()
            LIMIT %s
            """
            cursor.execute(query, (category_id, product_id, limit))
            related_products = cursor.fetchall()
            cursor.close()
            conn.close()
            return related_products
class Category:
    def __init__(self, name):
        self.name = name
    
    @staticmethod
    def get_all_categories():
        connection = get_db_connection()
        cursor=connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM categories")
        categories = cursor.fetchall()
        cursor.close()
        connection.close()
        return categories
    @staticmethod
    def add_category(name):
        connection = get_db_connection()
        cursor=connection.cursor()
        cursor.execute("INSER INTO categories (name) VALUES (%s)", (name))
        connection.commit()
        cursor.close()
        connection.close()
    @staticmethod
    def get_category_id(category_id):
        connection = get_db_connection()
        cursor=connection.cursor(dictionary=True)
        cursor.execute("SELECT * FROM categories WHERE id = %s", (category_id,))
        category= cursor.fetchone()
        cursor.close()
        connection.close()
        return category


if __name__ == '__main__':
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, use_reloader=False, allow_unsafe_werkzeug=True)

