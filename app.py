from flask import Flask, render_template, request, redirect, session, url_for, flash
import mysql.connector
from collections import defaultdict
from oauth2client.service_account import ServiceAccountCredentials
from google.oauth2.service_account import Credentials
import gspread
import threading
import time
import re
import socket
from datetime import date, timedelta,datetime
from google.auth.exceptions import TransportError
from google.auth.transport.requests import Request
from PIL import Image
import os
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from mysql.connector import connect, Error  # <- add this at the top of your file

import webbrowser
from threading import Timer
from mysql.connector import errorcode


app = Flask(__name__)
app.secret_key = "secret_key"
def connect_db(db_name="pg_db"):  # default to pg_db
    print(f"Connecting to database: {db_name}")
    return mysql.connector.connect(
        host='localhost',
        user='root',
        password='admin',
        database=db_name
    )

def init_db():
    # Step 1: Connect without DB to create database if it doesn't exist
    db = mysql.connector.connect(
        host='localhost',
        user='root',
        password='admin'
    )
    c = db.cursor()
    c.execute("CREATE DATABASE IF NOT EXISTS pg_db")
    db.commit()
    c.close()
    db.close()
    print("Database pg_db ensured!")

    # Step 2: Connect to the actual DB to create tables
    db = connect_db()  # connects to pg_db by default
    c = db.cursor()

    # ------------------- USERS table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        name VARCHAR(100) NOT NULL,
        mobile VARCHAR(15) NOT NULL UNIQUE,
        email VARCHAR(100) NOT NULL,
        password VARCHAR(255) NOT NULL,
        joined_date DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # ------------------- PGS table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS pgs (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        user_id INT NOT NULL,
        pg_name VARCHAR(100) NOT NULL,
        pg_address VARCHAR(255),
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # ------------------- FLOORS table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS floors (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        pg_id INT,
        floor_no INT NOT NULL
    )
    """)

    # ------------------- BLOCKS table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS blocks (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        pg_id INT,
        floor_id INT NOT NULL,
        block_no VARCHAR(20) NOT NULL
    )
    """)

    # ------------------- BEDS table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS beds (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        pg_id INT,
        block_id INT NOT NULL,
        resident_id INT,
        bed_no VARCHAR(20) NOT NULL,
        status ENUM('Available','Booked') DEFAULT 'Available'
    )
    """)

    # ------------------- RESIDENT table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS resident (
        id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
        pg_id INT NULL,
        full_name VARCHAR(100) NOT NULL,
        aadhar_number VARCHAR(20) NOT NULL,
        hometown_address TEXT NULL,
        mobile_number VARCHAR(15) NOT NULL,
        age INT DEFAULT 0,
        guardian_name VARCHAR(100) NULL,
        guardian_mobile VARCHAR(15) NULL,
        company_college_name VARCHAR(100) NULL,
        gender ENUM('Male','Female','Other') DEFAULT 'Male',
        email VARCHAR(100) NULL,
        vehicle_owned TINYINT(1) DEFAULT 0,
        vehicle_number VARCHAR(20) NULL,
        floor_no VARCHAR(20) NULL,
        block_no VARCHAR(20) NULL,
        bed_no VARCHAR(50) NULL,
        security_deposit DECIMAL(10,2) DEFAULT 0.00,
        monthly_rent DECIMAL(10,2) DEFAULT 0.00,
        rent_paid_date DATE NULL,
        rent_due_status ENUM('Paid','Due') DEFAULT 'Paid',
        INDEX idx_pg_id (pg_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    # ------------------- PAYMENTS table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS payments (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        pg_id INT,
        resident_id INT NOT NULL,
        bed_id INT NOT NULL,
        amount DECIMAL(10,2) NOT NULL,
        payment_type ENUM('Deposit','Rent') NOT NULL,
        payment_date DATE NOT NULL,
        valid_until DATE,
        refunded ENUM('Yes','No') DEFAULT 'No',
        status ENUM('Paid','Due') DEFAULT 'Paid',
        valid_from DATE,
        valid_to DATE,
        invoice_no VARCHAR(100),
        reference_id VARCHAR(100)
    )
    """)

    # ------------------- REPAYMENT HISTORY table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS repayment_history (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        pg_id INT,
        resident_id INT NOT NULL,
        bed_id INT NOT NULL,
        payment_date DATE NOT NULL,
        amount_paid DECIMAL(10,2) NOT NULL
    )
    """)

    # ------------------- BED HISTORY table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS bed_history (
        id INT NOT NULL PRIMARY KEY AUTO_INCREMENT,
        pg_id INT,
        bed_id INT NOT NULL,
        resident_id INT NOT NULL,
        action VARCHAR(50),
        action_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        rent DECIMAL(10,2),
        deposit DECIMAL(10,2),
        returned_deposit DECIMAL(10,2),
        remark TEXT,
        release_time DATETIME,
        action_date DATETIME DEFAULT CURRENT_TIMESTAMP,
        payment_id INT,
        invoice_no VARCHAR(50)
    )
    """)

    # ------------------- PG EMAIL CONFIG table -------------------
    c.execute("""
    CREATE TABLE IF NOT EXISTS pg_email_config (
        id INT AUTO_INCREMENT PRIMARY KEY,
        pg_id INT NOT NULL,
        sender_email VARCHAR(255) NOT NULL,
        sender_password VARCHAR(255) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (pg_id) REFERENCES pgs(id) ON DELETE CASCADE
    )
    """)

    # Commit changes and close connection
    db.commit()
    c.close()
    db.close()
    print("Database and tables are ready!")

    
@app.route('/')
def home():
    return redirect(url_for('login'))

# ========================== LOGIN & SIGNUP ==========================

# ========================== LOGIN ==========================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        mobile = request.form.get('mobile')
        password = request.form.get('password')

        try:
            db = connect_db("pg_db")  # ✅ Specify your DB here
            c = db.cursor(dictionary=True)


            # Check user credentials
            c.execute("SELECT * FROM users WHERE mobile=%s AND password=%s", (mobile, password))
            user = c.fetchone()

            if not user:
                flash("❌ Invalid credentials", "danger")
                return redirect(url_for('login'))

            # Store user in session
            session['user'] = user

            # Fetch PGs for this user
            c.execute("SELECT * FROM pgs WHERE user_id=%s", (user['id'],))
            pgs = c.fetchall()

            c.close()
            db.close()

            if not pgs:
                # No PG → redirect to add PG
                return redirect(url_for('add_pg'))
            elif len(pgs) == 1:
                # Only one PG → auto-select
                session['pg'] = pgs[0]
                session['pg_id'] = pgs[0]['id']
                return redirect(url_for('dashboard'))
            else:
                # Multiple PGs → show select PG page
                return render_template('select_pg.html', pgs=pgs, user=user)

        except Exception as e:
            flash(f"⚠️ Error: {str(e)}", "danger")
            return redirect(url_for('login'))

    return render_template('login.html')


# =============== SIGNUP =================
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        vals = {k: request.form[k] for k in ['name', 'mobile', 'email', 'password']}
        db = connect_db()
        c = db.cursor()
        c.execute("""INSERT INTO users (name, mobile, email, password, joined_date)
                     VALUES (%s, %s, %s, %s, %s)""", 
                  (vals['name'], vals['mobile'], vals['email'], vals['password'], datetime.now()))
        db.commit()
        c.close()
        db.close()
        flash("Signup successful. Please login.", "success")
        return redirect(url_for('login'))
    return render_template('signup.html')

#=========================================== Add PG ============================

@app.route('/add-pg', methods=['GET', 'POST'])
def add_pg():
    # Ensure user is logged in
    if 'user' not in session:
        return redirect(url_for('login'))

    user = session['user']

    if request.method == 'POST':
        pg_name = request.form.get('pg_name')
        pg_address = request.form.get('pg_address')

        if not pg_name or not pg_address:
            flash("⚠️ Please provide both PG name and address.", "warning")
            return render_template('add_pg.html', user=user)

        try:
            db = connect_db()
            c = db.cursor(dictionary=True)

            # Insert new PG record
            c.execute(
                "INSERT INTO pgs (user_id, pg_name, pg_address) VALUES (%s, %s, %s)",
                (user['id'], pg_name, pg_address)
            )
            db.commit()

            # Get the inserted PG ID
            pg_id = c.lastrowid

            # Fetch the full PG details
            c.execute("SELECT * FROM pgs WHERE id=%s", (pg_id,))
            pg = c.fetchone()

            # Store PG info in session
            session['pg'] = pg
            session['pg_id'] = pg['id']

            flash("✅ PG added successfully!", "success")
            return redirect(url_for('dashboard'))

        except Error as e:
            flash(f"❌ Database error: {e}", "danger")
            return render_template('add_pg.html', user=user)

        finally:
            if c:
                c.close()
            if db:
                db.close()

    # Render the add PG form
    return render_template('add_pg.html', user=user)


# ========================================== Select PG ===========
@app.route('/select_pg', methods=['GET', 'POST'])
def select_pg():
    if 'user' not in session:
        flash("❌ Please login first", "danger")
        return redirect(url_for('login'))

    user = session['user']
    user_id = user['id']

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Fetch all PGs with address for this user
    c.execute("SELECT id, pg_name, pg_address FROM pgs WHERE user_id=%s", (user_id,))
    pgs = c.fetchall()

    c.close()
    db.close()

    # Auto-select if only one PG
    if len(pgs) == 1:
        session['pg'] = pgs[0]
        session['pg_id'] = pgs[0]['id']
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        pg_id = request.form.get('pg_id')
        selected_pg = next((pg for pg in pgs if str(pg['id']) == str(pg_id)), None)
        if not selected_pg:
            flash("❌ Invalid PG selection", "danger")
            return redirect(url_for('select_pg'))

        # Set selected PG in session
        session['pg'] = selected_pg
        session['pg_id'] = selected_pg['id']
        return redirect(url_for('dashboard'))

    return render_template("select_pg.html", pgs=pgs, user=user)


# ========================== DASHBOARD ==========================

@app.route('/dashboard')
def dashboard():
    # Redirect if user not logged in
    if 'user' not in session:
        return redirect(url_for('login'))

    if 'pg_id' not in session:
        return redirect(url_for('select_pg'))

    pg_id = session['pg_id']

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Fetch PG info
    c.execute("SELECT * FROM pgs WHERE id=%s", (pg_id,))
    pg = c.fetchone()

    # Total beds and available beds
    c.execute("SELECT COUNT(*) AS total_beds FROM beds b JOIN blocks bl ON b.block_id = bl.id WHERE bl.pg_id=%s", (pg_id,))
    total_beds = c.fetchone()['total_beds'] or 0

    c.execute("SELECT COUNT(*) AS available_beds FROM beds b JOIN blocks bl ON b.block_id = bl.id WHERE bl.pg_id=%s AND b.status='Available'", (pg_id,))
    available_beds = c.fetchone()['available_beds'] or 0

    # Sharing stats dictionary
    sharing_stats = defaultdict(lambda: {'total': 0, 'available': 0})

    c.execute("SELECT id FROM blocks WHERE pg_id=%s", (pg_id,))
    blocks = c.fetchall()

    for block in blocks:
        block_id = block['id']

        # Total beds in block
        c.execute("SELECT COUNT(*) AS total FROM beds WHERE block_id=%s", (block_id,))
        total_in_block = c.fetchone()['total']

        # Available beds in block
        c.execute("SELECT COUNT(*) AS available FROM beds WHERE block_id=%s AND status='Available'", (block_id,))
        available_in_block = c.fetchone()['available']

        if total_in_block > 0:
            key = str(total_in_block)  # e.g., "1", "2", "3" sharing room
            sharing_stats[key]['total'] += total_in_block
            sharing_stats[key]['available'] += available_in_block

    # Block-wise stats
    block_stats = []
    for block in blocks:
        block_id = block['id']
        c.execute("SELECT block_no FROM blocks WHERE id=%s", (block_id,))
        block_no = c.fetchone()['block_no']

        c.execute("SELECT COUNT(*) AS total FROM beds WHERE block_id=%s", (block_id,))
        total_in_block = c.fetchone()['total']

        c.execute("SELECT COUNT(*) AS available FROM beds WHERE block_id=%s AND status='Available'", (block_id,))
        available_in_block = c.fetchone()['available']

        block_stats.append({
            'block_no': block_no,
            'total_beds': total_in_block,
            'available_beds': available_in_block
        })

    c.close()
    db.close()

    return render_template(
        "dashboard.html",
        user=session['user'],
        pg=pg,
        total_beds=total_beds,
        available_beds=available_beds,
        sharing_stats=sharing_stats,
        block_stats=block_stats
    )
# ========================== PROFILE ==========================
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user' not in session:
        return redirect(url_for('login'))

    user = session['user']
    pg = session.get('pg')  # current selected PG

    if request.method == 'POST':
        try:
            # ✅ Collect form data
            vals = {
                'name': request.form.get('name'),
                'mobile': request.form.get('mobile'),
                'email': request.form.get('email'),
                'pg_name': request.form.get('pg_name'),
                'pg_address': request.form.get('pg_address')
            }

            db = connect_db()
            c = db.cursor(dictionary=True)

            # ✅ Update user info
            c.execute("""
                UPDATE users 
                SET name=%s, mobile=%s, email=%s 
                WHERE id=%s
            """, (vals['name'], vals['mobile'], vals['email'], user['id']))

            # ✅ Update PG info
            if pg:  # if a PG is selected
                c.execute("""
                    UPDATE pgs 
                    SET pg_name=%s, pg_address=%s 
                    WHERE id=%s
                """, (vals['pg_name'], vals['pg_address'], pg['id']))

            db.commit()
            c.close()
            db.close()

            # ✅ Update session
            session['user'].update({
                'name': vals['name'],
                'mobile': vals['mobile'],
                'email': vals['email']
            })
            if pg:
                session['pg'].update({
                    'pg_name': vals['pg_name'],
                    'pg_address': vals['pg_address']
                })

            flash("✅ Profile updated successfully!", "success")
            return redirect(url_for('profile'))

        except Exception as e:
            flash(f"❌ Error updating profile: {str(e)}", "danger")

    return render_template('profile.html', user=session['user'], pg=session.get('pg'))

# ========================== FLOOR & BLOCK MANAGEMENT ==========================

@app.route('/floor-blocks')
def floor_blocks():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Fetch floors for this PG
    c.execute("SELECT * FROM floors WHERE pg_id=%s", (pg_id,))
    floors = c.fetchall()

    floor_blocks_map = {}
    for floor in floors:
        c.execute("SELECT * FROM blocks WHERE floor_id=%s AND pg_id=%s", (floor['id'], pg_id))
        floor_blocks_map[floor['id']] = c.fetchall()

    c.close()
    db.close()
    return render_template("floor_blocks.html", floors=floors, floor_blocks_map=floor_blocks_map, user=session['user'])

@app.route('/add-floor')
def add_floor():
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor()
    c.execute("SELECT MAX(floor_no) FROM floors WHERE pg_id=%s", (pg_id,))
    last_no = c.fetchone()[0] or 0
    new_floor = last_no + 1
    c.execute("INSERT INTO floors (pg_id, floor_no) VALUES (%s, %s)", (pg_id, new_floor))
    db.commit()
    c.close()
    db.close()
    flash("Floor added successfully!", "success")
    return redirect(url_for('floor_blocks'))

@app.route('/add-block/<int:floor_id>')
def add_block(floor_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor()

    # Get floor_no for this floor under this PG
    c.execute("SELECT floor_no FROM floors WHERE id=%s AND pg_id=%s", (floor_id, pg_id))
    row = c.fetchone()
    if not row:
        flash("Floor not found!", "danger")
        c.close()
        db.close()
        return redirect(url_for('floor_blocks'))

    floor_no = row[0]

    # Count existing blocks for this floor in this PG
    c.execute("SELECT COUNT(*) FROM blocks WHERE floor_id=%s AND pg_id=%s", (floor_id, pg_id))
    block_count = c.fetchone()[0]

    block_no = f"B{floor_no}0{block_count + 1}"
    c.execute("INSERT INTO blocks (floor_id, pg_id, block_no) VALUES (%s, %s, %s)", (floor_id, pg_id, block_no))
    db.commit()
    c.close()
    db.close()
    flash("Block added successfully!", "success")
    return redirect(url_for('floor_blocks'))

@app.route('/delete-floor/<int:floor_id>')
def delete_floor(floor_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Check if floor belongs to this PG
    c.execute("SELECT COUNT(*) AS cnt FROM floors WHERE id=%s AND pg_id=%s", (floor_id, pg_id))
    if c.fetchone()['cnt'] == 0:
        flash("Floor not found in this PG.", "danger")
        c.close()
        db.close()
        return redirect(url_for('floor_blocks'))

    # Check if floor has any blocks
    c.execute("SELECT COUNT(*) AS cnt FROM blocks WHERE floor_id=%s AND pg_id=%s", (floor_id, pg_id))
    if c.fetchone()['cnt'] > 0:
        flash("Cannot delete floor! There are blocks assigned to it.", "danger")
        c.close()
        db.close()
        return redirect(url_for('floor_blocks'))

    # Safe to delete
    c.execute("DELETE FROM floors WHERE id=%s AND pg_id=%s", (floor_id, pg_id))
    db.commit()
    c.close()
    db.close()
    flash("Floor deleted successfully!", "success")
    return redirect(url_for('floor_blocks'))

@app.route('/delete-block/<int:block_id>')
def delete_block(block_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Check if block belongs to this PG
    c.execute("SELECT COUNT(*) AS cnt FROM blocks WHERE id=%s AND pg_id=%s", (block_id, pg_id))
    if c.fetchone()['cnt'] == 0:
        flash("Block not found in this PG.", "danger")
        c.close()
        db.close()
        return redirect(url_for('floor_blocks'))

    # Check if block has any beds
    c.execute("SELECT COUNT(*) AS cnt FROM beds WHERE block_id=%s", (block_id,))
    if c.fetchone()['cnt'] > 0:
        flash("Cannot delete block! There are beds assigned to it.", "danger")
        c.close()
        db.close()
        return redirect(url_for('floor_blocks'))

    # Safe to delete
    c.execute("DELETE FROM blocks WHERE id=%s AND pg_id=%s", (block_id, pg_id))
    db.commit()
    c.close()
    db.close()
    flash("Block deleted successfully!", "success")
    return redirect(url_for('floor_blocks'))


# ================================ Exception For Block And Floors ==========

# ========================== EMAIL & PASSWORD ==========================
# ========================== EMAIL & PASSWORD ==========================
@app.route('/emailpass/<int:pg_id>')
def emailpass(pg_id):
    # ------------------- Check User Session -------------------
    user = session.get('user')
    if not user:
        return redirect(url_for('login'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    try:
        # Fetch PG email credentials from pg_email_config
        c.execute("""
            SELECT sender_email AS email, sender_password AS password
            FROM pg_email_config
            WHERE pg_id = %s
        """, (pg_id,))
        pg = c.fetchone()

        # If credentials not found, create empty placeholders
        if not pg:
            pg = {'email': '', 'password': ''}  # empty fields to allow entry
            flash("⚠️ PG email credentials not found. You can add them below.", "info")

            

        return render_template("emailpass.html", pg=pg, user=user, pg_id=pg_id)

    finally:
        c.close()
        db.close()


@app.route('/save-pg-email/<int:pg_id>', methods=['POST'])
def save_pg_email(pg_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    sender_email = request.form.get('sender_email')
    sender_password = request.form.get('sender_password')

    db = connect_db()
    c = db.cursor()

    try:
        # Check if entry exists
        c.execute("SELECT * FROM pg_email_config WHERE pg_id=%s", (pg_id,))
        exists = c.fetchone()

        if exists:
            # Update existing
            c.execute("""
                UPDATE pg_email_config
                SET sender_email=%s, sender_password=%s
                WHERE pg_id=%s
            """, (sender_email, sender_password, pg_id))
        else:
            # Insert new
            c.execute("""
                INSERT INTO pg_email_config (pg_id, sender_email, sender_password)
                VALUES (%s, %s, %s)
            """, (pg_id, sender_email, sender_password))

        db.commit()
        flash("PG email configuration saved successfully!", "success")
    except Exception as e:
        db.rollback()
        flash(f"Error saving email configuration: {str(e)}", "danger")
    finally:
        c.close()
        db.close()

    return redirect(url_for('emailpass', pg_id=pg_id))


# ================================ Email configuration======================
def get_email_config(pg_id):
    """Fetch sender email & password for the given PG."""
    db = connect_db()
    c = db.cursor(dictionary=True)
    try:
        c.execute("SELECT sender_email, sender_password FROM pg_email_config WHERE pg_id = %s", (pg_id,))
        config = c.fetchone()
        return config if config else None
    finally:
        c.close()
        db.close()



def _send_email_thread(sender_email, sender_password, to_email, subject, body):
    """Actual sending function to run in a thread."""
    try:
        msg = MIMEMultipart('alternative')
        msg['From'] = sender_email
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'html'))

        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(sender_email, sender_password)
            server.send_message(msg)
            print(f"📧 Email sent to: {to_email}")

    except smtplib.SMTPAuthenticationError:
        print(f"❌ Email login failed for: {sender_email}")
    except Exception as e:
        print(f"❌ Failed to send email to {to_email}: {e}")


def send_email(pg_id, to_email, subject, body):
    """Send email asynchronously without blocking main code."""
    config = get_email_config(pg_id)
    if not config:
        print("⚠️ No email configuration found for PG:", pg_id)
        return False

    sender_email = config.get('sender_email')
    sender_password = config.get('sender_password')

    if not sender_email or not sender_password:
        print("⚠️ Email or password missing for PG:", pg_id)
        return False

    # Start sending email in a separate thread
    thread = threading.Thread(target=_send_email_thread, args=(sender_email, sender_password, to_email, subject, body))
    thread.start()
    return True



# ====================================== BEDS MANAGEMET ====================
# ========================== BED ASSIGNMENT ==========================

@app.route('/beds')
def bed_assignment():
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Fetch floors for this PG
    c.execute("SELECT * FROM floors WHERE pg_id=%s", (pg_id,))
    floors = c.fetchall()

    floor_blocks_beds = []
    for floor in floors:
        c.execute("SELECT * FROM blocks WHERE floor_id=%s AND pg_id=%s", (floor['id'], pg_id))
        blocks = c.fetchall()
        for block in blocks:
            c.execute("SELECT * FROM beds WHERE block_id=%s", (block['id'],))
            beds = c.fetchall()
            block['beds'] = beds
        floor_blocks_beds.append({'floor': floor, 'blocks': blocks})

    c.close()
    db.close()
    return render_template("bed_assignment.html", floors=floor_blocks_beds, user=session['user'])


@app.route('/add-bed/<int:block_id>')
def add_bed(block_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Verify block belongs to current PG
    c.execute("SELECT * FROM blocks WHERE id=%s AND pg_id=%s", (block_id, pg_id))
    block = c.fetchone()
    if not block:
        flash("Block not found in this PG.", "danger")
        c.close()
        db.close()
        return redirect(url_for('bed_assignment'))

    # Add new bed
    c.execute("SELECT COUNT(*) AS cnt FROM beds WHERE block_id=%s", (block_id,))
    bed_count = c.fetchone()['cnt']
    bed_no = f"Bed {bed_count+1}"
    c.execute("INSERT INTO beds (block_id, bed_no) VALUES (%s, %s)", (block_id, bed_no))
    db.commit()
    c.close()
    db.close()

    flash("Bed added successfully!", "success")
    return redirect(url_for('bed_assignment'))
@app.route('/delete-bed/<int:bed_id>')
def delete_bed(bed_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    if not pg_id:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Verify bed exists and belongs to current PG
    c.execute("""
        SELECT b.id, b.status, blk.pg_id
        FROM beds b
        JOIN blocks blk ON b.block_id = blk.id
        WHERE b.id=%s AND blk.pg_id=%s
    """, (bed_id, pg_id))
    bed = c.fetchone()

    if not bed:
        flash("Bed not found in this PG.", "danger")
        c.close()
        db.close()
        return redirect(url_for('bed_assignment'))

    # Check if bed is booked
    if bed['status'] == 'Booked':
        flash("Bed is currently assigned and cannot be deleted!", "danger")
        c.close()
        db.close()
        return redirect(url_for('bed_assignment'))

    # Check if bed has booking history
    c.execute("SELECT COUNT(*) AS count FROM bed_history WHERE bed_id=%s", (bed_id,))
    history_count = c.fetchone()['count']
    if history_count > 0:
        flash("Cannot delete bed: it has booking history!", "danger")
        c.close()
        db.close()
        return redirect(url_for('bed_assignment'))

    # Safe to delete
    c.execute("DELETE FROM beds WHERE id=%s", (bed_id,))
    db.commit()
    c.close()
    db.close()

    flash("Bed deleted successfully!", "success")
    return redirect(url_for('bed_assignment'))

# ================================= New Admission ===========================================

@app.route('/admission', methods=['GET', 'POST'])
def new_admission():
    if 'user' not in session:
        return redirect(url_for('login'))

    if 'pg_id' not in session:
        flash("Please select a PG first.", "warning")
        return redirect(url_for('dashboard'))

    pg_id = session['pg_id']
    user = session['user']

    # Get PG Name
    db = connect_db()
    c = db.cursor(dictionary=True)
    c.execute("SELECT pg_name FROM pgs WHERE id=%s", (pg_id,))
    result = c.fetchone()
    pg_name = result['pg_name'] if result else "Your PG"
    c.close()
    db.close()

    if request.method == 'POST':
        data = {k: request.form.get(k) for k in [
            'full_name', 'aadhar_number', 'hometown_address', 'mobile_number',
            'age', 'guardian_name', 'guardian_mobile', 'company_college_name',
            'gender', 'email'
        ]}
        vehicle_owned = request.form.get("vehicle_owned") == "yes"
        vehicle_number = request.form.get("vehicle_number") if vehicle_owned else None

        db = connect_db()
        c = db.cursor()

        try:
            # Check if Aadhar or Mobile already exists for this PG
            c.execute("SELECT id, aadhar_number, mobile_number FROM resident WHERE pg_id=%s AND (aadhar_number=%s OR mobile_number=%s)", 
                    (pg_id, data['aadhar_number'], data['mobile_number']))
            existing = c.fetchone()

            if existing:
                errors = []
                if existing[1] == data['aadhar_number']:   # Check Aadhar
                    errors.append("Aadhar number")
                if existing[2] == data['mobile_number']:  # Check Mobile
                    errors.append("Mobile number")
                
                # Show combined error message
                flash(f"❌ Resident with the following already exists: {', '.join(errors)}!", "danger")

            else:
                sql = """
                INSERT INTO resident
                (full_name, aadhar_number, hometown_address, mobile_number, age,
                guardian_name, guardian_mobile, company_college_name, gender,
                email, vehicle_owned, vehicle_number, pg_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """
                values = (
                    data["full_name"], data["aadhar_number"], data["hometown_address"],
                    data["mobile_number"], int(data["age"]),
                    data["guardian_name"], data["guardian_mobile"], data["company_college_name"],
                    data["gender"], data["email"],
                    vehicle_owned, vehicle_number, pg_id
                )
                c.execute(sql, values)
                db.commit()

                # Send email (optional, keep as is)
                try:
                    subject = f"✅ Registration Complete at {pg_name}"
                    body = f"""
                <html>
                    <body style="font-family: Arial, sans-serif; color: #333; background-color: #f9f9f9; margin:0; padding:0;">
                        <div style="max-width: 650px; margin: 30px auto; padding: 20px; background-color: #ffffff; border: 1px solid #e0e0e0; border-radius: 10px; box-shadow: 0 0 10px rgba(0,0,0,0.05);">
                        <h2 style="color: #4CAF50; text-align: center; margin-bottom: 20px;">Registration Successful</h2>
                        <p>Dear <strong>{data['full_name']}</strong>,</p>
                        <p>Your registration at <strong>{pg_name}</strong> has been successfully completed.</p>
                        <!-- Resident Details Table -->
                        <table style="width: 100%; border-collapse: collapse; margin-top: 10px;">
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Full Name:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['full_name']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Aadhar Number:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['aadhar_number']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Mobile Number:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['mobile_number']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Guardian Name:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['guardian_name']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Guardian Mobile:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['guardian_mobile']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Company/College:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['company_college_name']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Gender:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['gender']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Email:</strong></td><td style="padding:8px; border:1px solid #ddd;">{data['email']}</td></tr>
                            <tr><td style="padding:8px; border:1px solid #ddd;"><strong>Vehicle Owned:</strong></td><td style="padding:8px; border:1px solid #ddd;">{"Yes" if vehicle_owned else "No"}</td></tr>
                            {f"<tr><td style='padding:8px; border:1px solid #ddd;'><strong>Vehicle Number:</strong></td><td style='padding:8px; border:1px solid #ddd;'>{vehicle_number}</td></tr>" if vehicle_owned else ""}
                        </table>
                        <div style="margin-top: 30px; padding: 15px; border-left: 4px solid #4CAF50; background-color: #f1f8f5;">
                            <strong>Note:</strong>
                            <ul style="margin-top: 10px; padding-left: 20px;">
                                <li>Keep your registration details safe for future reference.</li>
                                <li>Contact the PG management for any corrections in your details.</li>
                                <li>Ensure timely payments for rent and deposit as per PG rules.</li>
                            </ul>
                        </div>
                        <p style="margin-top: 30px;">Thank you for registering with us.</p>
                        <p style="margin-top: 10px;">Best Regards,<br><strong>{pg_name} Team</strong></p>
                        </div>
                    </body>
                </html>
                """
                    send_email(pg_id, data['email'], subject, body)
                except Exception as e:
                    print(f"❌ Failed to send registration email: {e}")

                flash("✅ New admission register successfully !", "success")

        finally:
            c.close()
            db.close()

    return render_template("new_admission.html", user=user)


# ============================= BED BOOKING =================================
@app.route('/booking')
def show_booking_bed():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    user = session['user']
    pg_id = session.get('pg_id')
    
    db = connect_db()
    c = db.cursor(dictionary=True)

    # Get floors for this PG
    c.execute("SELECT * FROM floors WHERE pg_id=%s ORDER BY floor_no", (pg_id,))
    floors = c.fetchall()

    layout = []
    for floor in floors:
        c.execute("SELECT * FROM blocks WHERE floor_id=%s AND pg_id=%s ORDER BY block_no", (floor['id'], pg_id))
        blocks = c.fetchall()
        for block in blocks:
            c.execute("SELECT * FROM beds WHERE block_id=%s", (block['id'],))
            beds = c.fetchall()
            for bed in beds:
                bed["color"] = get_bed_color(bed)
                # Add resident info if booked
                if bed["status"] == "Booked" and bed.get("resident_id"):
                    c.execute("SELECT full_name, mobile_number, aadhar_number FROM resident WHERE id=%s", (bed["resident_id"],))
                    res = c.fetchone()
                    if res:
                        bed["resident_name"] = res["full_name"]
                        bed["resident_mobile"] = res["mobile_number"]
                        bed["resident_aadhar"] = res["aadhar_number"]
                    else:
                        bed["resident_name"] = bed["resident_mobile"] = bed["resident_aadhar"] = ""
                else:
                    bed["resident_name"] = bed["resident_mobile"] = bed["resident_aadhar"] = ""
            block["beds"] = beds
        layout.append({"floor": floor, "blocks": blocks})

    c.close()
    db.close()
    return render_template("booking.html", layout=layout, user=user)



def get_bed_color(bed):
    if bed["status"] == "Available":
        return "green"
    
    if 'user' not in session:
        return "red"
    
    try:
        db = connect_db()
        c = db.cursor(dictionary=True)
        c.execute("SELECT rent_paid_date FROM resident WHERE id=%s", (bed['resident_id'],))
        res = c.fetchone()
        c.close(); db.close()
        
        if res and res["rent_paid_date"]:
            paid_date = res["rent_paid_date"]
            due_date = paid_date + timedelta(days=30)
            days_remaining = (due_date - date.today()).days
            if days_remaining < 0:
                return "pink"       # expired
            elif days_remaining <= 5:
                return "yellow"     # almost due
            else:
                return "red"        # within 30 days
        return "red"
    except:
        return "red"




# ===================================== Bed Booking ===========================================
# ========================== BOOK BED ==========================
@app.route('/book-bed/<int:bed_id>', methods=['GET', 'POST'])
def book_bed(bed_id):
    # ------------------- Check User Session -------------------
    user = session.get('user')
    pg = session.get('pg')
    pg_id = session.get('pg_id')

    if not user:
        return redirect(url_for('login'))
    if not pg or not pg_id:
        flash("❌ Please select a PG first.", "danger")
        return redirect(url_for('select_pg'))

    db = connect_db()
    c = db.cursor(dictionary=True)

    try:
        # ------------------- Fetch Bed Info -------------------
        c.execute("SELECT * FROM beds WHERE id=%s AND block_id IN (SELECT id FROM blocks WHERE pg_id=%s)", (bed_id, pg_id))
        bed = c.fetchone()

        # ------------------- Fetch Assigned Resident -------------------
        resident = None
        if bed and bed['resident_id']:
            c.execute("SELECT * FROM resident WHERE id=%s AND pg_id=%s", (bed['resident_id'], pg_id))
            resident = c.fetchone()

        # ------------------- Fetch Unassigned Residents -------------------
        c.execute("SELECT * FROM resident WHERE floor_no IS NULL AND pg_id=%s", (pg_id,))
        unassigned_residents = c.fetchall()

        # ------------------- Handle Booking -------------------
        if request.method == 'POST' and not resident:  # Only allow booking if bed is free
            resident_id = request.form['resident_id']
            deposit = float(request.form['deposit'])
            rent = float(request.form['rent'])
            today = date.today()
            valid_to = today + timedelta(days=30)

            # ------------------- Generate Invoice -------------------
            pg_name = pg['pg_name']
            pg_short = ''.join(word[0] for word in pg_name.split()).upper()[:4]
            c.execute("SELECT invoice_no FROM payments WHERE invoice_no LIKE %s ORDER BY id DESC LIMIT 1", (f"INV_{pg_short}_%",))
            last_invoice = c.fetchone()
            new_number = f"{int(last_invoice['invoice_no'].split('_')[-1]) + 1:03d}" if last_invoice else "001"
            invoice_no = f"INV_{pg_short}_{new_number}"

            # ------------------- Book the Bed -------------------
            c.execute("UPDATE beds SET status='Booked', resident_id=%s WHERE id=%s AND block_id IN (SELECT id FROM blocks WHERE pg_id=%s)",
                      (resident_id, bed_id, pg_id))

            # ------------------- Update Resident Info -------------------
            c.execute("""
                UPDATE resident SET
                    floor_no = (SELECT f.floor_no FROM floors f
                                JOIN blocks b ON b.floor_id = f.id
                                JOIN beds be ON be.block_id = b.id
                                WHERE be.id = %s),
                    block_no = (SELECT b.block_no FROM blocks b
                                JOIN beds be ON be.block_id = b.id
                                WHERE be.id = %s),
                    bed_no = (SELECT bed_no FROM beds WHERE id = %s),
                    security_deposit = %s,
                    monthly_rent = %s,
                    rent_paid_date = %s,
                    rent_due_status = 'Paid'
                WHERE id = %s AND pg_id=%s
            """, (bed_id, bed_id, bed_id, deposit, rent, today, resident_id, pg_id))

            # ------------------- Insert Payments -------------------
            # Insert Deposit Payment
            c.execute("""
                INSERT INTO payments (
                    pg_id,
                    resident_id,
                    bed_id,
                    amount,
                    payment_type,
                    payment_date,
                    valid_from,
                    valid_to,
                    status,
                    refunded,
                    invoice_no
                )
                VALUES (%s, %s, %s, %s, 'Deposit', %s, %s, %s, 'Paid', 'No', %s)
            """, (pg_id, resident_id, bed_id, deposit, today, today, valid_to, invoice_no))

            # Insert Rent Payment
            c.execute("""
                INSERT INTO payments (
                    pg_id,
                    resident_id,
                    bed_id,
                    amount,
                    payment_type,
                    payment_date,
                    valid_from,
                    valid_to,
                    status,
                    invoice_no
                )
                VALUES (%s, %s, %s, %s, 'Rent', %s, %s, %s, 'Paid', %s)
            """, (pg_id, resident_id, bed_id, rent, today, today, valid_to, invoice_no))

            rent_payment_id = c.lastrowid

            # ------------------- Bed History -------------------
            c.execute("""
    INSERT INTO bed_history (
        pg_id,
        bed_id,
        resident_id,
        action,
        action_date,
        payment_id,
        invoice_no
    )
    VALUES (%s, %s, %s, 'Booked', %s, %s, %s)
""", (pg_id, bed_id, resident_id, today, rent_payment_id, invoice_no))


            db.commit()

            # ------------------- Send Email -------------------
            c.execute("SELECT full_name, email, floor_no, block_no, bed_no FROM resident WHERE id=%s AND pg_id=%s", (resident_id, pg_id))
            resident = c.fetchone()

            if resident and resident.get('email'):
                email_subject = f"🏠 Bed Booking Confirmed at {pg_name}"
                email_body = f"""<html>
<body style="font-family: Arial, sans-serif; color: #333; background-color: #f9f9f9; margin:0; padding:0;">
<div style="max-width: 650px; margin: 30px auto; padding: 25px; background-color: #ffffff; border: 1px solid #e0e0e0; border-radius: 10px; box-shadow: 0 0 10px rgba(0,0,0,0.05);">
<h2 style="color: #4CAF50; text-align: center; margin-bottom: 20px;">Bed Booking Confirmation</h2>
<p>Dear <strong>{resident['full_name']}</strong>,</p>
<p>Your bed has been successfully booked at <strong>{pg_name}</strong>.</p>
<h3 style="color: #555; margin-top: 25px;">Booking Details:</h3>
<table style="width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px;">
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Floor:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">{resident['floor_no']}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Block:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">{resident['block_no']}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Bed No:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">{resident['bed_no']}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Invoice No:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">{invoice_no}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Deposit Paid:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">₹{deposit:.2f}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Rent Paid:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">₹{rent:.2f}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Valid From:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">{today.strftime('%d-%m-%Y')}</td></tr>
<tr><td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Valid To:</strong></td><td style="padding: 10px; border: 1px solid #ddd;">{valid_to.strftime('%d-%m-%Y')}</td></tr>
</table>
<h3 style="color: #555; margin-top: 25px;">📌 Terms & Conditions</h3>
<ul style="margin-top: 10px; padding-left: 20px; font-size: 14px; line-height: 1.6;">
<li>Once booked, bed cannot be changed. Payment is non-refundable.</li>
<li>Security deposit refundable only after proper notice & no dues.</li>
<li>Rent valid for 30 days from booking date.</li>
<li>Resident must follow PG rules and regulations.</li>
</ul>
<p style="margin-top: 25px;">Thank you for choosing <strong>{pg_name}</strong>!</p>
<p>Best Regards,<br><strong>{pg_name} Management Team</strong></p>
</div>
</body>
</html>
"""
                send_email(pg_id, resident['email'], email_subject, email_body)


            flash("✅ Bed assigned successfully and email sent!", "success")
            return redirect(url_for('generate_invoice', resident_id=resident_id, bed_id=bed_id))

    except Exception as e:
        db.rollback()
        flash(f"❌ Error: {str(e)}", "danger")

    finally:
        c.close()
        db.close()

    return render_template("book_bed.html", bed=bed, resident=resident, residents=unassigned_residents, user=user, pg=pg)


# ========================== RELEASE BED ==========================
@app.route('/release-bed/<int:bed_id>', methods=['POST'])
def release_bed(bed_id):
    # ------------------- Check User Session -------------------
    user = session.get('user')
    if not user:
        return redirect(url_for('login'))
    pg_id = session.get('pg_id')
    if not pg_id:
        flash("PG not selected.", "warning")
        return redirect(url_for('dashboard'))
    db = connect_db()
    c = db.cursor(dictionary=True)

    try:
        # ------------------- Get PG Info -------------------
        c.execute("SELECT pg_name FROM pgs WHERE user_id=%s", (user['id'],))
        pg_row = c.fetchone()
        pg_name = pg_row['pg_name'] if pg_row else "PG"

        # ------------------- Get Bed & Resident Info -------------------
        c.execute("""
            SELECT r.id AS resident_id, r.full_name, r.email,
                   b.bed_no, bl.block_no, f.floor_no
            FROM beds b
            JOIN resident r ON r.id = b.resident_id
            JOIN blocks bl ON bl.id = b.block_id
            JOIN floors f ON f.id = bl.floor_id
            WHERE b.id=%s
        """, (bed_id,))
        bed_info = c.fetchone()

        if not bed_info or not bed_info['resident_id']:
            flash("Bed is already available.", "info")
            return redirect(url_for('show_booking_bed'))

        resident_id = bed_info['resident_id']
        today = date.today()

        # ------------------- Get Latest Rent Payment -------------------
        c.execute("""
            SELECT valid_from, valid_to FROM payments
            WHERE resident_id=%s AND bed_id=%s AND payment_type='Rent'
            ORDER BY valid_to DESC LIMIT 1
        """, (resident_id, bed_id))
        rent_data = c.fetchone()
        rent_status = "Paid"
        if rent_data and rent_data['valid_to'] and rent_data['valid_to'] < today:
            rent_status = "Due"

        # ------------------- Log Bed History -------------------
        now = datetime.now()

        # Insert Released action with proper timestamp
        c.execute("""
            INSERT INTO bed_history (
                pg_id,
                bed_id,
                resident_id,
                action,
                action_date
            )
            VALUES (%s, %s, %s, 'Released', %s)
        """, (pg_id, bed_id, resident_id, now))

        # ------------------- Reset Bed -------------------
        c.execute("UPDATE beds SET status='Available', resident_id=NULL WHERE id=%s", (bed_id,))

        # ------------------- Reset Resident Details -------------------
        c.execute("""
            UPDATE resident SET
                floor_no=NULL, block_no=NULL, bed_no=NULL,
                rent_paid_date=NULL,
                rent_due_status=%s
            WHERE id=%s
        """, (rent_status, resident_id))

        # ------------------- Mark Deposit as Refunded -------------------
        c.execute("""
            UPDATE payments SET refunded='Yes'
            WHERE resident_id=%s AND bed_id=%s AND payment_type='Deposit'
        """, (resident_id, bed_id))

        db.commit()

        # ------------------- Send Release Email -------------------
        if bed_info.get('email'):
            valid_from = rent_data['valid_from'].strftime('%d-%m-%Y') if rent_data else "N/A"
            valid_to = rent_data['valid_to'].strftime('%d-%m-%Y') if rent_data else "N/A"

            email_subject = f"🏠 Bed Released Successfully - {bed_info['full_name']}"
            email_body = f"""
            <html>
            <body style="font-family: Arial, sans-serif; color: #333; background-color: #f9f9f9; margin:0; padding:0;">
                <div style="max-width: 650px; margin: 30px auto; padding: 25px; background-color: #ffffff; border: 1px solid #e0e0e0; border-radius: 10px; box-shadow: 0 0 10px rgba(0,0,0,0.05);">
                
                <!-- Header -->
                <h2 style="color: #4CAF50; text-align: center; margin-bottom: 20px;">Bed Release Confirmation</h2>
                
                <!-- Greeting -->
                <p>Dear <strong>{bed_info['full_name']}</strong>,</p>
                <p>Your bed at <strong>{pg_name}</strong> has been successfully released. Below are the details of your stay:</p>
                
                <!-- Stay Details Table -->
                <h3 style="color: #555; margin-top: 20px;">Stay Details:</h3>
                <table style="width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px;">
                    <tr>
                    <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Floor:</strong></td>
                    <td style="padding: 10px; border: 1px solid #ddd;">{bed_info['floor_no']}</td>
                    </tr>
                    <tr>
                    <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Block:</strong></td>
                    <td style="padding: 10px; border: 1px solid #ddd;">{bed_info['block_no']}</td>
                    </tr>
                    <tr>
                    <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Bed No:</strong></td>
                    <td style="padding: 10px; border: 1px solid #ddd;">{bed_info['bed_no']}</td>
                    </tr>
                    <tr>
                    <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Valid From:</strong></td>
                    <td style="padding: 10px; border: 1px solid #ddd;">{valid_from}</td>
                    </tr>
                    <tr>
                    <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Valid To:</strong></td>
                    <td style="padding: 10px; border: 1px solid #ddd;">{valid_to}</td>
                    </tr>
                </table>
                
                <!-- Important Notice -->
                <h3 style="color: #555; margin-top: 25px;">📌 Important Notice</h3>
                <ul style="margin-top: 10px; padding-left: 20px; font-size: 14px; line-height: 1.6;">
                    <li>Collect all personal belongings, documents, and valuables.</li>
                    <li>PG management is not responsible for items left behind after release.</li>
                    <li>Please provide feedback for our services if possible.</li>
                </ul>
                
                <!-- Footer -->
                <p style="margin-top: 25px;">Thank you for staying with us!</p>
                <p>Best Regards,<br><strong>{pg_name} Management Team</strong></p>
                
                </div>
            </body>
            </html>

            """
            send_email(pg_id, bed_info['email'], email_subject, email_body)


        flash("Bed released successfully !", "success")

    except Exception as e:
        db.rollback()
        flash(f"Error releasing bed: {str(e)}", "danger")

    finally:
        c.close()
        db.close()

    return redirect(url_for('show_booking_bed'))
# ========================== REPAY RENT ==========================
@app.route('/repay-rent/<int:bed_id>', methods=['GET', 'POST'])
def repay_rent(bed_id):
    # ------------------- Check User Session -------------------
    user = session.get('user')
    if not user:
        return redirect(url_for('login'))
    
    pg_id = session.get('pg_id')
    if not pg_id:
        flash("PG not selected.", "warning")
        return redirect(url_for('dashboard'))

    db = connect_db()
    c = db.cursor(dictionary=True)
    today = date.today()

    try:
        # ------------------- Get Resident & Bed Info -------------------
        c.execute("""
            SELECT r.id AS resident_id, r.full_name, r.email, r.monthly_rent,
                   b.bed_no, bl.block_no, f.floor_no
            FROM beds b
            JOIN resident r ON b.resident_id = r.id
            JOIN blocks bl ON bl.id = b.block_id
            JOIN floors f ON f.id = bl.floor_id
            WHERE b.id=%s
        """, (bed_id,))
        res = c.fetchone()

        if not res:
            flash("Bed is not booked yet.", "danger")
            return redirect(url_for('show_booking_bed'))

        resident_id = res['resident_id']
        last_rent = res['monthly_rent']

        # ------------------- Handle POST (Payment Submission) -------------------
        if request.method == 'POST':
            try:
                amount = float(request.form.get('amount', 0))
                if amount <= 0:
                    raise ValueError
            except ValueError:
                flash("Please enter a valid amount greater than zero.", "danger")
                return redirect(url_for('repay_rent', bed_id=bed_id))

            valid_from = today
            valid_to = today + timedelta(days=30)

            # ------------------- Get PG Info -------------------
            c.execute("SELECT pg_name FROM pgs WHERE user_id=%s", (user['id'],))
            pg_row = c.fetchone()
            pg_name = pg_row['pg_name'] if pg_row else "PG"
            pg_short = ''.join(word[0] for word in pg_name.split()).upper()[:4]

            # ------------------- Generate Unique Invoice -------------------
            c.execute("""
                SELECT invoice_no FROM payments
                WHERE invoice_no LIKE %s
                ORDER BY id DESC LIMIT 1
            """, (f"INV_{pg_short}_%",))
            last_invoice = c.fetchone()
            if last_invoice:
                try:
                    last_number = int(last_invoice['invoice_no'].split('_')[-1])
                    new_number = f"{last_number + 1:03d}"
                except:
                    new_number = "001"
            else:
                new_number = "001"

            invoice_no = f"INV_{pg_short}_{new_number}"

            c.execute("""
                INSERT INTO payments
                (pg_id, resident_id, bed_id, amount, payment_type, payment_date, valid_from, valid_to, status, invoice_no)
                VALUES (%s, %s, %s, %s, 'Rent', %s, %s, %s, 'Paid', %s)
            """, (pg_id, resident_id, bed_id, amount, today, valid_from, valid_to, invoice_no))

            payment_id = c.lastrowid

            # ------------------- Update Resident -------------------
            c.execute("""
                UPDATE resident
                SET rent_paid_date=%s, rent_due_status='Paid'
                WHERE id=%s
            """, (today, resident_id))

            # ------------------- Log Bed History -------------------
            c.execute("""
                INSERT INTO bed_history
                (pg_id, bed_id, resident_id, action, action_date, payment_id, invoice_no)
                VALUES (%s, %s, %s, 'Rent Repaid', %s, %s, %s)
            """, (pg_id, bed_id, resident_id, today, payment_id, invoice_no))


            db.commit()

            # ------------------- Send Confirmation Email -------------------
            if res.get('email'):
                email_subject = f"💰 Rent Payment Successful - {res['full_name']}"
                email_body = f"""
               <html>
                <body style="font-family: Arial, sans-serif; color: #333; background-color: #f9f9f9; margin: 0; padding: 0;">
                    <div style="max-width: 650px; margin: 30px auto; padding: 25px; background-color: #ffffff; border: 1px solid #e0e0e0; border-radius: 10px; box-shadow: 0 0 10px rgba(0,0,0,0.05);">
                    
                    <!-- Header -->
                    <h2 style="color: #4CAF50; text-align: center; margin-bottom: 20px;">Rent Payment Confirmation</h2>
                    
                    <!-- Greeting -->
                    <p>Dear <strong>{res['full_name']}</strong>,</p>
                    <p>We have successfully received your rent for the bed at <strong>{pg_name}</strong>.</p>
                    
                    <!-- Bed & Payment Details Table -->
                    <h3 style="color: #555; margin-top: 20px;">Bed & Payment Details:</h3>
                    <table style="width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 14px;">
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Floor:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{res['floor_no']}</td>
                        </tr>
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Block:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{res['block_no']}</td>
                        </tr>
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Bed No:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{res['bed_no']}</td>
                        </tr>
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Amount Paid:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">₹{amount:.2f}</td>
                        </tr>
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Invoice No:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{invoice_no}</td>
                        </tr>
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Validity From:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{valid_from.strftime('%d-%m-%Y')}</td>
                        </tr>
                        <tr>
                        <td style="padding: 10px; border: 1px solid #ddd; background-color: #f7f7f7;"><strong>Validity To:</strong></td>
                        <td style="padding: 10px; border: 1px solid #ddd;">{valid_to.strftime('%d-%m-%Y')}</td>
                        </tr>
                    </table>
                    
                    <!-- Notice -->
                    <p style="margin-top: 20px;">Your bed validity has been extended by 30 days. Please ensure timely payments to avoid dues.</p>
                    
                    <!-- Footer -->
                    <p>Thank you for staying with us!</p>
                    <p>Best Regards,<br><strong>{pg_name} Management Team</strong></p>
                    
                    </div>
                </body>
                </html>

                """
                send_email(pg_id, res['email'], email_subject, email_body)


            flash(f"Rent payment of ₹{amount} recorded successfully! Invoice: {invoice_no}", "success")
            return redirect(url_for('show_booking_bed'))

        # ------------------- GET: Render Repayment Form -------------------
        return render_template("repay_rent.html", bed_id=bed_id, last_rent=last_rent, user=user)

    except Exception as e:
        db.rollback()
        flash(f"Error processing rent repayment: {str(e)}", "danger")
        return redirect(url_for('show_booking_bed'))

    finally:
        c.close()
        db.close()


# ========================== RESIDENT LIST ==========================
@app.route('/residents', methods=['GET', 'POST'])
def residents():
    if 'user' not in session:
        return redirect(url_for('login'))

    user = session['user']
    pg_id = session.get('pg_id')   # Ensure PG filter

    name_filter = request.form.get('name', '')
    mobile_filter = request.form.get('mobile', '')

    db = connect_db()
    c = db.cursor(dictionary=True)

    sql = "SELECT * FROM resident WHERE pg_id=%s"
    values = [pg_id]

    if name_filter:
        sql += " AND full_name LIKE %s"
        values.append(f"%{name_filter}%")

    if mobile_filter:
        sql += " AND mobile_number LIKE %s"
        values.append(f"%{mobile_filter}%")

    c.execute(sql, values)
    residents = c.fetchall()

    c.close()
    db.close()

    return render_template("residents.html",
                           residents=residents,
                           name=name_filter,
                           mobile=mobile_filter,
                           user=user)

# ========================== SINGLE RESIDENT DETAILS ==========================
@app.route('/resident/<int:resident_id>')
def resident_details(resident_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')

    db = connect_db()
    c = db.cursor(dictionary=True)

    # Resident info (restrict by PG)
    c.execute("SELECT * FROM resident WHERE id=%s AND pg_id=%s", (resident_id, pg_id))
    resident = c.fetchone()

    if not resident:
        c.close()
        db.close()
        return "Resident not found", 404

    # Bed history + invoices
    c.execute("""
    SELECT bh.action, bh.action_time AS timestamp, 
           b.bed_no, bl.block_no, f.floor_no,
           p.invoice_no,
           MAX(p.valid_from) AS valid_from, 
           MAX(p.valid_to) AS valid_to,
           MAX(CASE WHEN p.payment_type = 'Deposit' THEN p.amount END) AS deposit_amount,
           MAX(CASE WHEN p.payment_type = 'Rent' THEN p.amount END) AS rent_amount,
           MAX(p.payment_date) AS payment_date
    FROM bed_history bh
    JOIN beds b ON bh.bed_id = b.id
    JOIN blocks bl ON b.block_id = bl.id
    JOIN floors f ON bl.floor_id = f.id
    LEFT JOIN payments p ON p.invoice_no = bh.invoice_no
    WHERE bh.resident_id = %s
    GROUP BY bh.id, bh.action, bh.action_time, b.bed_no, bl.block_no, f.floor_no, p.invoice_no
    ORDER BY bh.action_time DESC
""", (resident_id,))


    history = c.fetchall()

    c.close()
    db.close()

    return render_template("resident_details.html",
                           resident=resident,
                           history=history,
                           user=session['user'])


# ========================== INVOICE FROM BOOKING ==========================
@app.route("/invoice/booking/<int:booking_id>")
def invoice_from_booking(booking_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    pg_id = session.get('pg_id')
    db = connect_db()
    c = db.cursor(dictionary=True)

    try:
        # Fetch booking + resident + PG info
        c.execute("""
            SELECT r.*, b.valid_from, b.valid_to, b.security_deposit, b.monthly_rent,
                   pgs.pg_name, pgs.pg_address
            FROM bookings b
            JOIN resident r ON b.resident_id = r.id
            JOIN pgs ON b.pg_id = pgs.id
            WHERE b.id = %s AND b.pg_id = %s
        """, (booking_id, pg_id))

        data = c.fetchone()
        if not data:
            return "Booking not found", 404

        invoice_no = f"INV-{booking_id:05d}"
        invoice_date = datetime.now().strftime("%Y-%m-%d")

        invoice_data = {
            'invoice_no': invoice_no,
            'date': invoice_date,
            'pg_name': data["pg_name"],
            'pg_address': data["pg_address"],
            'deposit': data["security_deposit"],
            'rent': data["monthly_rent"],
            'valid_from': data["valid_from"],
            'valid_to': data["valid_to"]
        }

        return render_template("invoice.html", invoice=invoice_data, resident=data)

    finally:
        c.close()
        db.close()


# =============================================== Invoice View 
@app.route('/invoice/<invoice_no>')
def view_invoice(invoice_no):
    if 'user' not in session:
        return redirect(url_for('login'))

    user = session['user']
    pg_id = session.get('pg_id')

    db = connect_db()
    c = db.cursor(dictionary=True)

    try:
        # Fetch PG details
        c.execute("SELECT pg_name, pg_address FROM pgs WHERE id=%s", (pg_id,))
        pg = c.fetchone()
        if not pg:
            return "PG details not found", 404

        # Fetch payments + resident + bed/floor/block info
        # Removed filter on p.pg_id
        c.execute("""
            SELECT p.*, r.full_name, r.aadhar_number, r.mobile_number,
                   r.guardian_name, r.guardian_mobile,
                   r.hometown_address, r.company_college_name, r.gender,
                   r.email, r.vehicle_owned, r.vehicle_number,
                   b.bed_no, bl.block_no, f.floor_no,
                   bh.action_date AS booked_time, bh.action AS bed_action
            FROM payments p
            JOIN resident r ON p.resident_id = r.id
            JOIN beds b ON p.bed_id = b.id
            JOIN blocks bl ON b.block_id = bl.id
            JOIN floors f ON bl.floor_id = f.id
            LEFT JOIN bed_history bh ON p.invoice_no = bh.invoice_no
            WHERE p.invoice_no = %s
        """, (invoice_no,))

        payment_rows = c.fetchall()
        if not payment_rows:
            return "Invoice not found", 404

        first_row = payment_rows[0]
        resident = {
            "full_name": first_row["full_name"],
            "aadhar_number": first_row["aadhar_number"],
            "mobile_number": first_row["mobile_number"],
            "guardian_name": first_row["guardian_name"],
            "guardian_mobile": first_row["guardian_mobile"],
            "floor_no": first_row["floor_no"],
            "block_no": first_row["block_no"],
            "bed_no": first_row["bed_no"]
        }

        deposit = sum(row['amount'] for row in payment_rows if row['payment_type'] == 'Deposit')
        rent = sum(row['amount'] for row in payment_rows if row['payment_type'] == 'Rent')

        invoice_data = {
            "invoice_no": first_row["invoice_no"],
            "date": first_row["payment_date"].strftime("%Y-%m-%d") if first_row["payment_date"] else "",
            "valid_from": first_row["valid_from"].strftime("%Y-%m-%d") if first_row["valid_from"] else "",
            "valid_to": first_row["valid_to"].strftime("%Y-%m-%d") if first_row["valid_to"] else "",
        }

        return render_template(
            "invoice.html",
            pg_name=pg['pg_name'],
            pg_address=pg['pg_address'],
            invoice_no=invoice_data["invoice_no"],
            date=invoice_data["date"],
            valid_from=invoice_data["valid_from"],
            valid_to=invoice_data["valid_to"],
            resident=resident,
            deposit=deposit,
            rent=rent,
            user=user
        )

    finally:
        c.close()
        db.close()

# ========================== GENERATE INVOICE ==========================
@app.route('/invoice/<int:resident_id>/<int:bed_id>')
def generate_invoice(resident_id, bed_id):
    if 'user' not in session:
        return redirect(url_for('login'))

    user = session.get('user')  # PG owner info
    pg_id = session.get('pg_id')  # PG-specific ID

    db = connect_db()
    c = db.cursor(dictionary=True)

    try:
        # 1. Fetch resident info
        c.execute("SELECT * FROM resident WHERE id=%s AND pg_id=%s", (resident_id, pg_id))
        resident = c.fetchone()
        if not resident:
            flash("Resident not found.", "danger")
            return redirect(url_for('show_booking_bed'))

        # 2. Fetch bed info
        c.execute("SELECT * FROM beds WHERE id=%s", (bed_id,))
        bed = c.fetchone()
        if not bed:
            flash("Bed not found.", "danger")
            return redirect(url_for('show_booking_bed'))

        # 3. Fetch PG info from `pgs` table
        c.execute("SELECT pg_name, pg_address FROM pgs WHERE id=%s", (pg_id,))
        pg = c.fetchone()
        if not pg:
            flash("PG info not found.", "danger")
            return redirect(url_for('show_booking_bed'))

        # 4. Get latest payments (Deposit & Rent)
        c.execute("""
            SELECT * FROM payments 
            WHERE resident_id=%s AND bed_id=%s
            ORDER BY id DESC
            LIMIT 2
        """, (resident_id, bed_id))
        payments = c.fetchall()

        deposit = next((p['amount'] for p in payments if p['payment_type'] == 'Deposit'), 0.0)
        rent = next((p['amount'] for p in payments if p['payment_type'] == 'Rent'), 0.0)

        latest_payment = payments[0] if payments else None
        invoice_no = latest_payment['invoice_no'] if latest_payment else "N/A"
        valid_from = latest_payment['valid_from'].strftime('%d-%m-%Y') if latest_payment and latest_payment['valid_from'] else "N/A"
        valid_to = latest_payment['valid_to'].strftime('%d-%m-%Y') if latest_payment and latest_payment['valid_to'] else "N/A"
        payment_date = latest_payment['payment_date'].strftime('%d-%m-%Y') if latest_payment and latest_payment['payment_date'] else "N/A"

        invoice_data = {
            'invoice_no': invoice_no,
            'date': payment_date,
            'pg_name': pg['pg_name'],
            'pg_address': pg['pg_address'],
            'resident': resident,
            'deposit': deposit,
            'rent': rent,
            'valid_from': valid_from,
            'valid_to': valid_to,
        }

        return render_template('invoice.html', **invoice_data, user=user)

    except Exception as e:
        flash(f"Error generating invoice: {str(e)}", "danger")
        return redirect(url_for('show_booking_bed'))

    finally:
        c.close()
        db.close()

# ========================== LOGOUT ==========================
@app.route('/logout')
def logout():
    session.clear()  # remove all session data
    return redirect(url_for('login'))



def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception as e:
        print(f"Error getting local IP: {e}")
        return "127.0.0.1"

def open_browser(ip):
    try:
        webbrowser.open(f"http://{ip}:5000")
    except Exception as e:
        print(f"Could not open browser: {e}")

if __name__ == "__main__":
    init_db()  # Safe version
    host_ip = get_local_ip()
    print(f"Running Flask app on: http://{host_ip}:5000")
    Timer(1, open_browser, args=[host_ip]).start()
    app.run(host=host_ip, port=5000, debug=False)

# if __name__ == '__main__':
#     init_db()
#     app.run(debug=True)
