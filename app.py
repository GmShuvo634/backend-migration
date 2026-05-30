import os
import json
from utils.mock_data import (
    get_dashboard_stats_mock, get_clients_mock, get_operators_mock, 
    get_webfiles_mock, get_appointments_mock, get_payments_mock, get_history_mock
)
import uuid
import random
import traceback
import logging
import threading
import csv
import subprocess
import asyncio
import re
import sys
from datetime import datetime, timedelta
from flask import Flask, request, jsonify, render_template, send_from_directory, abort, flash, redirect, url_for, session, make_response, g, Response
from werkzeug.utils import secure_filename
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
from src.pdf_analyzer import PDFAnalyzer
from src.content_classifier import ContentClassifier
from src.data_extractor import DataExtractor
from src.data_transformer import DataTransformer
from src.image_extractor import ImageExtractor
from src.image_text_extractor import ImageTextExtractor
from src.pdf_table_extractor import extract_tables_from_pdf
from services.openrouter_service import OpenRouterService
from src.db.mongo_client import db as mongo_db
from bson.objectid import ObjectId
import requests
import time
import cloudinary
import cloudinary.uploader
from fake_useragent import UserAgent

# Load environment variables 
load_dotenv()

# ── Role constants ────────────────────────────────────────────────────────────
ROLE_ADMIN    = 1
ROLE_OPERATOR = 2
ROLE_CLIENT   = 3
ROLE_NAMES    = {1: 'Admin', 2: 'Operator', 3: 'Client'}

# ── Cloudinary configuration ──────────────────────────────────────────────────
cloudinary.config(
    cloud_name = os.getenv('CLOUDINARY_CLOUD_NAME'),
    api_key    = os.getenv('CLOUDINARY_API_KEY'),
    api_secret = os.getenv('CLOUDINARY_API_SECRET'),
    secure     = True
)

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder='pages', static_folder='static')
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['OUTPUT_FOLDER'] = 'data'
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB
app.secret_key = os.environ.get('SECRET_KEY', 'dev_key_for_flask_sessions')

# Global database collections
users_col = mongo_db.db['users']

# OTP Configuration
ADMIN_PHONE = "8115323063"
OTP_API_URL = "https://bulkblaster-global-otp-290441563653.asia-south1.run.app/send-otp"
OTP_API_KEY = os.getenv('OTP_API_KEY', '')

# Language support
SUPPORTED_LANGUAGES = ['en', 'de']
DEFAULT_LANGUAGE = 'en'
LANGUAGE_COOKIE_NAME = 'preferred_language'

def load_translations(lang):
    try:
        with open(os.path.join('translations', f'{lang}.json'), 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        logging.error(f"Error loading translations for {lang}: {str(e)}")
        return {}

def get_translation(key, lang=None):
    if lang is None:
        lang = request.cookies.get(LANGUAGE_COOKIE_NAME, DEFAULT_LANGUAGE)
    translations = load_translations(lang)
    return translations.get(key, key)

# Make translations available in templates
app.jinja_env.globals.update(get_translation=get_translation)

@app.before_request
def before_request():
    if request.endpoint != 'static' and not request.path.startswith('/api/'):
        lang = request.args.get('lang')
        if lang in SUPPORTED_LANGUAGES:
            response = make_response(redirect(request.referrer or url_for('index')))
            response.set_cookie(LANGUAGE_COOKIE_NAME, lang, max_age=31536000)  # 1 year
            return response
            
        if not request.cookies.get(LANGUAGE_COOKIE_NAME):
            response = make_response(redirect(request.url))
            response.set_cookie(LANGUAGE_COOKIE_NAME, DEFAULT_LANGUAGE, max_age=31536000)
            return response

    # Load current user if logged in
    if 'logged_in' in session:
        users_collection = mongo_db.db['users']
        user = None
        
        if 'user_id' in session:
            if session['user_id'] == 'admin':
                # Load hardcoded admin user
                user = {
                    '_id': 'admin',
                    'name': 'Admin',
                    'email': USERNAME,
                    'role': ROLE_ADMIN,
                    'profile_pic': '/static/assets/images/default-profile.png',
                    'intro_tour_status': session.get('admin_intro_tour_status', {
                        'analysis': 0,
                        'history': 0,
                        'historyView': 0
                    })
                }
                logger.info(f"Admin user loaded with intro_tour_status={user['intro_tour_status']}")
            else:
                try:
                    # Load user from MongoDB
                    from bson.objectid import ObjectId
                    user_id = ObjectId(session['user_id'])
                    user = users_collection.find_one({'_id': user_id})
                    
                    if user:
                        user['_id'] = str(user['_id'])  # Convert ObjectId to string
                        # Set default value for intro_tour_status if not present (for existing users)
                        if 'intro_tour_status' not in user:
                            logger.info(f"Setting default intro_tour_status for user {user['_id']}")
                            user['intro_tour_status'] = {
                                'analysis': 0,
                                'history': 0,
                                'historyView': 0
                            }
                            # Update the database with the default value and remove old field
                            users_collection.update_one(
                                {'_id': user_id},
                                {
                                    '$set': {'intro_tour_status': user['intro_tour_status']},
                                    '$unset': {'show_intro_tour': ""}
                                }
                            )
                        # If old field exists, remove it
                        elif 'show_intro_tour' in user:
                            users_collection.update_one(
                                {'_id': user_id},
                                {'$unset': {'show_intro_tour': ""}}
                            )
                        logger.debug(f"User {user['_id']} loaded with intro_tour_status={user['intro_tour_status']}")
                except Exception as e:
                    logger.error(f"Error loading user: {str(e)}")
                    user = None
        
        if user:
            if 'profile_pic' not in user or not user['profile_pic']:
                user['profile_pic'] = '/static/assets/images/default-profile.png'
            elif not user['profile_pic'].startswith('/static/'):
                # Handle legacy or relative paths
                user['profile_pic'] = f"/static/profile_pics/{os.path.basename(user['profile_pic'])}"
            
            g.user = user
            
            # Make user data available to JavaScript via a template variable
            # Include only the essentials for the intro tour functionality
            app.jinja_env.globals['current_user_json'] = json.dumps({
                '_id': user['_id'],
                'intro_tour_status': user['intro_tour_status'],
                'name': user.get('name', 'User'),
                'email': user.get('email', '')
            })
            
            # Add debug log to verify the current_user_json content
            logger.debug(f"Set current_user_json to: {app.jinja_env.globals['current_user_json']}")
        else:
            # Clear any existing user data in globals
            if 'current_user_json' in app.jinja_env.globals:
                del app.jinja_env.globals['current_user_json']

ANALYSIS_RESULTS = {}

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs('static', exist_ok=True)
os.makedirs('static/images', exist_ok=True)

ALLOWED_EXTENSIONS = {'pdf'}

USERNAME = "admin@gmail.com"
PASSWORD = generate_password_hash("admin")  # Store hashed password

def validate_password(password):
    """Validate password meets complexity requirements"""
    if len(password) < 8 or len(password) > 12:
        return False, "Password must be 8-12 characters long"
    if not any(c.isupper() for c in password):
        return False, "Password must contain at least one uppercase letter"
    if not any(c.islower() for c in password):
        return False, "Password must contain at least one lowercase letter"
    if not any(c.isdigit() for c in password):
        return False, "Password must contain at least one number"
    if not any(c in '!@#$%^&*()_+-=[]{}|;:,.<>?~' for c in password):
        return False, "Password must contain at least one special character"
    return True, ""

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

tesseract_installed = False
try:
    import pytesseract
    # Use the TESSERACT_CMD environment variable instead of hardcoded path
    pytesseract.pytesseract.tesseract_cmd = os.getenv('TESSERACT_CMD')
    pytesseract.get_tesseract_version()
    tesseract_installed = True
    logger.info("Tesseract OCR is installed and available")
except Exception as e:
    logger.warning(f"Tesseract OCR is not available: {str(e)}")
    logger.info("Text extraction from images will be limited")

# Initialize OpenRouter service
openrouter_service = OpenRouterService()

import verify_bd_proxies




@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        # Handle regular email/password login as fallback
        email = request.form.get('email')
        password = request.form.get('password')
        
        if email and password:
            # First check hardcoded admin credentials
            if email == USERNAME:
                if password == "admin" or check_password_hash(PASSWORD, password):
                    session['logged_in'] = True
                    session['user_id'] = 'admin'
                    session['role'] = ROLE_ADMIN
                    return redirect(url_for('index'))

            users_collection = mongo_db.db['users']
            user = users_collection.find_one({'email': email})

            if user and check_password_hash(user['password'], password):
                if user.get('status', 'Inactive') != 'Active':
                    flash('Your account is inactive. Please contact the administrator.', 'error')
                    return redirect(url_for('login'))

                session['logged_in'] = True
                session['user_id'] = str(user['_id'])
                session['role'] = user.get('role')
                return redirect(url_for('index'))
            else:
                flash('Invalid credentials, please try again.', 'error')
    
    return render_template('login.html')

@app.route('/api/send-otp', methods=['POST'])
def send_otp():
    try:
        data = request.json
        phone = data.get('phone')
        dial_code = data.get('dialCode', '91')
        
        if not phone:
            return jsonify({'success': False, 'message': 'Phone number is required'}), 400
            
        # Generate random 6-digit OTP
        import random
        otp = str(random.randint(100000, 999999))
        
        # Store OTP in session for verification (in a real app, use Redis or DB with TTL)
        session['pending_otp'] = otp
        session['pending_phone'] = phone
        session['pending_dial_code'] = dial_code
        session['otp_expiry'] = (datetime.utcnow() + timedelta(minutes=5)).timestamp()
        
        # Prepare payload for bulkblaster API
        payload = {
            "apiKey": OTP_API_KEY,
            "phone": phone,
            "dialCode": dial_code,
            "otp": otp
        }
        
        masked_payload = payload.copy()
        if masked_payload["apiKey"]:
            masked_payload["apiKey"] = masked_payload["apiKey"][:4] + "*" * (len(masked_payload["apiKey"]) - 4)
            
        logger.info(f"Sending OTP to API. Payload: {masked_payload}")
        
        logger.info(f"Sending OTP {otp} to {dial_code}{phone}")
        
        response = requests.post(OTP_API_URL, json=payload, timeout=10)
        
        if response.status_code == 200:
            return jsonify({'success': True, 'message': 'OTP sent successfully'})
        else:
            logger.error(f"OTP API failed: {response.text}")
            return jsonify({'success': False, 'message': 'Failed to send OTP'}), 500
            
    except Exception as e:
        logger.error(f"Error sending OTP: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/signup-send-otp', methods=['POST'])
def signup_send_otp():
    try:
        data = request.json
        name = data.get('name')
        business_name = data.get('businessName')
        phone = data.get('phone')
        email = data.get('email')
        center = data.get('center')
        dial_code = data.get('dialCode', '880')
        
        if not all([name, business_name, phone, email, center]):
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
            
        users_collection = mongo_db.db['users']
        
        # Check if email exists
        if users_collection.find_one({'email': email}):
            return jsonify({'success': False, 'message': 'Email already in use'}), 400
            
        # Check if phone exists
        if users_collection.find_one({'phone': phone}):
            return jsonify({'success': False, 'message': 'Phone number already in use'}), 400
            
        # Generate random 6-digit OTP
        import random
        otp = str(random.randint(100000, 999999))
        
        # Store OTP and details in session
        session['signup_otp'] = otp
        session['signup_phone'] = phone
        session['signup_email'] = email
        session['signup_otp_expiry'] = (datetime.utcnow() + timedelta(minutes=5)).timestamp()
        
        # Prepare payload for bulkblaster API
        payload = {
            "apiKey": OTP_API_KEY,
            "phone": phone,
            "dialCode": dial_code,
            "otp": otp
        }
        
        logger.info(f"Sending Signup OTP {otp} to {dial_code}{phone}")
        response = requests.post(OTP_API_URL, json=payload, timeout=10)
        
        if response.status_code == 200:
            return jsonify({'success': True, 'message': 'OTP sent successfully'})
        else:
            logger.error(f"Signup OTP API failed: {response.text}")
            return jsonify({'success': False, 'message': 'Failed to send OTP'}), 500
            
    except Exception as e:
        logger.error(f"Error sending signup OTP: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/signup', methods=['POST'])
def signup():
    try:
        name = request.form.get('name')
        business_name = request.form.get('business_name')
        email = request.form.get('email')
        phone = request.form.get('phone')
        center = request.form.get('center')
        otp = request.form.get('otp')
        business_doc = request.files.get('business_doc')
        business_selfi = request.files.get('business_selfi')
        
        if not all([name, business_name, email, phone, center, otp]):
            return jsonify({'success': False, 'message': 'Please fill all required fields and enter OTP'}), 400
            
        # Verify OTP
        stored_otp = session.get('signup_otp')
        stored_phone = session.get('signup_phone')
        expiry = session.get('signup_otp_expiry')
        
        if not stored_otp or not stored_phone or not expiry:
            return jsonify({'success': False, 'message': 'Session expired. Please resend OTP.'}), 400
            
        if datetime.utcnow().timestamp() > expiry:
            return jsonify({'success': False, 'message': 'OTP expired.'}), 400
            
        if str(otp) != str(stored_otp) or str(phone) != str(stored_phone):
            return jsonify({'success': False, 'message': 'Invalid OTP.'}), 400
            
        # Default role for public signup is Client
        role_id = ROLE_CLIENT
        
        users_collection = mongo_db.db['users']
        
        # Double check if email exists
        if users_collection.find_one({'email': email}):
             return jsonify({'success': False, 'message': 'Email already in use'}), 400
             
        # Upload business files to Cloudinary
        business_doc_url = None
        if business_doc and business_doc.filename:
            business_doc_url = upload_to_cloudinary(business_doc, folder='IVAC-BD/business_docs', resource_type='auto')
            if not business_doc_url:
                filename = secure_filename(business_doc.filename)
                upload_dir = os.path.join('static', 'business_docs')
                os.makedirs(upload_dir, exist_ok=True)
                business_doc.save(os.path.join(upload_dir, filename))
                business_doc_url = f"/static/business_docs/{filename}"

        business_selfi_url = None
        if business_selfi and business_selfi.filename:
            business_selfi_url = upload_to_cloudinary(business_selfi, folder='IVAC-BD/business_selfis', resource_type='image')
            if not business_selfi_url:
                filename = secure_filename(business_selfi.filename)
                upload_dir = os.path.join('static', 'business_selfis')
                os.makedirs(upload_dir, exist_ok=True)
                business_selfi.save(os.path.join(upload_dir, filename))
                business_selfi_url = f"/static/business_selfis/{filename}"
        
        user_data = {
            'name': name,
            'business_name': business_name,
            'email': email,
            'phone': phone,
            'center': center,
            'password': generate_password_hash(str(random.randint(10000000, 99999999))), # Field removed from UI
            'role': role_id,
            'status': 'Pending',
            'business_doc': business_doc_url,
            'business_selfi': business_selfi_url,
            'created_by': None,
            'created_by_name': 'Self Signup',
            'created_at': datetime.utcnow(),
            'intro_tour_status': {'analysis': 0, 'history': 0, 'historyView': 0}
        }
        
        result = users_collection.insert_one(user_data)
        if result.inserted_id:
            session.pop('signup_otp', None)
            session.pop('signup_otp_expiry', None)
            
            # Do NOT auto-login self-signup clients
            # Admin needs to approve first
            return jsonify({'success': True, 'message': 'Signup successful! Your account is under review. Please wait for admin approval before you can login.', 'redirect': url_for('login')})
        else:
            return jsonify({'success': False, 'message': 'Signup failed during database insertion.'}), 500
            
    except Exception as e:
        logger.error(f"Error in signup: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/verify-otp', methods=['POST'])
def verify_otp():
    try:
        data = request.json
        phone = data.get('phone')
        otp = data.get('otp')
        
        if not phone or not otp:
            return jsonify({'success': False, 'message': 'Phone and OTP are required'}), 400
            
        # Verify OTP
        stored_otp = session.get('pending_otp')
        stored_phone = session.get('pending_phone')
        expiry = session.get('otp_expiry')
        
        if not stored_otp or not stored_phone or not expiry:
            return jsonify({'success': False, 'message': 'Session expired. Please resend OTP.'}), 400
            
        if datetime.utcnow().timestamp() > expiry:
            return jsonify({'success': False, 'message': 'OTP expired.'}), 400
            
        if str(otp) != str(stored_otp) or str(phone) != str(stored_phone):
            return jsonify({'success': False, 'message': 'Invalid OTP.'}), 400
            
        # Clear sensitive data from session
        session.pop('pending_otp', None)
        session.pop('otp_expiry', None)
        
        # Authenticate user
        users_collection = mongo_db.db['users']
        user = None
        if phone == ADMIN_PHONE:
            user = users_collection.find_one({'phone': phone})
            if not user:
                session['logged_in'] = True
                session['user_id'] = 'admin'
                session['role'] = ROLE_ADMIN
                return jsonify({'success': True, 'redirect': url_for('index')})
        else:
            user = users_collection.find_one({'phone': phone})
            
        if not user:
            # Check if phone exists without dial code prefix if it was stored that way
            # Some users might store "8115323064" instead of "918115323064"
            user = users_collection.find_one({'phone': phone.lstrip('0')})

        if user:
            if user.get('status', 'Inactive') != 'Active':
                if user.get('created_by_name') == 'Self Signup' and not user.get('created_by'):
                    return jsonify({'success': False, 'message': 'Your account is under review. Please wait for admin approval to login.'}), 403
                return jsonify({'success': False, 'message': 'Your account is inactive. Please contact support.'}), 403
                
            session['logged_in'] = True
            session['user_id'] = str(user['_id'])
            session['role'] = user.get('role')
            return jsonify({'success': True, 'redirect': url_for('index')})
        else:
            return jsonify({'success': False, 'message': 'User not found with this phone number.'}), 404
            
    except Exception as e:
        logger.error(f"Error verifying OTP: {str(e)}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/logout')
def logout():
    session.pop('logged_in', None)
    return redirect(url_for('login'))

from functools import wraps
from flask import session, redirect, url_for, flash
from bson import ObjectId
from pymongo import DESCENDING
from src.db.mongo_client import db as mongo_db  # Adjust according to your app structure

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'logged_in' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_only(f):
    """Restrict route to Admin (role=1) only."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        user_id = session['user_id']
        if user_id == 'admin':
            return f(*args, **kwargs)
        user = mongo_db.db['users'].find_one({'_id': ObjectId(user_id)})
        if not user or user.get('role') != ROLE_ADMIN:
            flash('Access denied. Admins only.', 'error')
            return redirect(request.referrer or url_for('index'))
        return f(*args, **kwargs)
    return decorated_function


def admin_or_operator_only(f):
    """Restrict route to Admin (role=1) or Operator (role=2)."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        user_id = session['user_id']
        if user_id == 'admin':
            return f(*args, **kwargs)
        user = mongo_db.db['users'].find_one({'_id': ObjectId(user_id)})
        if not user or user.get('role') not in (ROLE_ADMIN, ROLE_OPERATOR):
            flash('Access denied.', 'error')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function


from utils import proxy_manager

@app.route('/api/run-proxy-check', methods=['POST'])
@login_required
def run_proxy_check():
    try:
        results = []
        # Get shuffled working proxies
        proxies = proxy_manager.get_shuffled_proxies()
        
        if not proxies:
            return jsonify({'success': False, 'error': 'No working proxies found in tested_proxies.txt'}), 404

        # Test each proxy
        for proxy in proxies:
            try:
                # We reuse the logic from verify_bd_proxies but for the single purpose of this check
                # Note: verify_bd_proxies.verify_proxy does a request to the target URL
                p, working, status = verify_bd_proxies.verify_proxy(proxy)
                
                msg = f"Proxy {proxy['host']}:{proxy['port']} - {'Success' if working else 'Failed'} (Status: {status})"
                logger.info(msg)
                
                results.append({
                    'host': proxy['host'],
                    'port': proxy['port'],
                    'label': proxy['label'],
                    'working': working,
                    'status': str(status),
                    'message': msg
                })
                
                # If the user just wants to see *if* they can open it, we verify all of them 
                # or until we find one? The request said "use those port in shuffling manner... to open the website"
                # and "log all activity". Iterating through all shuffled proxies seems to match "shuffling manner" + "log all".
                
            except Exception as e:
                 results.append({
                    'host': proxy['host'],
                    'port': proxy['port'],
                    'label': proxy['label'],
                    'working': False,
                    'status': 'Error',
                    'message': f"Proxy {proxy['host']}:{proxy['port']} - Error: {str(e)}"
                })
        
        return jsonify({
            'success': True,
            'results': results
        })
    except Exception as e:
        logger.error(f"Proxy check failed: {str(e)}")
        return jsonify({'error': str(e)}), 500


def upload_to_cloudinary(file_obj, folder='IVAC-BD', resource_type='auto'):
    """Upload a file-like object to Cloudinary and return the secure URL."""
    try:
        result = cloudinary.uploader.upload(
            file_obj,
            folder=folder,
            resource_type=resource_type
        )
        return result.get('secure_url')
    except Exception as e:
        logger.error(f'Cloudinary upload failed: {e}')
        return None

def get_dashboard_stats():
    now = datetime.utcnow()
    week_ago = now - timedelta(days=7)
    two_weeks_ago = now - timedelta(days=14)
    
    # Current week stats
    current_stats = mongo_db.analysis_results.aggregate([
        {'$match': {'timestamp': {'$gte': week_ago}}},
        {'$group': {
            '_id': None,
            'total_pdfs': {'$sum': 1},
            'pages_processed': {'$sum': '$structure.total_pages'},
            'images_extracted': {'$sum': {'$size': '$images'}}
        }}
    ]).next()

    # Previous week stats for comparison
    previous_stats = mongo_db.analysis_results.aggregate([
        {'$match': {
            'timestamp': {
                '$gte': two_weeks_ago,
                '$lt': week_ago
            }
        }},
        {'$group': {
            '_id': None,
            'total_pdfs': {'$sum': 1},
            'pages_processed': {'$sum': '$structure.total_pages'},
            'images_extracted': {'$sum': {'$size': '$images'}}
        }}
    ]).next()

    return {
        'current': current_stats,
        'previous': previous_stats
    }

def calculate_growth(current, previous):
    if not previous:
        return 0
    return int(((current - previous) / previous) * 100)

@app.route('/')
@login_required
def index():
    try:
        current_uid = session.get('user_id')
        
        # --- DEVELOPMENT MODE MOCK ---
        if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
            if current_uid == 'admin':
                viewer_role = ROLE_ADMIN
            else:
                cu = g.get('user') if g and hasattr(g, 'get') else None
                viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT
            
            stats = get_dashboard_stats_mock(viewer_role)
            recent_clients = get_clients_mock(5) if viewer_role != ROLE_CLIENT else []
            recent_files = get_webfiles_mock(5)

            return render_template('index.html',
                                   stats=stats,
                                   recent_clients=recent_clients,
                                   recent_files=recent_files,
                                   active_page='dashboard',
                                   title='Dashboard',
                                   user=g.get('user'))
        # -----------------------------

        users_col = mongo_db.db['users']
        webfiles_col = mongo_db.db['webfiles']
        appointments_col = mongo_db.db['appointments']
        current_uid = session.get('user_id')
        now = datetime.utcnow()
        week_ago = now - timedelta(days=7)

        # Role scope
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
        else:
            cu = users_col.find_one({'_id': ObjectId(current_uid)}) if current_uid else None
            viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT

        # Stats
        if viewer_role == ROLE_ADMIN:
            total_clients = users_col.count_documents({'role': ROLE_CLIENT})
            new_clients_week = users_col.count_documents({'role': ROLE_CLIENT, 'created_at': {'$gte': week_ago}})
            total_operators = users_col.count_documents({'role': ROLE_OPERATOR})
            active_operators = users_col.count_documents({'role': ROLE_OPERATOR, 'status': 'Active'})
            total_files = webfiles_col.count_documents({})
            new_files_week = webfiles_col.count_documents({'uploaded_at': {'$gte': week_ago}})
            total_appointments = appointments_col.count_documents({})
            pending_appointments = appointments_col.count_documents({'status': 'Pending'})
            recent_clients = list(users_col.find({'role': ROLE_CLIENT}).sort('created_at', -1).limit(5))
        elif viewer_role == ROLE_OPERATOR:
            managed_clients = list(users_col.find({'role': ROLE_CLIENT, 'created_by': current_uid}, {'_id': 1}))
            managed_client_ids = [str(c['_id']) for c in managed_clients]
            
            total_clients = len(managed_client_ids)
            new_clients_week = users_col.count_documents({'role': ROLE_CLIENT, 'created_by': current_uid, 'created_at': {'$gte': week_ago}})
            total_operators = 0
            active_operators = 0
            
            # Count files belonging to managed clients or uploaded by the operator
            webfile_query = {'$or': [{'client_id': {'$in': managed_client_ids}}, {'uploaded_by': current_uid}]}
            total_files = webfiles_col.count_documents(webfile_query)
            new_files_week = webfiles_col.count_documents({'$and': [webfile_query, {'uploaded_at': {'$gte': week_ago}}]})
            
            total_appointments = appointments_col.count_documents({'client_id': {'$in': managed_client_ids}})
            pending_appointments = appointments_col.count_documents({'client_id': {'$in': managed_client_ids}, 'status': 'Pending'})
            recent_clients = list(users_col.find({'role': ROLE_CLIENT, 'created_by': current_uid}).sort('created_at', -1).limit(5))
        else:
            # Client: minimal dashboard
            total_clients = 0
            new_clients_week = 0
            total_operators = 0
            active_operators = 0
            total_files = webfiles_col.count_documents({'client_id': current_uid})
            new_files_week = 0
            appt = appointments_col.find_one({'client_id': current_uid})
            total_appointments = 1 if appt else 0
            pending_appointments = 1 if appt and appt.get('status') == 'Pending' else 0
            recent_clients = []

        # Stringify IDs for recent clients
        for c in recent_clients:
            c['_id'] = str(c['_id'])

        # Recent webfiles (last 5)
        if viewer_role == ROLE_ADMIN:
            recent_files = list(webfiles_col.find().sort('uploaded_at', -1).limit(5))
        elif viewer_role == ROLE_OPERATOR:
            managed_clients = list(users_col.find({'role': ROLE_CLIENT, 'created_by': current_uid}, {'_id': 1}))
            managed_client_ids = [str(c['_id']) for c in managed_clients]
            webfile_query = {'$or': [{'client_id': {'$in': managed_client_ids}}, {'uploaded_by': current_uid}]}
            recent_files = list(webfiles_col.find(webfile_query).sort('uploaded_at', -1).limit(5))
        else:
            recent_files = list(webfiles_col.find({'client_id': current_uid}).sort('uploaded_at', -1).limit(5))
        for f in recent_files:
            f['_id'] = str(f['_id'])

        stats = {
            'total_clients': total_clients,
            'new_clients_week': new_clients_week,
            'total_operators': total_operators,
            'active_operators': active_operators,
            'total_files': total_files,
            'new_files_week': new_files_week,
            'total_appointments': total_appointments,
            'pending_appointments': pending_appointments,
        }

        return render_template('index.html',
                               stats=stats,
                               recent_clients=recent_clients,
                               recent_files=recent_files,
                               active_page='dashboard',
                               title='Dashboard',
                               user=g.get('user'))

    except Exception as e:
        logger.error(f"Error getting dashboard stats: {str(e)}")
        logger.error(traceback.format_exc())
        return render_template('index.html',
                               stats={'total_clients': 0, 'new_clients_week': 0,
                                      'total_operators': 0, 'active_operators': 0,
                                      'total_files': 0, 'new_files_week': 0,
                                      'total_appointments': 0, 'pending_appointments': 0},
                               recent_clients=[],
                               recent_files=[],
                               active_page='dashboard',
                               title='Dashboard',
                               user=g.get('user'))



@app.route('/change_language')
def change_language():
    language = request.args.get('lang')
    if language in ['en', 'de']:
        response = make_response(redirect(request.referrer or url_for('index')))
        response.set_cookie('preferred_language', language)
        return response
    return redirect(request.referrer or url_for('index'))

@app.route('/analysis')
@login_required
def analysis():
    return render_template('analysis.html', active_page='analysis', title='PDF Analysis', user=g.get('user'))

@app.route('/api/analyze-pdf', methods=['POST'])
@login_required
def analyze_pdf():
    try:
        # Add file size check before processing
        if 'pdf_file' not in request.files:
            return jsonify({'error': 'No file part'}), 400
        
        file = request.files['pdf_file']
        
        if file.filename == '':
            return jsonify({'error': 'No selected file'}), 400
        
        if not file.filename.lower().endswith('.pdf'):
            return jsonify({'error': 'File must be a PDF'}), 400
        
        # Check file size before saving (limit to 90MB to be safe)
        file.seek(0, os.SEEK_END)
        file_size = file.tell()
        file.seek(0)  # Reset file pointer
        
        if file_size > 90 * 1024 * 1024:  # 90MB
            return jsonify({'error': 'File size exceeds the maximum limit (90MB)'}), 413
        
        unique_id = str(uuid.uuid4())
        logger.info(f"Starting analysis with ID: {unique_id}")
        
        upload_dir = os.path.join(app.config['UPLOAD_FOLDER'])
        os.makedirs(upload_dir, exist_ok=True)
        
        # Get original filename and extension
        original_filename = secure_filename(file.filename)
        file_extension = os.path.splitext(original_filename)[1]
        
        # Create new filename using MongoDB ID
        new_filename = f"{unique_id}{file_extension}"
        temp_file_path = os.path.join(upload_dir, new_filename)
        
        # Save file in chunks to avoid memory issues
        try:
            with open(temp_file_path, 'wb') as f:
                chunk_size = 4096  # 4KB chunks
                while True:
                    chunk = file.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
        except Exception as e:
            logger.error(f"Error saving file: {str(e)}")
            return jsonify({'error': f'Failed to save file: {str(e)}'}), 500
        
        if not os.path.exists(temp_file_path):
            raise Exception(f"Failed to save temporary file at {temp_file_path}")
            
        logger.info(f"Processing PDF: {original_filename} (ID: {unique_id})")
        
        progress_data = {
            'status': 'processing',
            'current_step': 'Initializing',
            'total_steps': 5,
            'current_step_number': 0,
            'image_progress': {'processed': 0, 'total': 0}
        }
        ANALYSIS_RESULTS[f"{unique_id}_progress"] = progress_data
        
        response = jsonify({
            'success': True,
            'message': 'Processing started',
            'process_id': unique_id
        })
        response.headers['X-Process-ID'] = unique_id
        
        def process_pdf():
            analysis_dir = None
            try:
                progress_data['current_step'] = 'Extracting text'
                progress_data['current_step_number'] = 1
                try:
                    analyzer = PDFAnalyzer(temp_file_path)
                    text = analyzer.extract_text(with_page_numbers=True)
                except Exception as pdf_error:
                    logger.error(f"PDFAnalyzer error: {str(pdf_error)}")
                    logger.error(traceback.format_exc())
                    raise Exception(f"PDF analysis failed: {str(pdf_error)}")
                
                # Check if any text was extracted
                if not any(block['text'].strip() for block in text):
                    raise Exception("No text could be extracted from the PDF")
                
                # Format text for frontend display
                formatted_text = []
                for block in text:
                    page_num = block['page']
                    page_text = block['text'].strip()
                    if page_text:  # Only add non-empty pages
                        formatted_text.append(f"Page {page_num}\n{'='*40}\n{page_text}\n")
                
                # Join all formatted text blocks
                formatted_text = '\n'.join(formatted_text)
                
                progress_data['current_step'] = 'Extracting images'
                progress_data['current_step_number'] = 2
                image_extractor = ImageExtractor(temp_file_path)
                images = image_extractor.extract_images()
                
                progress_data['image_progress']['total'] = len(images)
                logger.info(f"Found {len(images)} images in PDF")
                
                progress_data['current_step'] = 'Processing images'
                progress_data['current_step_number'] = 3
                
                static_image_dir = os.path.join('static', 'images', unique_id)
                os.makedirs(static_image_dir, exist_ok=True)
                
                processed_images = []
                for i, img_data in enumerate(images):
                    progress_data['image_progress']['processed'] = i + 1
                    logger.info(f"Processing image {i+1} of {len(images)}")
                    
                    # Generate image filename
                    img_filename = f"image_{i+1}.png"
                    img_path = os.path.join(static_image_dir, img_filename)
                    relative_path = f"images/{unique_id}/{img_filename}"
                    
                    # Save image
                    with open(img_path, 'wb') as f:
                        f.write(img_data['image_data'])
                    
                    # Process image text with improved extraction
                    if tesseract_installed:
                        try:
                            logger.info(f"Starting text extraction for image {i+1}")
                            text_extractor = ImageTextExtractor()
                            image_text = text_extractor.extract_text_from_image(img_path, img_data['page_number'])
                            if not image_text:
                                image_text = "No text detected in this image"
                            logger.info(f"Image {i+1} text extraction complete: {image_text[:100]}...")
                        except Exception as e:
                            logger.error(f"Tesseract error for image {i+1}: {str(e)}")
                            image_text = 'Text extraction failed'
                    else:
                        image_text = "Tesseract not installed"

                    processed_images.append({
                        'id': i + 1,
                        'page': img_data['page_number'],
                        'width': img_data['width'],
                        'height': img_data['height'],
                        'path': relative_path,
                        'extracted_text': image_text,
                        'text': image_text,  # For backward compatibility
                        'ocr_text': image_text  # Additional field for redundancy
                    })
                
                progress_data['current_step'] = 'Extracting tables'
                progress_data['current_step_number'] = 4
                tables = extract_tables_from_pdf(temp_file_path)
                
                progress_data['current_step'] = 'Finalizing analysis'
                progress_data['current_step_number'] = 5
                
                structure = {
                    'pageCount': analyzer.get_page_count(),
                    'textBlocks': len(text),
                    'tables': len(tables),
                    'figures': len(processed_images)
                }
                
                # Save extracted data in structured formats
                data_dir = os.path.join('extracted_data')
                os.makedirs(data_dir, exist_ok=True)
                
                # Save as CSV with page numbers and text content
                csv_path = os.path.join(data_dir, f"{unique_id}_extracted.csv")
                with open(csv_path, 'w', newline='', encoding='utf-8') as csvfile:
                    writer = csv.DictWriter(csvfile, fieldnames=['page', 'text'])
                    writer.writeheader()
                    writer.writerows(text)  # text is already in [{'page': num, 'text': content}, ...] format
                
                # Save comprehensive data as JSON
                json_path = os.path.join(data_dir, f"{unique_id}_data.json")
                with open(json_path, 'w', encoding='utf-8') as jsonfile:
                    json.dump({
                        'pdf_name': original_filename,  # Store original filename
                        'pdf_id': new_filename,  # Store new filename with MongoDB ID
                        'pages': text,  # Original page-wise text data
                        'content_map': analyzer.content_map,  # Structural analysis
                        'structure': structure,  # Document statistics
                        'images': [{
                            'page': img['page'],
                            'path': img['path'],
                            'dimensions': {
                                'width': img['width'],
                                'height': img['height']
                            },
                            'text': img.get('text', '')
                        } for img in processed_images],
                        'tables': tables
                    }, jsonfile, indent=2)
                
                response_data = {
                    'success': True,
                    'text': formatted_text,  # Formatted text for frontend display
                    'raw_text': text,  # Original structured format
                    'images': processed_images,
                    'tables': tables,
                    'structure': structure,
                    'content_map': analyzer.content_map,
                    'pdf_file': original_filename,  # Original filename for display
                    'pdf_id': new_filename,  # New filename with MongoDB ID
                    'files': {  # Include paths to saved files
                        'csv': os.path.basename(csv_path),
                        'json': os.path.basename(json_path)
                    },
                    'redirect': f'/results?id={unique_id}'
                }
                
                progress_data['status'] = 'complete'
                
                ANALYSIS_RESULTS[unique_id] = response_data
                logger.info(f"Analysis completed successfully for ID: {unique_id}")
                
            except Exception as e:
                logger.error(f"Error in background processing: {str(e)}")
                logger.error(traceback.format_exc())
                progress_data['status'] = 'error'
                progress_data['error'] = f"PDF analysis failed: {str(e)}"
                ANALYSIS_RESULTS[f"{unique_id}_progress"] = progress_data  # Ensure error is visible in progress API

                try:
                    if os.path.exists(temp_file_path):
                        os.remove(temp_file_path)
                except Exception as cleanup_error:
                    logger.error(f"Error during cleanup: {str(cleanup_error)}")
        
        thread = threading.Thread(target=process_pdf)
        thread.daemon = True
        thread.start()
        
        return response
        
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'error': 'An unexpected error occurred',
            'details': str(e)
        }), 500

@app.route('/api/save-result', methods=['POST'])
@login_required
def save_result():
    try:
        result_id = request.json.get('result_id')
        if not result_id or result_id not in ANALYSIS_RESULTS:
            return jsonify({'error': 'Invalid result ID'}), 400

        result_data = ANALYSIS_RESULTS[result_id]
        logger.info(f"Preparing to save analysis result: {result_id}")
        
        # Format pages data
        formatted_pages = []
        for page in result_data.get('raw_text', []):
            formatted_pages.append({
                'page': page.get('page', 0),
                'text': page.get('text', '').strip()
            })
        
        # Format images data
        formatted_images = []
        for img in result_data.get('images', []):
            formatted_images.append({
                'page': img.get('page', 0),
                'path': img.get('path', ''),
                'width': img.get('width', 0),
                'height': img.get('height', 0),
                'extracted_text': img.get('extracted_text', ''),
                'text': img.get('text', ''),  # Backward compatibility
                'ocr_text': img.get('extracted_text', '')  # Additional field
            })
 
        # Helper to convert all dict keys to strings recursively
        def convert_keys_to_strings(obj):
            if isinstance(obj, dict):
                return {str(k): convert_keys_to_strings(v) for k, v in obj.items()}
            elif isinstance(obj, list):
                return [convert_keys_to_strings(i) for i in obj]
            else:
                return obj

        # Prepare data for MongoDB
        analysis_data = {
            'pdf_name': os.path.basename(result_data.get('pdf_file', '')),
            'pdf_id': result_data.get('pdf_id', ''),  # Ensure pdf_id is included
            'pages': formatted_pages,
            'content_map': result_data.get('content_map', {}),
            'structure': result_data.get('structure', {}),
            'images': formatted_images,
            'tables': result_data.get('tables', [])
        }

        # Convert all keys to strings to avoid MongoDB key errors
        analysis_data = convert_keys_to_strings(analysis_data)
        
        # Log the data being saved
        logger.info(f"Saving analysis with {len(formatted_pages)} pages and {len(formatted_images)} images")
        
        # Save to MongoDB
        try:
            mongo_id = mongo_db.save_analysis_result(analysis_data)
            if mongo_id is None:
                logger.error("Database error: Failed to insert document, returned None")
                return jsonify({
                    'error': 'Database error',
                    'details': 'Failed to insert document'
                }), 500

            logger.info(f"Successfully saved analysis with ID: {mongo_id}")
            return jsonify({
                'success': True,
                'message': f'Results saved successfully with ID: {mongo_id}',
                'mongo_id': mongo_id
            })
            
        except Exception as db_error:
            logger.error(f"Database error: {str(db_error)}")
            return jsonify({
                'error': f"Database error: {str(db_error)}"
            }), 500
        
    except Exception as e:
        logger.error(f"Error saving results: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'error': 'Failed to save results',
            'details': str(e)
        }), 500

@app.route('/api/get-saved-result/<result_id>')
@login_required
def get_saved_result(result_id):
    try:
        result = mongo_db.get_analysis_result(result_id)
        if not result:
            return jsonify({'error': 'Result not found'}), 404
            
        return jsonify({
            'success': True,
            'data': result
        })
        
    except Exception as e:
        logger.error(f"Error retrieving saved result: {str(e)}")
        return jsonify({
            'error': 'Failed to retrieve result',
            'details': str(e)
        }), 500

@app.route('/api/get-page-text/<result_id>/<int:page_number>')
@login_required
def get_page_text(result_id, page_number):
    try:
        text = mongo_db.get_page_text(result_id, page_number)
        if text is None:
            return jsonify({'error': 'Page not found'}), 404
            
        return jsonify({
            'success': True,
            'text': text
        })
        
    except Exception as e:
        logger.error(f"Error retrieving page text: {str(e)}")
        return jsonify({
            'error': 'Failed to retrieve page text',
            'details': str(e)
        }), 500

@app.route('/api/get-page-text-history/<result_id>/<int:page_number>')
@login_required
def get_page_text_history(result_id, page_number):
    try:
        # Retrieve the analysis result
        result = mongo_db.get_analysis_result(result_id)
        if not result or 'text' not in result:
            return jsonify({'error': 'Page not found'}), 404
            
        # Extract page text from the full text content
        full_text = result['text']
        page_marker = f"Page {page_number}\n"
        next_page_marker = f"Page {page_number + 1}\n"
        
        start_index = full_text.find(page_marker)
        if start_index == -1:
            return jsonify({'error': 'Page not found'}), 404
            
        # Find the end of the page
        end_index = full_text.find(next_page_marker, start_index)
        if end_index == -1:
            end_index = len(full_text)
            
        # Extract the page text
        page_text = full_text[start_index:end_index].strip()
        
        return jsonify({
            'success': True,
            'text': page_text
        })
        
    except Exception as e:
        logger.error(f"Error retrieving historical page text: {str(e)}")
        return jsonify({
            'error': 'Failed to retrieve page text',
            'details': str(e)
        }), 500

@app.route('/api/get-saved-results')
@login_required
def get_saved_results():
    try:
        results = mongo_db.get_all_results()
        return jsonify({
            'success': True,
            'results': [{
                'id': str(r['_id']),
                'pdf_name': r['pdf_name'],
                'timestamp': r['timestamp'],
                'total_pages': r.get('structure', {}).get('total_pages', 0)
            } for r in results]
        })
        
    except Exception as e:
        logger.error(f"Error retrieving saved results: {str(e)}")
        return jsonify({
            'error': 'Failed to retrieve results',
            'details': str(e)
        }), 500

@app.route('/api/history/<result_id>')
@login_required
def get_historical_result(result_id):
    def format_text_pages(result):
        formatted_pages = []
        for page in result.get('pages', []):
            page_num = page.get('page', 0)
            page_text = page.get('text', '').strip()
            if page_text:
                formatted_pages.append({
                    'page': page_num,
                    'content': page_text
                })
        return formatted_pages

    try:
        logger.info(f"Fetching historical result with ID: {result_id}")
        
        result = mongo_db.get_analysis_result(result_id)
        if not result:
            logger.error(f"Result not found for ID: {result_id}")
            return jsonify({'error': 'Result not found'}), 404

        logger.info(f"Successfully retrieved result from MongoDB: {result_id}")
        
        # Format text content using the helper function
        formatted_pages = format_text_pages(result)
        
        # Format images with proper text extraction
        images = []
        for idx, img in enumerate(result.get('images', [])):
            extracted_text = (
                img.get('extracted_text') or
                img.get('text') or
                img.get('ocr_text', '') or
                "No text detected in this image"
            ).strip()

            images.append({
                'id': str(img.get('id', idx + 1)),
                'page': img.get('page', 0),
                'path': img.get('path', ''),
                'width': img.get('width', 0),
                'height': img.get('height', 0),
                'extracted_text': extracted_text,
                'text': extracted_text,
                'ocr_text': extracted_text
            })

        # Get tables from the result
        tables = result.get('tables', [])
        # Format tables if needed
        formatted_tables = []
        for table in tables:
            if isinstance(table, dict) and 'page_number' in table and 'table_data' in table:
                formatted_tables.append({
                    'page_number': table['page_number'],
                    'table_data': table['table_data']
                })

        structure_data = result.get('structure', {})
        response_data = {
            'text': formatted_pages,  # Now sending array of page objects
            'images': images,
            'tables': formatted_tables,  # Add tables to the response
            'structure': {
                'pageCount': structure_data.get('pageCount', 0),
                'textBlocks': structure_data.get('textBlocks', 0),
                'figures': structure_data.get('figures', 0)
            },
            'created_at': result.get('timestamp').isoformat() if result.get('timestamp') else None,
            'pdf_name': result.get('pdf_name', 'Unknown PDF')
        }
        
        logger.info(f"Prepared response for frontend: pageCount={response_data['structure']['pageCount']}, images={len(images)}, tables={len(formatted_tables)}")
        return jsonify(response_data)
        
    except KeyError as ke:
        logger.error(f"KeyError while processing result: {str(ke)}")
        return jsonify({
            'error': 'Data structure error',
            'details': f"Missing key: {str(ke)}"
        }), 500

    except Exception as e:
        logger.error(f"Error retrieving historical result: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'error': 'Failed to retrieve historical result',
            'details': str(e)
        }), 500

@app.route('/api/progress/<process_id>')
def get_progress(process_id):
    progress_key = f"{process_id}_progress"
    if progress_key not in ANALYSIS_RESULTS:
        return jsonify({'error': 'Process not found'}), 404
    
    return jsonify(ANALYSIS_RESULTS[progress_key])

@app.route('/results')
@login_required
def results():
    result_id = request.args.get('id')
    if not result_id:
        return render_template('index.html', error='No result ID provided', active_page='dashboard', title='Dashboard')
    
    return render_template('results.html', result_id=result_id, tesseract_installed=tesseract_installed, active_page='analysis', title='Analysis Results')

@app.route('/api/results/<result_id>')
def get_result(result_id):
    if (result_id) not in ANALYSIS_RESULTS:
        return jsonify({'error': 'Result not found or expired'}), 404
    
    return jsonify(ANALYSIS_RESULTS[result_id])


@app.route('/download/<result_id>')
@login_required
def download_pdf(result_id):
    try:
        logger.info(f"Attempting to download PDF for result_id: {result_id}")
        
        # Check if this result_id exists in the database
        result = mongo_db.get_analysis_result(result_id)
        if not result:
            logger.error(f"Result not found in database for ID: {result_id}")
            flash('Analysis result not found in database', 'error')
            return redirect(url_for('history'))
        
        # Get original filename and pdf_id from database
        original_name = result.get('pdf_name', 'document.pdf')
        pdf_id = result.get('pdf_id', '')  # Ensure pdf_id is retrieved

        if not pdf_id:
            logger.error(f"PDF ID not found in database for result: {result_id}")
            flash('PDF file identifier not found in database', 'error')
            return redirect(url_for('history'))
        
        # Construct the correct PDF file path using the absolute path
        upload_folder = 'uploads'  # Ensure this matches your upload directory
        
        # Log the path we're going to check
        full_pdf_path = os.path.join(upload_folder, pdf_id)
        logger.info(f"Looking for PDF at: {full_pdf_path}")
        
        # Check if file exists
        if not os.path.exists(full_pdf_path):
            logger.error(f"Could not find PDF file at path: {full_pdf_path}")
            flash('PDF file could not be found in storage', 'error')
            return redirect(url_for('history'))
        
        logger.info(f"File found. Sending file: {full_pdf_path} as {original_name}")
        
        # Serve the file directly from the uploads directory
        return send_from_directory(
            upload_folder,
            pdf_id,
            as_attachment=True,
            download_name=original_name
        )
        
    except Exception as e:
        logger.error(f"Error downloading PDF: {str(e)}")
        flash('Error downloading PDF. Please check server logs.', 'error')
        return redirect(url_for('history'))



@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('static', filename)

@app.route('/history')
@login_required
def history():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        return render_template('history.html', history=get_history_mock(15), active_page='history', title='Analysis History', user=g.get('user'))
    # -----------------------------

    # Fetch PDF analysis history from MongoDB using analysis_results collection
    history_data = mongo_db.analysis_results.find().sort('timestamp', -1)
    return render_template('history.html', history=history_data, active_page='history', title='Analysis History', user=g.get('user'))

@app.route('/history/view/<result_id>')
@login_required
def history_view(result_id):
    """View historical analysis results from MongoDB"""
    try:
        # Get the full analysis result from MongoDB
        result = mongo_db.get_analysis_result(result_id)
        if not result:
            flash('Analysis result not found', 'error')
            return redirect(url_for('history'))

        # If tables exist in the result, format them for display
        if 'tables' in result:
            # Ensure tables are in the correct format
            tables = []
            for table in result['tables']:
                if isinstance(table, dict) and 'page_number' in table and 'table_data' in table:
                    tables.append(table)
            result['tables'] = tables

        # Get user data
        user = g.get('user', {})
        
        if user and 'profile_pic' in user:
            if not user['profile_pic'].startswith('/'):
                user['profile_pic'] = f"/static/{user['profile_pic']}"
        else:
            user['profile_pic'] = '/static/assets/images/default-profile.png'

        return render_template('history_view.html', 
                            result_id=result_id, 
                            active_page='history', 
                            title='Historical Analysis',
                            user=user)
    except Exception as e:
        logger.error(f"Error displaying historical view: {str(e)}")
        logger.error(traceback.format_exc())
        flash('Error loading analysis result', 'error')
        return redirect(url_for('history'))
    
from bson.objectid import ObjectId

@app.route('/history/delete/<result_id>', methods=['GET'])
@login_required
def delete_analysis(result_id):
    try:
        result = mongo_db.analysis_results.find_one({'_id': ObjectId(result_id)})
        if not result:
            flash('Analysis result not found', 'error')
            return redirect(url_for('history'))

        mongo_db.analysis_results.delete_one({'_id': ObjectId(result_id)})
        flash('Analysis result deleted successfully', 'success')
    except Exception as e:
        logger.error(f"Error deleting analysis result: {str(e)}")
        flash('An error occurred while trying to delete the analysis result.', 'error')
    
    return redirect(url_for('history'))


@app.route('/user/profile', methods=['GET', 'POST'])
@login_required
def user_profile():
    """User profile page for viewing and updating user details"""
    user_id = session.get('user_id')
    users_collection = mongo_db.db['users']
    user = None

    if user_id and user_id != 'admin':
        user = users_collection.find_one({'_id': ObjectId(user_id)})

    if request.method == 'POST':
        flash('Invalid action', 'error')
        return redirect(url_for('user_profile'))

    # Refresh user object to show updated data
    if user_id and user_id != 'admin':
        user = users_collection.find_one({'_id': ObjectId(user_id)})

    # Fetch client documents (webfiles) for display on profile page
    user_docs = []
    if user_id and user_id != 'admin':
        try:
            user_docs = list(mongo_db.db['webfiles'].find(
                {'client_id': user_id},
                {'title': 1, 'doc_type': 1, 'url': 1, 'uploaded_at': 1, 'purpose': 1}
            ).sort('uploaded_at', -1))
            for d in user_docs:
                d['_id'] = str(d['_id'])
        except Exception as e:
            logger.error(f"Error fetching user docs: {e}")

    return render_template('user_profile.html', 
                          active_page='profile',
                          title='User Profile',
                          user=user,
                          user_docs=user_docs)

@app.route('/user/ivac', methods=['GET', 'POST'])
@login_required
def user_ivac():
    """IVAC Information page for viewing and updating IVAC details"""
    user_id = session.get('user_id')
    users_collection = mongo_db.db['users']
    user = None

    if user_id and user_id != 'admin':
        user = users_collection.find_one({'_id': ObjectId(user_id)})

    if request.method == 'POST':
        if not user:
            flash('Error: User not found', 'error')
            return redirect(url_for('index'))
        
        try:
            # Current file info
            file_number = request.form.get('ivac_file_number')
            if not file_number:
                flash('Web File Number is required', 'error')
                return redirect(url_for('user_ivac'))

            # Extract form data for the IVAC record
            record_data = {
                'client_id': user_id,
                'phone_number': request.form.get('phone_number'),
                'ivac_file_number': file_number,
                'portal_password': request.form.get('portal_password'),
                'priority': request.form.get('priority', 'normal'),
                'payment_method': request.form.get('payment_method'),
                'card_number': request.form.get('card_number'),
                'card_expiry': request.form.get('card_expiry'),
                'card_cvv': request.form.get('card_cvv'),
                'mobile_bank_provider': request.form.get('mobile_bank_provider'),
                'mobile_bank_number': request.form.get('mobile_bank_number'),
                'mobile_bank_password': request.form.get('mobile_bank_password'),
                'updated_at': datetime.utcnow()
            }
            
            # Check for profile completion for this specific file
            required_fields = ['phone_number', 'ivac_file_number', 'portal_password', 'payment_method']
            record_data['profileCompleted'] = all(record_data.get(field) for field in required_fields)
            
            # Update existing or insert new record in 'ivac_files'
            mongo_db.db['ivac_files'].update_one(
                {'ivac_file_number': file_number}, 
                {'$set': record_data}, 
                upsert=True
            )
            
            # Also update current user object with the LAST file number for convenience
            users_collection.update_one(
                {'_id': ObjectId(user_id)}, 
                {'$set': {'last_ivac_file': file_number}}
            )

            # Handle multiple possible document uploads merged into this form
            # Standard titles for webfile slots
            file_slots = {
                'file_primary': ('primary', 'Primary Webfile'),
                'file_attendant1': ('attendant1', 'Attendent 1 Webfile'),
                'file_attendant2': ('attendant2', 'Attendent 2 Webfile'),
                'file_attendant3': ('attendant3', 'Attendent 3 Webfile')
            }
            
            for input_name, (type_key, title) in file_slots.items():
                if input_name in request.files:
                    doc_file = request.files[input_name]
                    if doc_file and doc_file.filename:
                        try:
                            upload_result = cloudinary.uploader.upload(
                                doc_file, 
                                folder='IVAC-BD/webfiles', 
                                resource_type='raw',
                                type='upload',
                                access_mode='public'
                            )
                            doc_url = upload_result.get('secure_url')
                            
                            # Standardize existing file lookup to prevent duplication
                            existing_query = {
                                'client_id': user_id,
                                'ivac_file_number': file_number,
                                '$or': [
                                    {'file_type': type_key},
                                    {'title': {'$regex': type_key, '$options': 'i'}},
                                    {'title': {'$regex': type_key.replace('ant', 'ent'), '$options': 'i'}}
                                ]
                            }

                            mongo_db.db['webfiles'].update_one(
                                existing_query,
                                {
                                    '$set': {
                                        'title': title,
                                        'doc_type': 'pdf',
                                        'purpose': 'other',
                                        'url': doc_url,
                                        'file_url': doc_url,
                                        'file_type': type_key,
                                        'uploaded_by': user_id,
                                        'updated_at': datetime.utcnow()
                                    },
                                    '$setOnInsert': {
                                        'client_id': user_id,
                                        'ivac_file_number': file_number,
                                        'client_name': user.get('name', 'Unknown'),
                                        'created_at': datetime.utcnow()
                                    }
                                },
                                upsert=True
                            )
                        except Exception as upload_err:
                            logger.error(f"Upload error for {title}: {upload_err}")
            
            flash('IVAC Webfile details saved successfully', 'success')
            return redirect(url_for('user_ivac', reset=1))
            
        except Exception as e:
            logger.error(f"Error updating IVAC details: {str(e)}")
            flash('An error occurred while updating IVAC details', 'error')

    # Refresh user object to show updated data
    if user_id and user_id != 'admin':
        user = users_collection.find_one({'_id': ObjectId(user_id)})

    # Fetch ALL stored files for this user to display/select
    all_files = list(mongo_db.db['ivac_files'].find({'client_id': user_id}).sort('updated_at', -1))
    
    # Fetch all PDF documents associated with this user
    user_docs = []
    if user_id and user_id != 'admin':
        try:
            user_docs = list(mongo_db.db['webfiles'].find(
                {'client_id': user_id},
                {'title': 1, 'doc_type': 1, 'url': 1, 'uploaded_at': 1, 'purpose': 1, 'ivac_file_number': 1}
            ).sort('uploaded_at', -1))
            for d in user_docs:
                d['_id'] = str(d['_id'])
        except Exception as e:
            logger.error(f"Error fetching user docs: {e}")

    return render_template('ivac_info.html', 
                          active_page='ivac_info',
                          title='IVAC Info',
                          user=user,
                          user_docs=user_docs)

@app.route('/api/ivac/list-numbers')
@login_required
def api_list_ivac_numbers():
    """Returns a list of all IVAC file numbers available to the current user"""
    current_uid = session.get('user_id')
    current_user = g.get('user')
    
    if current_uid == 'admin' or (current_user and current_user.get('role') == ROLE_ADMIN):
        numbers = mongo_db.db['ivac_files'].distinct('ivac_file_number')
    elif current_user.get('role') == ROLE_OPERATOR:
        # For operators, get file numbers of their assigned clients
        managed_clients = list(mongo_db.db['users'].find({'created_by': current_uid}, {'_id': 1}))
        client_ids = [str(c['_id']) for c in managed_clients]
        files = list(mongo_db.db['ivac_files'].find({'client_id': {'$in': client_ids}}, {'ivac_file_number': 1}))
        numbers = [f.get('ivac_file_number') for f in files]
    else:
        # For clients, get their own file numbers
        files = list(mongo_db.db['ivac_files'].find({'client_id': current_uid}, {'ivac_file_number': 1}))
        numbers = [f.get('ivac_file_number') for f in files]
            
    # Clean and unique
    numbers = sorted(list(set([n for n in numbers if n])))
    return jsonify({'success': True, 'numbers': numbers})

@app.route('/api/ivac/get-details/<file_number>')
@login_required
def api_get_ivac_details(file_number):
    """Fetches IVAC details and associated documents for a given file number"""
    # Look in 'ivac_files' collection instead of 'users'
    record = mongo_db.db['ivac_files'].find_one({'ivac_file_number': file_number})
    if not record:
        return jsonify({'success': False, 'message': 'Record not found'}), 404
        
    client_id = record.get('client_id')
    
    # Fetch docs associated with this specific webfile number OR the general client
    # To be more precise, we show docs linked to this specific ivac_file_number
    user_docs = list(mongo_db.db['webfiles'].find(
        {'$or': [
            {'ivac_file_number': file_number}, 
            {'client_id': client_id, 'ivac_file_number': {'$exists': False}}
        ]},
        {'title': 1, 'doc_type': 1, 'url': 1, 'uploaded_at': 1, 'purpose': 1, 'ivac_file_number': 1}
    ).sort('uploaded_at', -1))
    
    for d in user_docs:
        d['_id'] = str(d['_id'])
        if d.get('uploaded_at'):
            d['uploaded_at_str'] = d['uploaded_at'].strftime('%d %b %Y')
        else:
            d['uploaded_at_str'] = '—'
            
    return jsonify({
        'success': True,
        'user': {
            'phone_number': record.get('phone_number', ''),
            'ivac_file_number': record.get('ivac_file_number', ''),
            'portal_password': record.get('portal_password', ''),
            'priority': record.get('priority', 'normal'),
            'payment_method': record.get('payment_method', ''),
            'card_number': record.get('card_number', ''),
            'card_expiry': record.get('card_expiry', ''),
            'card_cvv': record.get('card_cvv', ''),
            'mobile_bank_provider': record.get('mobile_bank_provider', ''),
            'mobile_bank_number': record.get('mobile_bank_number', ''),
            'mobile_bank_password': record.get('mobile_bank_password', '')
        },
        'docs': user_docs
    })

@app.route('/user-settings/change-password', methods=['POST'])
@login_required
def user_settings_change_password():
    """Handle password change requests from user profile page"""
    # Check if request is AJAX
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    
    user_id = session.get('user_id')
    if not user_id or user_id == 'admin':
        if is_ajax:
            return jsonify({'success': False, 'message': 'Invalid request. Please login again.'})
        flash('Invalid request', 'error')
        return redirect(url_for('index'))
    
    try:
        users_collection = mongo_db.db['users']
        current_user = users_collection.find_one({'_id': ObjectId(user_id)})
        
        if not current_user:
            if is_ajax:
                return jsonify({'success': False, 'message': 'User not found. Please login again.'})
            flash('User not found', 'error')
            return redirect(url_for('user_profile'))
        
        # Get form data
        old_password = request.form.get('old_password', '')
        new_password = request.form.get('new_password', '')
        confirm_password = request.form.get('confirm_password', '')
        
        # Basic validation
        if not old_password or not new_password or not confirm_password:
            if is_ajax:
                return jsonify({'success': False, 'message': 'All fields are required.'})
            flash('All fields are required', 'error')
            return redirect(url_for('user_profile'))
        
        # Verify old password
        if not check_password_hash(current_user.get('password', ''), old_password):
            if is_ajax:
                return jsonify({'success': False, 'message': 'Current password is incorrect.'})
            flash('Current password is incorrect', 'error')
            return redirect(url_for('user_profile'))
        
        # Verify new passwords match
        if new_password != confirm_password:
            if is_ajax:
                return jsonify({'success': False, 'message': 'New passwords do not match.'})
            flash('New passwords do not match', 'error')
            return redirect(url_for('user_profile'))
        
        # Validate password strength
        is_valid, msg = validate_password(new_password)
        if not is_valid:
            if is_ajax:
                return jsonify({'success': False, 'message': f'Password validation failed: {msg}'})
            flash(f'Password validation failed: {msg}', 'error')
            return redirect(url_for('user_profile'))
        
        # Update password
        result = users_collection.update_one(
            {'_id': ObjectId(user_id)},
            {'$set': {
                'password': generate_password_hash(new_password),
                'updated_at': datetime.now()
            }}
        )
        
        if result.modified_count == 1:
            if is_ajax:
                return jsonify({'success': True, 'message': 'Password updated successfully.'})
            flash('Password updated successfully', 'success')
        else:
            if is_ajax:
                return jsonify({'success': False, 'message': 'Password update failed. Please try again.'})
            flash('Password update failed', 'error')
            
        return redirect(url_for('user_profile'))
        
    except Exception as e:
        logger.error(f"Password change error: {str(e)}")
        logger.error(traceback.format_exc())
        if is_ajax:
            return jsonify({'success': False, 'message': 'An error occurred during password update. Please try again later.'})
        flash(f'An error occurred: {str(e)}', 'error')
        return redirect(url_for('user_profile'))

@app.route('/settings')
@login_required
def settings():
    return render_template('settings.html', active_page='settings', title='Settings')

# ─── Assign Clients (Admin Only) ─────────────────────────────────────────────
@app.route("/assign-clients", methods=['GET', 'POST'])
@login_required
@admin_only
def assign_clients():
    if request.method == 'POST':
        client_ids = request.form.getlist('client_ids')
        operator_id = request.form.get('operator_id')
        
        if not operator_id or not client_ids:
            flash('Please select an operator and at least one client.', 'error')
            return redirect(url_for('assign_clients'))
            
        op = users_col.find_one({'_id': ObjectId(operator_id), 'role': ROLE_OPERATOR})
        if not op:
            flash('Invalid operator selected.', 'error')
            return redirect(url_for('assign_clients'))
            
        try:
            object_ids = [ObjectId(cid) for cid in client_ids]
            update_result = users_col.update_many(
                {'_id': {'$in': object_ids}, 'role': ROLE_CLIENT},
                {'$set': {
                    'created_by': operator_id,
                    'created_by_name': op.get('name')
                }}
            )
            flash(f'Successfully assigned {update_result.modified_count} clients to {op.get("name")}.', 'success')
        except Exception as e:
            logger.error(f"Assign client error: {e}")
            flash('An error occurred while assigning clients.', 'error')
            
        return redirect(url_for('assign_clients'))
        
    # GET request
    operators = list(users_col.find({'role': ROLE_OPERATOR}))
    operator_ids_str = [str(op['_id']) for op in operators]
    
    # "Unassigned" are clients whose created_by is NOT an active operator's ID (e.g. Admin, Self Signup)
    unassigned_clients = list(users_col.find({
        'role': ROLE_CLIENT,
        'created_by': {'$nin': operator_ids_str},
        'status': {'$ne': 'Inactive'}
    }).sort('created_at', -1))
    
    return render_template('assign_clients.html', 
                           clients=unassigned_clients, 
                           operators=operators, 
                           active_page='assign-clients', 
                           title='Assign Clients')


# ─── Clients page (Admin & Operator) ─────────────────────────────────────────
@app.route('/api/client/approve/<client_id>', methods=['POST'])
@login_required
@admin_or_operator_only
def approve_client(client_id):
    try:
        current_uid = session.get('user_id')
        if current_uid == 'admin':
            # Try to find a real admin user in DB
            admin_user = users_col.find_one({'role': ROLE_ADMIN})
            if admin_user:
                current_uid = str(admin_user['_id'])
                approver_name = admin_user.get('name', 'Admin')
            else:
                approver_name = 'Admin'
        else:
            approver = users_col.find_one({'_id': ObjectId(current_uid)})
            approver_name = approver.get('name', 'Admin') if approver else 'Admin'

        result = users_col.update_one(
            {'_id': ObjectId(client_id)},
            {'$set': {
                'status': 'Active',
                'created_by': current_uid,
                'created_by_name': approver_name
            }}
        )
        if result.modified_count == 1:
            return jsonify({'success': True, 'message': 'Client approved successfully.'})
        return jsonify({'success': False, 'message': 'Client not found or already active.'}), 404
    except Exception as e:
        logger.error(f"Approve client error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/client/reject/<client_id>', methods=['POST'])
@login_required
@admin_or_operator_only
def reject_client(client_id):
    try:
        # Based on user preference, we set it to Inactive or could delete it.
        # Keeping it Inactive for now as a safer 'reject' option.
        result = users_col.update_one(
            {'_id': ObjectId(client_id)},
            {'$set': {'status': 'Inactive'}}
        )
        if result.modified_count == 1:
            return jsonify({'success': True, 'message': 'Client rejected successfully.'})
        return jsonify({'success': False, 'message': 'Client not found.'}), 404
    except Exception as e:
        logger.error(f"Reject client error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route("/clients")
@login_required
@admin_or_operator_only
def clients_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        current_uid = session.get('user_id')
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
        else:
            cu = g.get('user') if g and hasattr(g, 'get') else None
            viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT
        return render_template('clients.html', users=get_clients_mock(15), viewer_role=viewer_role, active_page='clients', title='Clients')
    # -----------------------------

    users_collection = mongo_db.db['users']
    webfiles_col = mongo_db.db['webfiles']
    current_uid = session.get('user_id')

    if current_uid == 'admin':
        viewer_role = ROLE_ADMIN
        users = list(users_collection.find({'role': ROLE_CLIENT}))
    else:
        current_user = users_collection.find_one({'_id': ObjectId(current_uid)})
        viewer_role = current_user.get('role', ROLE_CLIENT) if current_user else ROLE_CLIENT
        if viewer_role == ROLE_ADMIN:
            users = list(users_collection.find({'role': ROLE_CLIENT}))
        else:
            users = list(users_collection.find({'role': ROLE_CLIENT, 'created_by': current_uid}))

    for u in users:
        uid_str = str(u['_id'])
        u['_id'] = uid_str
        if 'created_at' not in u:
            u['created_at'] = None
        # Count files attached to this client
        u['file_count'] = webfiles_col.count_documents({'client_id': uid_str})
        
        # Fetch the most recent IVAC record to get the current priority
        ivac_rec = mongo_db.db['ivac_files'].find_one({'client_id': uid_str}, sort=[('updated_at', -1)])
        u['priority'] = ivac_rec.get('priority', 'normal') if ivac_rec else 'normal'

    return render_template('clients.html', users=users, viewer_role=viewer_role,
                           active_page='clients', title='Clients')


# ─── Operators page (Admin only) ──────────────────────────────────────────────
@app.route("/operators")
@login_required
@admin_only
def operators_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        return render_template('operators.html', operators=get_operators_mock(8), active_page='operators', title='Operators')
    # -----------------------------

    users_collection = mongo_db.db['users']
    operators = list(users_collection.find({'role': ROLE_OPERATOR}))
    for op in operators:
        op['_id'] = str(op['_id'])
        op['client_count'] = users_collection.count_documents({'role': ROLE_CLIENT, 'created_by': str(op['_id'])})
        if 'created_at' not in op:
            op['created_at'] = None

    return render_template('operators.html', operators=operators,
                           active_page='operators', title='Operators')

@app.route("/operator/<operator_id>/clients")
@login_required
@admin_only
def operator_clients_page(operator_id):
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        return render_template('clients.html', users=get_clients_mock(10), viewer_role=ROLE_ADMIN, active_page='operators', title="Clients of Mock Operator", filter_desc="Showing clients registered by operator Mock")
    # -----------------------------

    users_collection = mongo_db.db['users']
    webfiles_col = mongo_db.db['webfiles']
    
    try:
        operator = users_collection.find_one({'_id': ObjectId(operator_id), 'role': ROLE_OPERATOR})
        if not operator:
            flash("Operator not found", "error")
            return redirect(url_for('operators_page'))
    except Exception:
        flash("Invalid operator ID", "error")
        return redirect(url_for('operators_page'))
        
    users = list(users_collection.find({'role': ROLE_CLIENT, 'created_by': operator_id}))
    for u in users:
        uid_str = str(u['_id'])
        u['_id'] = uid_str
        if 'created_at' not in u:
            u['created_at'] = None
        u['file_count'] = webfiles_col.count_documents({'client_id': uid_str})
        
    op_name = operator.get('name') or operator.get('fullname') or operator.get('username') or 'Operator'
    title = f"Clients of {op_name}"
    filter_desc = f"Showing clients registered by operator {op_name}"
    
    return render_template('clients.html', users=users, viewer_role=ROLE_ADMIN, 
                           active_page='operators', title=title, filter_desc=filter_desc)


# ─── Users page (Admin only) ──────────────────────────────────────────────────
@app.route("/users")
@login_required
@admin_only
def users_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        mock_users = get_operators_mock(5) + get_clients_mock(10)
        return render_template('users.html', users=mock_users, active_page='users', title='Users')
    # -----------------------------

    users_collection = mongo_db.db['users']
    webfiles_col = mongo_db.db['webfiles']
    
    # Fetch all users except the hardcoded admin (if implemented as a doc) or just all relevant roles
    # Here we fetch Operators and Clients
    users = list(users_collection.find({'role': {'$in': [ROLE_OPERATOR, ROLE_CLIENT]}}))
    
    for u in users:
        u['_id'] = str(u['_id'])
        if 'created_at' not in u:
            u['created_at'] = None
            
        # Add extra info based on role
        if u.get('role') == ROLE_CLIENT:
            u['file_count'] = webfiles_col.count_documents({'client_id': u['_id']})
        elif u.get('role') == ROLE_OPERATOR:
            u['client_count'] = users_collection.count_documents({'role': ROLE_CLIENT, 'created_by': u['_id']})

    return render_template('users.html', users=users, 
                           active_page='users', title='Users')


# ─── Webfiles page (Admin & Operator) ─────────────────────────────────────────
@app.route("/webfiles")
@login_required
@admin_or_operator_only
def webfiles_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        current_uid = session.get('user_id')
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
        else:
            cu = g.get('user') if g and hasattr(g, 'get') else None
            viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT
        
        clients_mock = get_clients_mock(5) if viewer_role != ROLE_CLIENT else []
        return render_template('webfiles.html', webfiles=get_webfiles_mock(15), clients=clients_mock, selected_client='', selected_client_name=None, show_upload=False, active_page='webfiles', title='Webfiles')
    # -----------------------------

    current_uid = session.get('user_id')
    webfiles_col = mongo_db.db['webfiles']
    users_col = mongo_db.db['users']

    # Determine viewer role
    if current_uid == 'admin':
        viewer_role = ROLE_ADMIN
    else:
        cu = users_col.find_one({'_id': ObjectId(current_uid)})
        viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT

    # Build client list for the upload form filter
    if viewer_role == ROLE_ADMIN:
        clients = list(users_col.find({"role": {"$in": [ROLE_OPERATOR, ROLE_CLIENT]}}, {"name": 1, "role": 1}))
    else:
        current_user = users_col.find_one({"_id": ObjectId(current_uid)})
        if current_user and current_user.get("role") == ROLE_OPERATOR:
            # Operators should see their managed clients, not themselves
            clients = list(users_col.find({"created_by": current_uid, "role": ROLE_CLIENT}, {"name": 1, "role": 1}))
        else:
                clients = list(users_col.find({"role": ROLE_CLIENT, "created_by": current_uid}, {"name": 1, "role": 1}))
    for c in clients:
        c['_id'] = str(c['_id'])

    # Optional filter by client
    selected_client = request.args.get('client', '')
    selected_client_name = None

    # Build query
    query = {}
    if viewer_role == ROLE_OPERATOR:
        # For operators, show all files belonging to their managed clients 
        # or any files they uploaded themselves
        managed_client_ids = [c['_id'] for c in clients]
        if selected_client:
            # If a client is selected, ensure it belongs to this operator
            if selected_client in managed_client_ids:
                query['client_id'] = selected_client
                # Get the name for the title display
                sc = users_col.find_one({'_id': ObjectId(selected_client)})
                if sc:
                    selected_client_name = sc.get('name')
            else:
                # Unauthorized access? Show nothing
                query['client_id'] = '___none___'
        else:
            # Combine client-based files and direct uploads
            query['$or'] = [
                {'client_id': {'$in': managed_client_ids}},
                {'uploaded_by': current_uid}
            ]
    elif selected_client:
        # Handle operator filtering for admin
        selected_user = users_col.find_one({"_id": ObjectId(selected_client)})
        if selected_user and selected_user.get("role") == ROLE_OPERATOR:
            # Get all clients managed by this operator
            operator_clients = list(users_col.find({"created_by": selected_client}, {"_id": 1}))
            operator_client_ids = [str(c["_id"]) for c in operator_clients]
            query["client_id"] = {"$in": operator_client_ids}
            selected_client_name = selected_user.get("name") + " (Operator)"
        else:
            # Regular client filter
            query["client_id"] = selected_client
            try:
                sc = users_col.find_one({"_id": ObjectId(selected_client)})
                if sc:
                    selected_client_name = sc.get("name")
            except Exception:
                pass

    files = list(webfiles_col.find(query).sort('uploaded_at', -1))
    for f in files:
        f['_id'] = str(f['_id'])
        # Get center name from client/user document
        if f.get('client_id'):
            try:
                client = users_col.find_one({'_id': ObjectId(f['client_id'])})
                if client:
                    f['center_name'] = client.get('center', '')
            except Exception:
                f['center_name'] = ''
        else:
            f['center_name'] = ''
        
        # Fix Cloudinary URL for PDFs - ensure proper raw/upload URLs for viewing
        if f.get('url') and f.get('doc_type') == 'pdf':
            original_url = f['url']
            # For PDFs, we need to ensure they use raw/upload but can be viewed
            # Let's add a parameter to prevent download
            if 'raw/upload' in original_url and '?' not in original_url:
                # Add parameters to help with viewing
                f['url'] = original_url + '?_ga=2'  # Add parameter to prevent direct download
                # Also update the database to fix permanently
                try:
                    webfiles_col.update_one(
                        {'_id': ObjectId(f['_id'])},
                        {'$set': {'url': f['url']}}
                    )
                except Exception:
                    pass  # If update fails, use fixed URL for this session only

    # Pre-select client if coming from clients page
    show_upload = bool(selected_client)

    return render_template('webfiles.html',
                           webfiles=files,
                           clients=clients,
                           selected_client=selected_client,
                           selected_client_name=selected_client_name,
                           show_upload=show_upload,
                           active_page='webfiles',
                           title='Webfiles')


@app.route("/webfiles/upload", methods=["POST"])
@login_required
def webfiles_upload():
    redirect_url = '/webfiles'
    try:
        current_uid = session.get('user_id')
        
        viewer_role = ROLE_CLIENT
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
        else:
            try:
                cu = mongo_db.db['users'].find_one({'_id': ObjectId(current_uid)})
                if cu:
                    viewer_role = cu.get('role', ROLE_CLIENT)
            except Exception:
                pass
                
        if viewer_role == ROLE_CLIENT:
            redirect_url = '/'
            client_id = current_uid
        else:
            client_id = request.form.get('client_id', '').strip()

        title = request.form.get('title', 'Untitled')
        doc_type = request.form.get('doc_type', 'other')
        purpose = request.form.get('purpose', 'other')
        document = request.files.get('document')

        if not document or not document.filename:
            flash('Please select a file to upload', 'error')
            return redirect(redirect_url)

        if not client_id:
            flash('Please select a client to attach this file to', 'error')
            return redirect(redirect_url)

        # Check document limit (max 4 per user)
        existing_docs_count = mongo_db.db['webfiles'].count_documents({'client_id': client_id})
        if existing_docs_count >= 4:
            flash('Maximum 4 documents can be uploaded per user. Please delete an existing document before uploading a new one.', 'error')
            return redirect(redirect_url)

        # Resolve client name
        client_name = None
        try:
            client_doc = mongo_db.db['users'].find_one({'_id': ObjectId(client_id)})
            if client_doc:
                client_name = client_doc.get('name')
        except Exception:
            pass

        url = None
        try:
            # Determine resource_type
            ext = document.filename.lower() if document.filename else ''
            if ext.endswith('.pdf'):
                resource_type = 'raw'  # PDFs should use 'raw' for proper storage
            elif doc_type == 'image' or any(ext.endswith(e) for e in ['.jpg', '.jpeg', '.png', '.gif', '.webp']):
                resource_type = 'image'
            elif doc_type == 'video':
                resource_type = 'video'
            else:
                resource_type = 'auto'

            result = cloudinary.uploader.upload(document,
                                              folder='IVAC-BD/webfiles',
                                              resource_type=resource_type)
            url = result.get('secure_url')
        except Exception as e:
            logger.error(f"Cloudinary upload error: {e}")
            filename = secure_filename(document.filename)
            upload_dir = os.path.join('static', 'webfiles')
            os.makedirs(upload_dir, exist_ok=True)
            save_path = os.path.join(upload_dir, filename)
            document.save(save_path)
            url = f"/static/webfiles/{filename}"

        mongo_db.db['webfiles'].insert_one({
            'title': title,
            'doc_type': doc_type,
            'purpose': purpose,
            'client_id': client_id,
            'client_name': client_name,
            'url': url,
            'uploaded_by': current_uid,
            'uploaded_at': datetime.utcnow()
        })
        flash('File uploaded successfully!', 'success')
    except Exception as e:
        logger.error(f"Webfiles upload error: {e}")
        flash('Upload failed. Please try again.', 'error')
    
    # Try to redirect back where we came from, fallback to redirect_url
    referer = request.referrer or request.headers.get("Referer")
    if referer:
        return redirect(referer)
    return redirect(redirect_url)


@app.route("/webfiles/view-pdf/<path:pdf_url>")
@login_required
def view_pdf(pdf_url):
    """Serve PDF inline by fetching via Signed URL to avoid 401s and force browser view"""
    try:
        from urllib.parse import unquote
        import requests
        import cloudinary.utils
        
        # 1. Clean and Decode URL
        raw_url = unquote(pdf_url)
        # Strip query parameters (?_ga=2 etc.)
        raw_url = raw_url.split('?')[0]
        
        if 'https:/' in raw_url and 'https://' not in raw_url:
            raw_url = raw_url.replace('https:/', 'https://')
            
        if 'cloudinary.com' not in raw_url:
            return "Unauthorized Source", 403
            
        # 2. Extract Public ID and Resource Type
        # Format: .../res_type/upload/vNNNN/public_id.ext
        import re
        match = re.search(r'/(image|raw)/upload/(?:v\d+/)?(.+)$', raw_url)
        if not match:
             # If we can't parse, try a simple fetch (might 401 but safe)
             response = requests.get(raw_url, stream=True, timeout=10)
        else:
            res_type = match.group(1)
            public_id_with_ext = match.group(2)
            
            # For signing: 'image' usually wants public_id without ext, 'raw' wants it with ext
            public_id = public_id_with_ext
            if res_type == 'image' and '.' in public_id_with_ext:
                public_id = public_id_with_ext.rsplit('.', 1)[0]
                
            # 3. Generate the Signed URL server-side
            signed_url, options = cloudinary.utils.cloudinary_url(
                public_id,
                sign_url=True,
                resource_type=res_type,
                type='upload',
                secure=True
            )
            
            # 4. Fetch the data using the Signed URL
            headers = {'User-Agent': 'Mozilla/5.0'}
            response = requests.get(signed_url, headers=headers, stream=True, timeout=15)
        
        if response.status_code == 200:
            from flask import Response
            # 5. Return with explicit INLINE headers to force browser viewing
            return Response(
                response.content,
                mimetype='application/pdf',
                headers={
                    'Content-Disposition': 'inline; filename="visa_document.pdf"',
                    'Content-Type': 'application/pdf',
                    'Cache-Control': 'no-cache'
                }
            )
        else:
            logger.error(f"Cloudinary Signed Fetch failed: {response.status_code} for URL: {raw_url}")
            return f"Error: Could not retrieve document (Status {response.status_code})", response.status_code
            
    except Exception as e:
        logger.error(f"In-Browser PDF Viewer Error: {str(e)}")
        return f"Viewer Error: {str(e)}", 500


@app.route("/webfiles/delete/<file_id>", methods=["POST"])
@login_required
def webfiles_delete(file_id):
    try:
        current_uid = session.get('user_id')
        
        # Check permissions
        viewer_role = ROLE_CLIENT
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
        else:
            cu = mongo_db.db['users'].find_one({'_id': ObjectId(current_uid)})
            if cu:
                viewer_role = cu.get('role', ROLE_CLIENT)
        
        # Determine if user is allowed to delete this file
        file_doc = mongo_db.db['webfiles'].find_one({'_id': ObjectId(file_id)})
        if not file_doc:
            return jsonify({'success': False, 'error': 'File not found'})
            
        is_allowed = False
        if viewer_role in [ROLE_ADMIN, ROLE_OPERATOR]:
            is_allowed = True
        elif viewer_role == ROLE_CLIENT and str(file_doc.get('client_id')) == current_uid:
            is_allowed = True
            
        if not is_allowed:
            return jsonify({'success': False, 'error': 'Unauthorized to delete this file'}), 403

        mongo_db.db['webfiles'].delete_one({'_id': ObjectId(file_id)})
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ─── Invoices page (Admin & Operator) ─────────────────────────────────────────
@app.route("/invoices")
@login_required
@admin_or_operator_only
def invoices_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        current_uid = session.get('user_id')
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
        else:
            cu = g.get('user') if g and hasattr(g, 'get') else None
            viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT
        
        clients_mock = get_clients_mock(5) if viewer_role != ROLE_CLIENT else []
        return render_template('invoices.html', invoices=[], clients=clients_mock, selected_client='', selected_client_name=None, show_upload=False, active_page='invoices', title='Invoices')
    # -----------------------------

    current_uid = session.get('user_id')
    invoices_col = mongo_db.db['invoices']
    users_col = mongo_db.db['users']

    # Determine viewer role
    if current_uid == 'admin':
        viewer_role = ROLE_ADMIN
    else:
        cu = users_col.find_one({'_id': ObjectId(current_uid)})
        viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT

    # Build client list for the upload form filter
    if viewer_role == ROLE_ADMIN:
        clients = list(users_col.find({'role': ROLE_CLIENT}, {'name': 1}))
    else:
        clients = list(users_col.find({'role': ROLE_CLIENT, 'created_by': current_uid}, {'name': 1}))
    for c in clients:
        c['_id'] = str(c['_id'])

    # Optional filter by client
    selected_client = request.args.get('client', '')
    selected_client_name = None

    # Build query
    query = {}
    if viewer_role == ROLE_OPERATOR:
        query['uploaded_by'] = current_uid
    if selected_client:
        query['client_id'] = selected_client
        # Find client name
        try:
            sc = users_col.find_one({'_id': ObjectId(selected_client)})
            if sc:
                selected_client_name = sc.get('name')
        except Exception:
            pass

    invoices = list(invoices_col.find(query).sort('uploaded_at', DESCENDING))
    for f in invoices:
        f['_id'] = str(f['_id'])

    show_upload = request.args.get('upload') == '1'

    return render_template('invoices.html', 
                           invoices=invoices, 
                           clients=clients,
                           selected_client=selected_client,
                           selected_client_name=selected_client_name,
                           show_upload=show_upload,
                           active_page='invoices', 
                           title='Invoices')

@app.route("/invoices/upload", methods=["POST"])
@login_required
@admin_or_operator_only
def invoices_upload():
    redirect_url = request.referrer or url_for('invoices_page')
    try:
        current_uid = session.get('user_id')
        title = request.form.get('title', '').strip()
        doc_type = request.form.get('doc_type', 'other')
        amount_str = request.form.get('amount', '').strip()
        client_id = request.form.get('client_id')
        
        amount = None
        if amount_str:
            try:
                amount = float(amount_str)
            except ValueError:
                pass

        document = request.files.get('document')

        if not document or not document.filename:
            flash('Please select a file to upload', 'error')
            return redirect(redirect_url)

        if not client_id:
            flash('Please select a client to attach this invoice to', 'error')
            return redirect(redirect_url)

        # Resolve client name
        client_name = None
        try:
            client_doc = mongo_db.db['users'].find_one({'_id': ObjectId(client_id)})
            if client_doc:
                client_name = client_doc.get('name')
        except Exception:
            pass

        url = None
        try:
            resource_type = 'auto'
            if doc_type == 'image':
                resource_type = 'image'
            else:
                resource_type = 'raw'

            result = cloudinary.uploader.upload(document,
                                              folder='IVAC-BD/invoices',
                                              resource_type=resource_type)
            url = result.get('secure_url')
        except Exception as e:
            logger.error(f"Cloudinary upload error: {e}")
            filename = secure_filename(document.filename)
            upload_dir = os.path.join('static', 'invoices')
            os.makedirs(upload_dir, exist_ok=True)
            save_path = os.path.join(upload_dir, filename)
            document.save(save_path)
            url = f"/static/invoices/{filename}"

        mongo_db.db['invoices'].insert_one({
            'title': title,
            'doc_type': doc_type,
            'amount': amount,
            'client_id': client_id,
            'client_name': client_name,
            'url': url,
            'uploaded_by': current_uid,
            'uploaded_at': datetime.utcnow()
        })
        flash('Invoice uploaded successfully!', 'success')
    except Exception as e:
        logger.error(f"Invoice upload error: {e}")
        flash('Upload failed. Please try again.', 'error')
    return redirect(redirect_url)


@app.route("/invoices/delete/<file_id>", methods=["POST"])
@login_required
@admin_or_operator_only
def invoices_delete(file_id):
    try:
        mongo_db.db['invoices'].delete_one({'_id': ObjectId(file_id)})
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ─── Appointment page (Client only) ───────────────────────────────────────────
@app.route('/appointment')
@login_required
def appointment_page():
    users_collection = mongo_db.db['users']
    ivac_files_col = mongo_db.db['ivac_files']
    current_uid = session.get('user_id')
    current_user = g.get('user')
    
    # Aggregation result
    all_grouped_data = [] # List of {'operator': ..., 'clients': [...]}
    
    if current_uid == 'admin' or (current_user and current_user.get('role') == ROLE_ADMIN):
        # Admin: Group by Operator
        operators = list(users_collection.find({'role': ROLE_OPERATOR}))
        # Also get "unassigned" clients or admin-created clients
        operators.append({'_id': 'admin', 'name': 'Admins/System'})
        
        for op in operators:
            op_id = str(op['_id'])
            clients = list(users_collection.find({'role': ROLE_CLIENT, 'created_by': op_id}))
            
            enriched_clients = []
            for client in clients:
                client['_id'] = str(client['_id'])
                # Get files for this client
                files = list(ivac_files_col.find({'client_id': client['_id']}).sort('updated_at', -1))
                for f in files:
                    f['_id'] = str(f['_id'])
                    f['appointment'] = mongo_db.db['appointments'].find_one({'ivac_file_number': f['ivac_file_number']}) or {}
                    f['webfiles'] = list(mongo_db.db['webfiles'].find({'ivac_file_number': f['ivac_file_number']}))
                
                client['all_files'] = files
                client['summary_status'] = files[0]['appointment'].get('status', 'Pending') if files else 'No Files'
                enriched_clients.append(client)
            
            if enriched_clients:
                all_grouped_data.append({
                    'operator_name': op.get('name'),
                    'clients': enriched_clients
                })
                
    elif current_user.get('role') == ROLE_OPERATOR:
        # Operator: Just their clients
        clients = list(users_collection.find({'role': ROLE_CLIENT, 'created_by': current_uid}))
        enriched_clients = []
        for client in clients:
            client['_id'] = str(client['_id'])
            files = list(ivac_files_col.find({'client_id': client['_id']}).sort('updated_at', -1))
            for f in files:
                f['_id'] = str(f['_id'])
                f['appointment'] = mongo_db.db['appointments'].find_one({'ivac_file_number': f['ivac_file_number']}) or {}
                f['webfiles'] = list(mongo_db.db['webfiles'].find({'ivac_file_number': f['ivac_file_number']}))
            client['all_files'] = files
            client['summary_status'] = files[0]['appointment'].get('status', 'Pending') if files else 'No Files'
            enriched_clients.append(client)
            
        all_grouped_data.append({
            'operator_name': current_user.get('name'),
            'clients': enriched_clients
        })
        
    else:
        # Single Client View
        client = users_collection.find_one({'_id': ObjectId(current_uid)})
        if client:
            client['_id'] = str(client['_id'])
            files = list(ivac_files_col.find({'client_id': client['_id']}).sort('updated_at', -1))
            for f in files:
                f['_id'] = str(f['_id'])
                f['appointment'] = mongo_db.db['appointments'].find_one({'ivac_file_number': f['ivac_file_number']}) or {}
                f['webfiles'] = list(mongo_db.db['webfiles'].find({'ivac_file_number': f['ivac_file_number']}))
            client['all_files'] = files
            client['summary_status'] = files[0]['appointment'].get('status', 'Pending') if files else 'No Files'
            
            all_grouped_data.append({
                'operator_name': 'Self',
                'clients': [client]
            })

    return render_template('appointment.html',
                           grouped_data=all_grouped_data,
                           active_page='appointment',
                           title='Appointments & Files')


# ─── Delete Appointment/File ───────────────────────────────────────────
@app.route('/appointment/delete/<file_id>')
@login_required
def delete_ivac_file(file_id):
    try:
        ivac_files_col = mongo_db.db['ivac_files']
        appointments_col = mongo_db.db['appointments']
        webfiles_col = mongo_db.db['webfiles']
        
        # Find the record to get the file number for cascading delete
        file_data = ivac_files_col.find_one({'_id': ObjectId(file_id)})
        if not file_data:
            flash(get_translation('Record not found'), 'error')
            return redirect(url_for('appointment_page'))
            
        file_num = file_data.get('ivac_file_number')
        
        # Atomic deletions across collections
        ivac_files_col.delete_one({'_id': ObjectId(file_id)})
        if file_num:
            appointments_col.delete_many({'ivac_file_number': file_num})
            webfiles_col.delete_many({'ivac_file_number': file_num})
            
        flash(get_translation('File and its history deleted successfully'), 'success')
    except Exception as e:
        flash(f'Delete Error: {str(e)}', 'error')
        
    return redirect(url_for('appointment_page'))


# ─── Payments page (Admin & Operator) ─────────────────────────────────────────
@app.route("/payments")
@login_required
@admin_or_operator_only
def payments_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        return render_template('payments.html', payments=get_payments_mock(15), clients=get_clients_mock(5), total_revenue="45,000", pending_count=3, month_count=8, current_month=datetime.utcnow().strftime('%B %Y'), active_page='payments', title='Payments Revenue')
    # -----------------------------

    users_collection = mongo_db.db['users']
    payments_collection = mongo_db.db['payments']
    current_uid = session.get('user_id')

    # Determine role to filter payments
    if current_uid == 'admin':
        viewer_role = ROLE_ADMIN
        payments = list(payments_collection.find().sort('date', -1))
        # Admin can add payment for any client
        clients = list(users_collection.find({'role': ROLE_CLIENT}))
    else:
        current_user = users_collection.find_one({'_id': ObjectId(current_uid)})
        viewer_role = current_user.get('role', ROLE_CLIENT) if current_user else ROLE_CLIENT
        
        # Operators see payments for their clients
        # And can add payments for their clients
        my_clients = list(users_collection.find({'role': ROLE_CLIENT, 'created_by': current_uid}))
        client_ids = [str(c['_id']) for c in my_clients]
        payments = list(payments_collection.find({'client_id': {'$in': client_ids}}).sort('date', -1))
        clients = my_clients

    # Enrich payment data with names
    total_revenue = 0
    pending_count = 0
    month_count = 0
    current_month = datetime.utcnow().strftime('%Y-%m')

    for p in payments:
        total_revenue += float(p.get('amount', 0))
        if p.get('status') == 'Pending':
            pending_count += 1
        if p.get('date').strftime('%Y-%m') == current_month:
            month_count += 1
            
        # Resolve client name
        cid = p.get('client_id')
        cname = "Unknown"
        cemail = ""
        try:
            u = users_collection.find_one({'_id': ObjectId(cid)})
            if u:
                cname = u.get('name', 'Unknown')
                cemail = u.get('email', '')
        except:
            pass
        p['client_name'] = cname
        p['client_email'] = cemail
        
        # Resolve uploader name
        uid = p.get('created_by')
        uname = "System"
        try:
            if uid == 'admin':
                uname = "Admin"
            else:
                u = users_collection.find_one({'_id': ObjectId(uid)})
                if u:
                    uname = u.get('name')
        except:
            pass
        p['uploader_name'] = uname

    return render_template('payments.html', 
                           payments=payments, 
                           clients=clients,
                           total_revenue="{:,.2f}".format(total_revenue),
                           pending_count=pending_count,
                           month_count=month_count,
                           active_page='payments', 
                           title='Payments')


@app.route("/payments/add", methods=["POST"])
@login_required
@admin_or_operator_only
def payments_add():
    try:
        client_id = request.form.get('client_id')
        amount = float(request.form.get('amount', 0))
        currency = request.form.get('currency', 'BDT')
        method = request.form.get('method', 'Cash')
        status = request.form.get('status', 'Paid')
        description = request.form.get('description', '')
        current_uid = session.get('user_id')

        if not client_id or amount <= 0:
            flash('Invalid client or amount', 'error')
            return redirect('/payments')

        mongo_db.db['payments'].insert_one({
            'client_id': client_id,
            'amount': amount,
            'currency': currency,
            'method': method,
            'status': status,
            'description': description,
            'date': datetime.utcnow(),
            'created_by': current_uid
        })
        flash('Payment recorded successfully', 'success')
    except Exception as e:
        logger.error(f"Payment add error: {e}")
        flash('Error adding payment', 'error')
    
    return redirect('/payments')


# ─── Monitor page (Admin & Operator) ──────────────────────────────────────────
@app.route("/monitor")
@login_required
@admin_or_operator_only
def monitor_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        mock_proxies = [{"ip": f"192.168.1.{i}", "port": 8080, "status": "active", "latency": random.randint(10, 500)} for i in range(1, 11)]
        return render_template('monitor.html', proxies=mock_proxies, last_verified=datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'), active_page='monitor', title='IVAC Monitor')
    # -----------------------------

    proxies = proxy_manager.load_paid_proxies()
    
    # Check DB Connection
    db_connected = False
    try:
        if mongo_db.db.command('ping'):
            db_connected = True
    except Exception as e:
        logger.error(f"Database connection error: {e}")

    # Set last verified time (we check them real-time via the button, so we can just set it to 'N/A' or 'Live Check Available')
    last_verified = 'Live Check Available'

    return render_template('monitor.html', 
                           proxies=proxies,
                           last_verified=last_verified,
                           db_connected=db_connected,
                           active_page='monitor', 
                           title='IVAC Monitor')


# ─── All Appointments page (Admin & Operator) ─────────────────────────────────
@app.route("/all_appointments")
@login_required
@admin_or_operator_only
def all_appointments_page():
    # --- DEVELOPMENT MODE MOCK ---
    if os.getenv('mode', 'production').strip('"\'').lower() == 'development':
        return render_template('all_appointments.html', appointments=get_appointments_mock(25), active_page='all_appointments', title='All Appointments')
    # -----------------------------

    users_collection = mongo_db.db['users']
    appt_collection = mongo_db.db['appointments']
    current_uid = session.get('user_id')
    
    query = {}
    if current_uid != 'admin':
        # Operators see appointments for their clients only
        my_clients = list(users_collection.find({'role': ROLE_CLIENT, 'created_by': current_uid}))
        client_ids = [str(c['_id']) for c in my_clients]
        query = {'client_id': {'$in': client_ids}}

    appointments = list(appt_collection.find(query).sort('date', -1))

    # Join with user data
    for appt in appointments:
        cid = appt.get('client_id')
        cname = "Unknown"
        cemail = ""
        try:
            u = users_collection.find_one({'_id': ObjectId(cid)})
            if u:
                cname = u.get('name', 'Unknown')
                cemail = u.get('email', '')
        except:
            pass
        appt['client_name'] = cname
        appt['client_email'] = cemail
        
        # Determine status (simplified logic if not present)
        if 'status' not in appt:
            appt['status'] = 'Pending'

    return render_template('all_appointments.html', 
                           appointments=appointments,
                           active_page='all_appointments', 
                           title='All Appointments')


@app.route("/user")

@login_required
@admin_or_operator_only
def user_page():
    users_collection = mongo_db.db['users']
    current_uid = session.get('user_id')

    if current_uid == 'admin':
        # Hardcoded admin: sees all users
        users = list(users_collection.find())
        viewer_role = ROLE_ADMIN
    else:
        current_user = users_collection.find_one({'_id': ObjectId(current_uid)})
        viewer_role = current_user.get('role', ROLE_CLIENT) if current_user else ROLE_CLIENT

        if viewer_role == ROLE_ADMIN:
            # DB admin: sees all users
            users = list(users_collection.find())
        elif viewer_role == ROLE_OPERATOR:
            # Operator: sees only clients they created
            users = list(users_collection.find({'created_by': current_uid, 'role': ROLE_CLIENT}))
        else:
            return redirect(url_for('user_profile'))

    for u in users:
        u['_id'] = str(u['_id'])
        u.setdefault('profile_pic', '/static/assets/images/default-profile.png')
        if not u['profile_pic'] or not (u['profile_pic'].startswith('/static/') or u['profile_pic'].startswith('http')):
            u['profile_pic'] = '/static/assets/images/default-profile.png'
        # Attach role label
        u['role_name'] = ROLE_NAMES.get(u.get('role'), 'Unknown')

    return render_template('user.html',
                           active_page='user',
                           title='User Management',
                           user=g.get('user'),
                           users=users,
                           viewer_role=viewer_role)

@app.route('/user/<user_id>')
@login_required
def view_user(user_id):
    current_uid = session.get('user_id')
    
    # Special case for admin user
    if user_id == 'admin':
        user = {
            '_id': 'admin',
            'name': 'Admin',
            'email': USERNAME,
            'role': 1,
            'status': 'Active',
            'profile_pic': '/static/assets/images/default-profile.png',
            'created_at': datetime.utcnow()
        }
        return render_template('view_user.html', user=user, title='User Details', active_page='user',
                               user_docs=[], is_own_profile=False)
    
    # Get current user info
    user_collection = mongo_db.db['users']
    current_user = None
    
    # Don't try to convert 'admin' to ObjectId
    if current_uid != 'admin':
        try:
            current_user = user_collection.find_one({'_id': ObjectId(current_uid)})
        except:
            current_user = None
    
    # Access control check
    can_view = False
    
    # Admin can view anyone
    if current_uid == 'admin' or (current_user and current_user.get('role') == 1):
        can_view = True
    # User can view their own profile
    elif current_uid == user_id:
        can_view = True
    # Operator can view their assigned clients
    elif current_user and current_user.get('role') == 2:  # ROLE_OPERATOR
        try:
            target_user = user_collection.find_one({'_id': ObjectId(user_id)})
            if target_user and target_user.get('created_by') == current_uid:
                can_view = True
        except:
            pass  # Invalid user_id, will be handled below
    
    if not can_view:
        flash('Access denied. You can only view your own profile or your assigned clients.', 'error')
        return redirect(url_for('user_profile'))
    
    # Regular user case
    user = mongo_db.db['users'].find_one({'_id': ObjectId(user_id)})
    if not user:
        flash('User not found', 'error')
        return redirect('/user')
    
    # Convert ObjectId to string for template
    user['_id'] = str(user['_id'])
    
    # Check if viewing own profile and set a flag for template
    is_own_profile = current_uid == user_id
    
    # Fetch documents uploaded by this client
    user_docs = []
    try:
        user_docs = list(mongo_db.db['webfiles'].find(
            {'client_id': user_id},
            {'title': 1, 'doc_type': 1, 'url': 1, 'uploaded_at': 1, 'purpose': 1}
        ).sort('uploaded_at', -1))
        for d in user_docs:
            d['_id'] = str(d['_id'])
    except Exception as e:
        logger.error(f"Error fetching user docs for view_user: {e}")

    # Fetch IVAC information for this user grouped by file number
    ivac_records_by_file = {}
    all_ivac_files = []
    try:
        # Look up IVAC records for this user
        ivac_records = list(mongo_db.db['ivac_files'].find({'client_id': user_id}))
        
        if ivac_records:
            # Group records by file number
            for record in ivac_records:
                file_number = record.get('ivac_file_number')
                if file_number:
                    ivac_records_by_file[file_number] = {
                        'ivac_file_number': file_number,
                        'phone_number': record.get('phone_number', ''),
                        'portal_password': record.get('portal_password', ''),
                        'priority': record.get('priority', 'normal'),
                        'payment_method': record.get('payment_method', ''),
                        'card_number': record.get('card_number', ''),
                        'card_expiry': record.get('card_expiry', ''),
                        'card_cvv': record.get('card_cvv', ''),
                        'mobile_bank_provider': record.get('mobile_bank_provider', ''),
                        'mobile_bank_number': record.get('mobile_bank_number', ''),
                        'mobile_bank_password': record.get('mobile_bank_password', ''),
                        'created_at': record.get('created_at')
                    }
            
            # Fetch all IVAC documents grouped by file number
            ivac_file_numbers = list(ivac_records_by_file.keys())
            if ivac_file_numbers:
                all_ivac_files = list(mongo_db.db['webfiles'].find(
                    {'ivac_file_number': {'$in': ivac_file_numbers}},
                    {'title': 1, 'doc_type': 1, 'url': 1, 'file_url': 1, 'file_type': 1, 'uploaded_at': 1, 'purpose': 1, 'ivac_file_number': 1}
                ).sort('uploaded_at', -1))
                for f in all_ivac_files:
                    f['_id'] = str(f['_id'])
                    
    except Exception as e:
        logger.error(f"Error fetching IVAC info for view_user: {e}")

    return render_template('view_user.html', 
                          user=user, 
                          title='User Details', 
                          active_page='user', 
                          is_own_profile=is_own_profile,
                          user_docs=user_docs,
                          ivac_records_by_file=ivac_records_by_file,
                          ivac_files=all_ivac_files)

@app.route('/user/delete/<user_id>', methods=['POST'])
@login_required
@admin_or_operator_only
def delete_user(user_id):
    users_collection = mongo_db.db['users']
    target = users_collection.find_one({'_id': ObjectId(user_id)})
    if not target:
        return jsonify({'success': False, 'error': 'User not found'}), 404

    current_uid = session.get('user_id')
    # Operators can only delete their own clients
    if current_uid != 'admin':
        current_user = users_collection.find_one({'_id': ObjectId(current_uid)})
        if current_user and current_user.get('role') == ROLE_OPERATOR:
            if target.get('created_by') != current_uid:
                return jsonify({'success': False, 'error': 'Access denied'}), 403

    result = users_collection.delete_one({'_id': ObjectId(user_id)})
    if result.deleted_count == 1:
        return jsonify({'success': True})
    return jsonify({'success': False, 'error': 'Delete failed'}), 500

@app.route("/user/edit/<user_id>", methods=["GET", "POST"])
@login_required
@admin_or_operator_only
def edit_user(user_id):
    users_collection = mongo_db.db['users']
    target = users_collection.find_one({'_id': ObjectId(user_id)})
    if not target:
        flash('User not found', 'error')
        return redirect('/user')

    current_uid = session.get('user_id')
    # Determine viewer role
    if current_uid == 'admin':
        viewer_role = ROLE_ADMIN
    else:
        cu = users_collection.find_one({'_id': ObjectId(current_uid)})
        viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT
        # Operator can only edit their own clients
        if viewer_role == ROLE_OPERATOR and target.get('created_by') != current_uid:
            flash('Access denied.', 'error')
            return redirect('/user')

    if request.method == 'POST':
        name = request.form.get("name")
        email = request.form.get("email")
        status = request.form.get("status")
        new_password = request.form.get("password")
        confirm_password = request.form.get("confirm_password")
        profile_pic = request.files.get("profile_pic")

        # Only admin can change role
        if viewer_role == ROLE_ADMIN:
            role_val = int(request.form.get("role", target.get('role', ROLE_CLIENT)))
        else:
            role_val = target.get('role', ROLE_CLIENT)  # Operator cannot change role

        phone = request.form.get("phone")
        business_name = request.form.get("business_name")
        center = request.form.get("center")
        priority = request.form.get("priority", "normal")
        
        # Files
        business_doc = request.files.get("business_doc")
        business_selfi = request.files.get("business_selfi")

        update_data = {
            'name': name, 
            'email': email, 
            'role': role_val, 
            'status': status, 
            'priority': priority,
            'phone': phone,
            'business_name': business_name,
            'center': center
        }

        if business_doc and business_doc.filename:
            doc_url = upload_to_cloudinary(business_doc, folder='IVAC-BD/business_docs', resource_type='auto')
            if doc_url:
                update_data['business_doc'] = doc_url

        if business_selfi and business_selfi.filename:
            selfi_url = upload_to_cloudinary(business_selfi, folder='IVAC-BD/business_selfis', resource_type='image')
            if selfi_url:
                update_data['business_selfi'] = selfi_url

        if new_password:
            if new_password != confirm_password:
                flash('Passwords do not match.', 'error')
                return render_template('edit_user.html', user=target, title='Edit User',
                                       active_page='user', viewer_role=viewer_role)
            is_valid, msg = validate_password(new_password)
            if not is_valid:
                flash(f'Password validation failed: {msg}', 'error')
                return render_template('edit_user.html', user=target, title='Edit User',
                                       active_page='user', viewer_role=viewer_role)
            update_data['password'] = generate_password_hash(new_password)

        if profile_pic and profile_pic.filename:
            # Upload to Cloudinary
            pic_url = upload_to_cloudinary(profile_pic, folder='IVAC-BD/profile_pics', resource_type='image')
            if pic_url:
                update_data['profile_pic'] = pic_url
            else:
                # Fallback: local save
                filename = secure_filename(profile_pic.filename)
                upload_dir = os.path.join('static', 'profile_pics')
                os.makedirs(upload_dir, exist_ok=True)
                profile_pic.save(os.path.join(upload_dir, filename))
                update_data['profile_pic'] = f"/static/profile_pics/{filename}"

        users_collection.update_one({'_id': ObjectId(user_id)}, {'$set': update_data})

        # Handle IVAC record updates
        for key in request.form:
            if key.startswith('ivac_phone_'):
                rec_id = key.replace('ivac_phone_', '')
                ivac_update = {
                    'phone_number': request.form.get(f'ivac_phone_{rec_id}'),
                    'portal_password': request.form.get(f'ivac_pass_{rec_id}'),
                    'priority': request.form.get(f'ivac_priority_{rec_id}'),
                    'payment_method': request.form.get(f'ivac_payment_{rec_id}'),
                    'card_number': request.form.get(f'ivac_card_num_{rec_id}'),
                    'card_expiry': request.form.get(f'ivac_card_exp_{rec_id}'),
                    'mobile_bank_provider': request.form.get(f'ivac_mob_provider_{rec_id}'),
                    'mobile_bank_number': request.form.get(f'ivac_mob_num_{rec_id}')
                }
                try:
                    mongo_db.db['ivac_files'].update_one({'_id': ObjectId(rec_id)}, {'$set': ivac_update})
                    
                    # Handle PDF Webfile uploads for this record
                    rec = mongo_db.db['ivac_files'].find_one({'_id': ObjectId(rec_id)})
                    if rec:
                        file_num = rec.get('ivac_file_number')
                        for type_key in ['primary', 'attendant1', 'attendant2', 'attendant3']:
                            pdf_file = request.files.get(f'file_{type_key}_{rec_id}')
                            if pdf_file and pdf_file.filename:
                                pdf_url = cloudinary.uploader.upload(
                                    pdf_file, 
                                    folder='IVAC-BD/webfiles', 
                                    resource_type='raw', 
                                    type='upload',
                                    access_mode='public'
                                ).get('secure_url')
                                if pdf_url:
                                    # Find if there's an existing file to update
                                    existing_query = {
                                        'client_id': user_id,
                                        'ivac_file_number': file_num,
                                        '$or': [
                                            {'file_type': type_key},
                                            {
                                                'file_type': None,
                                                'title': {'$regex': type_key, '$options': 'i'}
                                            }
                                        ]
                                    }
                                    
                                    # Special case for attendant/attendent spelling
                                    if 'attendant' in type_key:
                                        alt_type = type_key.replace('ant', 'ent')
                                        existing_query['$or'].append({'title': {'$regex': alt_type, '$options': 'i'}})

                                    # Define standardized titles
                                    standard_titles = {
                                        'primary': 'Primary Webfile',
                                        'attendant1': 'Attendent 1 Webfile',
                                        'attendant2': 'Attendent 2 Webfile',
                                        'attendant3': 'Attendent 3 Webfile'
                                    }
                                    title = standard_titles.get(type_key, f"{type_key.title()} Webfile")

                                    mongo_db.db['webfiles'].update_one(
                                        existing_query,
                                        {
                                            '$set': {
                                                'title': title,
                                                'doc_type': 'pdf',
                                                'file_url': pdf_url,
                                                'url': pdf_url, # Set both for consistency
                                                'file_type': type_key,
                                                'updated_at': datetime.utcnow()
                                            },
                                            '$setOnInsert': {
                                                'client_id': user_id,
                                                'ivac_file_number': file_num,
                                                'client_name': target.get('name', 'Unknown'),
                                                'created_at': datetime.utcnow()
                                            }
                                        },
                                        upsert=True
                                    )
                except Exception as e:
                    logger.error(f"Error updating ivac record {rec_id}: {e}")

        flash('Client updated successfully', 'success')
        return redirect('/clients')

    # Fetch IVAC records and webfiles for this user
    ivac_records = list(mongo_db.db['ivac_files'].find({'client_id': user_id}))
    user_docs = list(mongo_db.db['webfiles'].find({'client_id': user_id}))
    
    for r in ivac_records:
        r['_id'] = str(r['_id'])
    
    for d in user_docs:
        d['_id'] = str(d['_id'])

    target['_id'] = str(target['_id'])
    return render_template('edit_user.html', user=target, title='Edit User',
                           active_page='user', viewer_role=viewer_role,
                           ivac_records=ivac_records, user_docs=user_docs)

@app.route('/api/analyze', methods=['POST'])
def analyze_text():
    try:
        data = request.get_json()
        text = data.get('text', '')
        
        if not text:
            return jsonify({'error': 'No text provided'}), 400

        logger.info("Starting AI analysis")
        analysis_result = openrouter_service.analyze_content(text)
        
        if not analysis_result.get('success', False):
            error_msg = analysis_result.get('error', 'Unknown error occurred')
            logger.error(f"AI Analysis failed: {error_msg}")
            return jsonify({
                'success': False,
                'error': error_msg
            }), 500

        logger.info("AI analysis completed successfully")
        return jsonify({
            'success': True,
            'analysis': {
                'document_overview': analysis_result['analysis']['document_structure'],
                'content_structure': analysis_result['analysis']['content_analysis'],
                'detected_tables': analysis_result['analysis']['extracted_elements']['tables'],
                'detected_lists': analysis_result['analysis']['extracted_elements']['lists']
            }
        })
        
    except Exception as e:
        logger.error(f"Error in analyze_text: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route("/add_user", methods=["POST"])
@login_required
@admin_or_operator_only
def add_user():
    try:
        name = request.form.get("name")
        email = request.form.get("email")
        dial_code = request.form.get("dial_code", "880")
        phone = request.form.get("phone") # This is now the raw phone number
        business_name = request.form.get("business_name")
        center = request.form.get("center")
        password = request.form.get("password")
        status = request.form.get("status")
        
        # Files
        profile_pic = request.files.get("profile_pic")
        business_doc = request.files.get("business_doc")
        business_selfie = request.files.get("business_selfie")

        current_uid = session.get('user_id')
        users_collection = mongo_db.db['users']

        # Determine viewer role
        if current_uid == 'admin':
            viewer_role = ROLE_ADMIN
            creator_id = None
            creator_name = 'Admin'
        else:
            cu = users_collection.find_one({'_id': ObjectId(current_uid)})
            viewer_role = cu.get('role', ROLE_CLIENT) if cu else ROLE_CLIENT
            creator_id = current_uid
            creator_name = cu.get('name', '') if cu else ''

        # Role assignment: Admin picks any role; Operator always creates Client
        if viewer_role == ROLE_ADMIN:
            role_str = request.form.get("role", "Client")
            role_mapping = {'Admin': ROLE_ADMIN, 'Operator': ROLE_OPERATOR, 'Client': ROLE_CLIENT}
            role_id = role_mapping.get(role_str, ROLE_CLIENT)
        else:
            role_id = ROLE_CLIENT  # Operators can only create clients

        if not all([name, email, status]):
            flash('Please fill all required fields', 'error')
            return redirect("/clients?open_modal=addClientModal")

        existing_email = users_collection.find_one({'email': email})
        if existing_email:
            flash('This email is already in use', 'error')
            return redirect("/clients?open_modal=addClientModal")

        existing_phone = users_collection.find_one({'phone': phone})
        if existing_phone:
            flash('This phone number is already in use', 'error')
            return redirect("/clients?open_modal=addClientModal")

        if password:
            is_valid, msg = validate_password(password)
            if not is_valid:
                flash(f'Password validation failed: {msg}', 'error')
                return redirect("/clients?open_modal=addClientModal")
        else:
            import secrets
            password = secrets.token_urlsafe(16)

        # Upload files to Cloudinary
        profile_pic_url = None
        if profile_pic and profile_pic.filename:
            profile_pic_url = upload_to_cloudinary(profile_pic, folder='IVAC-BD/profile_pics', resource_type='image')

        business_doc_url = None
        if business_doc and business_doc.filename:
            business_doc_url = upload_to_cloudinary(business_doc, folder='IVAC-BD/documents', resource_type='auto')

        business_selfie_url = None
        if business_selfie and business_selfie.filename:
            business_selfie_url = upload_to_cloudinary(business_selfie, folder='IVAC-BD/selfies', resource_type='image')

        user_data = {
            'name': name,
            'email': email,
            'phone': phone,
            'dial_code': dial_code,
            'password': generate_password_hash(password),
            'role': role_id,
            'status': status,
            'business_name': business_name,
            'center': center,
            'business_doc': business_doc_url,
            'business_selfie': business_selfie_url,
            'profile_pic': profile_pic_url or business_selfie_url, # Fallback to selfie if no specific pic
            'created_by': creator_id,
            'created_by_name': creator_name,
            'created_at': datetime.utcnow(),
            'intro_tour_status': {'analysis': 0, 'history': 0, 'historyView': 0}
        }

        result = users_collection.insert_one(user_data)
        if result.inserted_id:
            flash('User added successfully!', 'success')
        else:
            flash('Failed to add user', 'error')
        # Redirect back to referring page or a sensible default
        referer = request.referrer or "/clients"
        return redirect(referer)

    except Exception as e:
        logger.error(f"Error adding user: {str(e)}")
        flash('An error occurred while adding user', 'error')
        referer = request.referrer or "/clients"
        return redirect(referer)

@app.route('/user/toggle_status/<user_id>', methods=['POST'])
@login_required
@admin_only
def toggle_user_status(user_id):
    try:
        data = request.get_json()
        new_status = data.get('status')
        print(f"Updating status for user {user_id} to {new_status}")

        if new_status not in ['Active', 'Inactive']:
            return jsonify({'success': False, 'error': 'Invalid status'}), 400

        result = mongo_db.db['users'].update_one(
            {'_id': ObjectId(user_id)},
            {'$set': {'status': new_status}}
        )

        if result.modified_count == 1:
            print("Status updated in DB ✅")
            return jsonify({'success': True})
        else:
            print("No changes made to DB ❌")
            return jsonify({'success': False, 'error': 'User not found or status unchanged'}), 404

    except Exception as e:
        print(f"Error in toggle_user_status: {str(e)}")
        return jsonify({'success': False, 'error': 'Server error'}), 500

@app.route('/api/analyze-content', methods=['POST'])
def analyze_content():
    try:
        data = request.json
        content = data.get('content')
        content_type = data.get('type', 'text')
        page = data.get('page')

        if not content:
            return jsonify({'success': False, 'error': 'No content provided'}), 400

        # Initialize analysis result structure
        analysis = {
            'missing_content': {
                'text': '',
                'tables': [],
                'lists': []
            }
        }

        # Enhanced table detection pattern
        table_patterns = [
            # Pattern 1: Classic ASCII table with +/- borders
            r'\+[-+]+\+\n((?:\|[^|]+\|(?:\n|$))+)', 
            # Pattern 2: Tabular content with consistent spacing
            r'(?:\s*\|\s*(?:[^|]+\s*\|){2,}\s*\n){2,}', 
            # Pattern 3: Table-like structure with fixed-width columns
            r'(?:\s*\w+(?:\s{2,}\w+){2,}\s*\n){2,}'
        ]

        # Process tables
        for pattern in table_patterns:
            tables = re.finditer(pattern, content, re.MULTILINE)
            for table in tables:
                table_content = table.group(0).strip()
                rows = [row.strip() for row in table_content.split('\n') if row.strip()]
                
                if len(rows) < 2:  # Skip if not enough rows
                    continue

                # Process cells and detect column alignment
                processed_rows = []
                max_cols = 0
                
                for row in rows:
                    # Clean up the row and split into cells
                    cells = [cell.strip() for cell in row.split('|') if cell.strip()]
                    max_cols = max(max_cols, len(cells))
                    processed_rows.append(cells)

                # Skip if table structure is invalid
                if max_cols < 2:
                    continue

                # Format as markdown table with proper alignment
                formatted_table = []
                
                # Headers
                headers = processed_rows[0]
                header_row = ' | '.join(headers)
                formatted_table.append(header_row)

                # Separator with alignment
                separators = []
                for cell in headers:
                    if cell.replace('.', '').isdigit():
                        separators.append(':---:')  # Center align numbers
                    else:
                        separators.append('---')  # Left align text
                formatted_table.append(' | '.join(separators))

                # Data rows
                for row in processed_rows[1:]:
                    while len(row) < max_cols:
                        row.append('')
                    formatted_table.append(' | '.join(row))

                markdown_table = '\n'.join(formatted_table)
                
                # Add to analysis results
                analysis['missing_content']['tables'].append({
                    'content': markdown_table,
                    'title': f'Table {len(analysis["missing_content"]["tables"]) + 1}',
                    'rows': len(processed_rows),
                    'columns': max_cols
                })

        # Store formatted text content
        analysis['missing_content']['text'] = content

        return jsonify({
            'success': True,
            'analysis': analysis
        })

    except Exception as e:
        app.logger.error(f"Error in analyze_content: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/analyze-full-content', methods=['POST'])
async def analyze_full_content():
    try:
        data = request.get_json()
        if not data or 'content' not in data:
            return jsonify({'error': 'No content provided'}), 400
            
        content = data.get('content')
        tables = data.get('tables', [])

        # Process the full document content
        analysis = await openrouter_service.analyze_full_document(content, tables)
        
        if analysis.get('status') == 'error':
            logger.error(f"AI Analysis Error: {analysis.get('content')}")
            return jsonify({
                'success': False,
                'error': analysis.get('content', 'Analysis failed')
            }), 500
            
        return jsonify({
            'success': True,
            'analysis': analysis
        })
        
    except Exception as e:
        logger.error(f"Full content analysis error: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/analyze', methods=['POST'])
def analyze_document_text():
    try:
        data = request.get_json()
        content = data.get('content')
        tables = data.get('tables', None)
        
        if not content:
            return jsonify({'error': 'No content provided'}), 400
            
        # Use OpenRouter service instead of Gemini
        analysis = openrouter_service.analyze_content(content)
        
        return jsonify(analysis)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Resource not found'}), 404

@app.errorhandler(500)
def server_error(error):
    return jsonify({'error': 'Internal server error'}), 500

@app.route('/search')
@login_required
def search_page():
    return render_template('search.html', active_page='search', title='Search', user=g.get('user'))

@app.route('/api/search', methods=['GET'])
@login_required
def search_content():
    query = request.args.get('q', '')
    page = int(request.args.get('page', 1))
    category = request.args.get('category', 'all')
    items_per_page = 10

    try:
        search_query = {}
        if query:
            if category == 'text':
                search_query['pages.text'] = {'$regex': query, '$options': 'i'}
            elif category == 'images':
                search_query['images.extracted_text'] = {'$regex': query, '$options': 'i'}
            elif category == 'tables':
                search_query['tables.table_data'] = {'$regex': query, '$options': 'i'}
            else:
                search_query['$or'] = [
                    {'pages.text': {'$regex': query, '$options': 'i'}},
                    {'images.extracted_text': {'$regex': query, '$options': 'i'}},
                    {'tables.table_data': {'$regex': query, '$options': 'i'}}
                ]

        # Get total count for pagination
        total_results = mongo_db.analysis_results.count_documents(search_query)

        # Get paginated results
        results = mongo_db.analysis_results.find(
            search_query,
            {
                'pdf_name': 1,
                'pdf_id': 1,
                'pages': 1,
                'images': 1,
                'tables': 1,
                'timestamp': 1,
                'structure.pageCount': 1
            }
        ).skip((page - 1) * items_per_page).limit(items_per_page)

        formatted_results = []
        for doc in results:
            result = {
                'id': str(doc['_id']),
                'pdf_name': doc.get('pdf_name', ''),
                'timestamp': doc.get('timestamp', '').isoformat() if doc.get('timestamp') else None,
                'matches': []
            }

            total_pages = doc.get('structure', {}).get('pageCount', 0)

            # Process text matches
            if 'pages' in doc and (category in ['all', 'text']):
                for page in doc['pages']:
                    text_content = page.get('text', '')
                    if query.lower() in text_content.lower():
                        start_idx = text_content.lower().find(query.lower())
                        start = max(0, start_idx - 100)
                        end = min(len(text_content), start_idx + len(query) + 100)
                        preview = text_content[start:end]
                        
                        result['matches'].append({
                            'type': 'text',
                            'page': page.get('page', 0),
                            'content': f"...{preview}...",
                            'total_pages': total_pages
                        })
                        
            # Process image matches
            if 'images' in doc and (category in ['all', 'images']):
                for img in doc['images']:
                    if query.lower() in img.get('extracted_text', '').lower():
                        result['matches'].append({
                            'type': 'image',
                            'page': img.get('page', 0),
                            'image_path': img.get('path', ''),
                            'total_pages': total_pages
                        })

            # Process table matches
            if 'tables' in doc and (category in ['all', 'tables']):
                for table in doc['tables']:
                    table_data = table.get('table_data', '')
                    if isinstance(table_data, list):
                        table_data = '\n'.join(['\t'.join(map(str, row)) for row in table_data])
                    
                    if query.lower() in str(table_data).lower():
                        result['matches'].append({
                            'type': 'table',
                            'page': table.get('page_number', 0),
                            'table_data': table.get('table_data', []),
                            'table_id': table.get('table_id', ''),
                            'total_pages': total_pages
                        })

            if result['matches']:
                formatted_results.append(result)

        return jsonify({
            'results': formatted_results,
            'total_pages': (total_results + items_per_page - 1) // items_per_page,
            'current_page': page,
            'total_results': total_results
        })

    except Exception as e:
        logger.error(f"Search error: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/get-page-content/<result_id>/<int:page_number>')
@login_required
def get_page_content(result_id, page_number):
    try:
        content_type = request.args.get('type', 'text')
        original_path = request.args.get('path', '')
        result = mongo_db.get_analysis_result(result_id)
        
        if not result:
            return jsonify({'error': 'Result not found'}), 404

        if content_type == 'text':
            # Find the specific page's text content
            for page in result.get('pages', []):
                if page.get('page') == page_number: # Corrected field name
                    content = page.get('text', '') # Corrected field name
                    # Add headers and formatting
                    formatted_content = f"Page {page_number}\n{'='*40}\n{content}"
                    response = make_response(formatted_content)
                    
                    if request.args.get('download') == 'true':
                        response.headers['Content-Type'] = 'text/plain'
                        response.headers['Content-Disposition'] = f'attachment; filename=page_{page_number}_content.txt'
                    else:
                        return jsonify({
                            'success': True,
                            'content': content,
                            'type': 'text',
                            'page': page_number
                        })
                    
                    return response
                    
            return jsonify({'error': 'Page not found'}), 404

        elif content_type == 'image':
            for img in result.get('images', []):
                if img.get('page') == page_number and img.get('path') == original_path:
                    # Get extracted text from all possible fields
                    extracted_text = (
                        img.get('extracted_text') or 
                        img.get('text') or 
                        img.get('ocr_text', '') or
                        "No text detected"
                    ).strip()

                    return jsonify({
                        'success': True,
                        'extracted_text': extracted_text,
                        'page': page_number
                    })

            return jsonify({'error': 'Image not found'}), 404
            
        # ... rest of the code ...

    except Exception as e:
        logger.error(f"Error retrieving page content: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({'error': 'Failed to retrieve content'}), 500

@app.route('/api/analyze-content/full/<result_id>', methods=['GET'])
@login_required
def analyze_content_full(result_id):
    try:
        # First check if analysis already exists in database
        existing_analysis = mongo_db.get_ai_analysis(result_id)
        if existing_analysis:
            return jsonify({
                'success': True,
                'analysis': existing_analysis,
                'cached': True
            })
        
        result = mongo_db.get_analysis_result(result_id)
        if not result or 'pages' not in result:
            return jsonify({'success': False, 'error': 'Result not found'}), 404

        full_text = []
        for page in result.get('pages', []):
            page_num = page.get('page', 0)
            page_text = page.get('text', '').strip()
            if page_text:
                full_text.append(f"Page {page_num}\n{'='*40}\n{page_text}\n")
        full_text = '\n'.join(full_text)

        analysis_result = openrouter_service.analyze_content(full_text)

        # Validate structure
        if not analysis_result.get('success') or 'analysis' not in analysis_result:
            return jsonify({
                'success': False,
                'error': analysis_result.get('error', 'No analysis returned')
            }), 500

        # Automatically save the analysis result to the database
        mongo_db.save_ai_analysis(result_id, analysis_result['analysis'])

        return jsonify({
            'success': True,
            'analysis': analysis_result['analysis'],
            'cached': False
        })

    except Exception as e:
        logger.error(f"Error in analyze_content_full: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500
    
@app.route('/api/download-json/<result_id>', methods=['GET'])
@login_required
def download_json(result_id):
    try:
        # Retrieve the analysis result from MongoDB
        result = mongo_db.get_analysis_result(result_id)
        if not result:
            return jsonify({'error': 'Result not found'}), 404

        # Prepare the JSON response
        response_data = {
            'pdf_name': result.get('pdf_name', 'Unknown PDF'),
            'timestamp': result.get('timestamp'),
            'structure': result.get('structure', {}),
            'pages': result.get('pages', []),
            'images': result.get('images', []),
            'tables': result.get('tables', [])
        }

        # Create a JSON response
        response = jsonify(response_data)
        response.headers['Content-Disposition'] = f'attachment; filename={result_id}.json'
        response.headers['Content-Type'] = 'application/json'
        
        return response

    except Exception as e:
        logger.error(f"Error downloading JSON: {str(e)}")
        return jsonify({'error': 'Failed to download JSON'}), 500

@app.route('/api/check-email', methods=['GET'])
@login_required
def check_email():
    email = request.args.get('email')
    if not email:
        return jsonify({'success': False, 'error': 'Email is required'}), 400

    users_collection = mongo_db.db['users']
    existing_user = users_collection.find_one({'email': email})
    if existing_user:
        return jsonify({'success': False})  # Email already exists
    return jsonify({'success': True})  # Email is unique

@app.route('/api/ai-analysis/<result_id>', methods=['GET'])
@login_required
def get_ai_analysis(result_id):
    try:
        # Retrieve cached AI analysis from MongoDB
        analysis = mongo_db.get_ai_analysis(result_id)
        
        if not analysis:
            return jsonify({
                'success': False,
                'error': 'No AI analysis found for this document'
            }), 404
            
        return jsonify({
            'success': True,
            'analysis': analysis
        })
        
    except Exception as e:
        logger.error(f"Error retrieving AI analysis: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/ai-analysis/<result_id>', methods=['POST'])
@login_required
def save_ai_analysis(result_id):
    try:
        data = request.get_json()
        if not data or 'analysis' not in data:
            return jsonify({
                'success': False,
                'error': 'Invalid request data'
            }), 400
            
        # Save the AI analysis to MongoDB
        success = mongo_db.save_ai_analysis(result_id, data['analysis'])
        
        if not success:
            return jsonify({
                'success': False,
                'error': 'Failed to save AI analysis'
            }), 500
            
        return jsonify({
            'success': True,
            'message': 'AI analysis saved successfully'
        })
        
    except Exception as e:
        logger.error(f"Error saving AI analysis: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/check-intro-status', methods=['POST'])
@login_required
def check_intro_status():
    """Check if intro tour should be shown for a specific page type"""
    data = request.get_json()
    user_id = data.get('user_id')
    page_type = data.get('page_type')

    if not user_id or not page_type:
        return jsonify({'success': False, 'error': 'Missing required fields'}), 400

    try:
        # Get user from users collection
        user = None
        if user_id == 'admin':
            # For admin user, use session storage
            show_intro_tour = session.get('admin_intro_tour_status', {}).get(page_type, 0)
            return jsonify({
                'success': True,
                'show_intro_tour': show_intro_tour
            })
        else:
            user = mongo_db.db.users.find_one({'_id': ObjectId(user_id)})
            
        if not user:
            return jsonify({'success': False, 'error': 'User not found'}), 404

        # Get the intro tour status for this page type
        intro_tour_status = user.get('intro_tour_status', {})
        show_intro_tour = intro_tour_status.get(page_type, 0)  # Default to 0 (not seen) if not set

        return jsonify({
            'success': True,
            'show_intro_tour': show_intro_tour
        })

    except Exception as e:
        print(f"Error checking intro status: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/update-page-intro-status', methods=['POST'])
@login_required
def update_page_intro_status():
    """Update the intro tour status for a specific page type"""
    data = request.get_json()
    user_id = data.get('user_id')
    page_type = data.get('page_type')
    status = data.get('status', 1)  # Default to 1 (seen) if not provided

    if not user_id or not page_type:
        return jsonify({'success': False, 'error': 'Missing required fields'}), 400

    try:
        if user_id == 'admin':
            # For admin user, use session storage
            admin_intro_status = session.get('admin_intro_tour_status', {
                'analysis': 0,
                'history': 0,
                'historyView': 0
            })
            admin_intro_status[page_type] = status
            session['admin_intro_tour_status'] = admin_intro_status
            return jsonify({
                'success': True,
                'intro_tour_status': admin_intro_status
            })
        else:
            # Update user in database
            users_collection = mongo_db.db['users']
            from bson.objectid import ObjectId
            
            # First ensure the intro_tour_status object exists
            users_collection.update_one(
                {'_id': ObjectId(user_id)},
                {
                    '$set': {f'intro_tour_status.{page_type}': status},
                    '$unset': {'show_intro_tour': ""}  # Remove old field if it exists
                }
            )
            
            # Get updated user data
            user = users_collection.find_one({'_id': ObjectId(user_id)})
            if not user:
                return jsonify({'success': False, 'error': 'User not found'}), 404
                
            return jsonify({
                'success': True,
                'intro_tour_status': user.get('intro_tour_status', {})
            })

    except Exception as e:
        logger.error(f"Error updating intro tour status: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/reset-intro-status', methods=['POST'])
@login_required
def reset_intro_status():
    """Reset intro tour status for all or specific page types"""
    data = request.get_json()
    user_id = data.get('user_id')
    page_type = data.get('page_type')  # Optional - if null, reset all

    if not user_id:
        return jsonify({'success': False, 'error': 'Missing user_id'}), 400

    try:
        if user_id == 'admin':
            # For admin user, reset in session
            if page_type:
                admin_intro_tour_status = session.get('admin_intro_tour_status', {})
                admin_intro_tour_status[page_type] = 0
                session['admin_intro_tour_status'] = admin_intro_tour_status
            else:
                session['admin_intro_tour_status'] = {
                    'analysis': 0,
                    'history': 0,
                    'historyView': 0
                }
            return jsonify({'success': True})

        # Update the user's intro tour status
        if page_type:
            update = {f'intro_tour_status.{page_type}': 0}
        else:
            update = {
                'intro_tour_status': {
                    'analysis': 0,
                    'history': 0,
                    'historyView': 0
                }
            }

        result = mongo_db.db.users.update_one(
            {'_id': ObjectId(user_id)},
            {'$set': update}
        )

        return jsonify({
            'success': True,
            'modified_count': result.modified_count
        })

    except Exception as e:
        print(f"Error resetting intro status: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/user-data', methods=['GET'])
@login_required
def get_user_data():
    """Get the latest user data for the currently logged in user"""
    user_id = session.get('user_id')
    
    if not user_id:
        return jsonify({'success': False, 'error': 'No user logged in'}), 401
    
    try:
        if user_id == 'admin':
            # Admin user data is stored in session
            user_data = {
                '_id': 'admin',
                'name': 'Admin',
                'email': USERNAME,
                'intro_tour_status': session.get('admin_intro_tour_status', {
                    'analysis': 0,
                    'history': 0,
                    'historyView': 0
                })
            }
            return jsonify({'success': True, 'user': user_data})
        else:
            # Regular user - get data from MongoDB
            users_collection = mongo_db.db['users']
            user = users_collection.find_one({'_id': ObjectId(user_id)})
            
            if not user:
                logger.error(f"User {user_id} not found in database")
                return jsonify({'success': False, 'error': 'User not found'}), 404
                
            # Convert user data to serializable format
            user_data = {
                '_id': str(user['_id']),
                'name': user.get('name', 'User'),
                'email': user.get('email', ''),
                'intro_tour_status': user.get('intro_tour_status', {
                    'analysis': 0,
                    'history': 0,
                    'historyView': 0
                })
            }
            
            logger.debug(f"Returning user data: {user_data}")
            return jsonify({'success': True, 'user': user_data})
    except Exception as e:
        logger.error(f"Error getting user data: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/research')
@login_required
def research_page():
    return render_template('research.html', active_page='research', title='Research', user=g.get('user'))

@app.route('/api/research', methods=['GET'])
@login_required
def search_research():
    search_term = request.args.get('q', '').strip()
    if not search_term:
        return jsonify({'success': False, 'error': 'No search term provided'}), 400

    # Use the new API endpoint instead of OpenRouterService
    url = "http://35.158.1.223:8000/ask"
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer 086744c981751d91446f99f2ca7e90b38ce9337ca8ffeefaf63fb1a9690b2180"
    }
    data = {
        "prompt": f"""Provide an extensive and detailed research answer to the following question. Your response should include:
1. Comprehensive background information and context
2. Key concepts and terminology explained in detail
3. Current state of research and developments
4. Different perspectives and approaches
5. Real-world applications and examples
6. Critical analysis and insights
7. Future implications and trends
8. Relevant statistics and data when applicable
9. Expert opinions and scholarly references
10. Practical implications and recommendations

Question: {search_term}

Please provide a thorough, well-structured response that covers all relevant aspects of the topic.""",
        "stream": True  # Enable streaming for live updates
    }

    def generate_stream():
        try:
            # Make the API request with streaming enabled and increased timeout
            logger.info(f"Research query: {search_term}")
            logger.info(f"Sending request to API: {url}")
            
            # Use session for better connection management
            with requests.Session() as session:
                session.headers.update(headers)
                
                # Set longer timeout and stream the response
                with session.post(url, json=data, timeout=180, stream=True) as response:
                    if response.status_code != 200:
                        error_message = f"API returned error status: {response.status_code}"
                        logger.error(f"{error_message}, Response: {response.text[:200]}")
                        yield f"data: {json.dumps({'error': error_message})}\n\n"
                        return

                    accumulated_text = ""
                    last_chunk_time = time.time()
                    
                    for line in response.iter_lines():
                        if line:
                            try:
                                # Reset timeout counter on each chunk
                                current_time = time.time()
                                if current_time - last_chunk_time > 30:  # No data for 30 seconds
                                    raise requests.exceptions.Timeout("No data received for 30 seconds")
                                last_chunk_time = current_time
                                
                                json_response = json.loads(line.decode('utf-8').replace('data: ', ''))
                                if 'answer' in json_response:
                                    chunk = json_response['answer']
                                    accumulated_text += chunk
                                    yield f"data: {json.dumps({'chunk': chunk, 'done': False})}\n\n"
                            except json.JSONDecodeError:
                                continue
                            except Exception as e:
                                logger.error(f"Error processing chunk: {str(e)}")
                                yield f"data: {json.dumps({'error': 'Error processing response chunk'})}\n\n"
                                return

                    # Send the final complete response with accumulated text
                    # Process the accumulated text to extract key sections
                    sections = {
                        'background': '',
                        'key_concepts': [],
                        'current_state': '',
                        'perspectives': [],
                        'applications': [],
                        'analysis': '',
                        'future_trends': '',
                        'statistics': [],
                        'expert_opinions': [],
                        'recommendations': []
                    }

                    # Simple section extraction based on common headers
                    text_blocks = accumulated_text.split('\n\n')
                    current_section = 'background'
                    
                    for block in text_blocks:
                        block = block.strip()
                        lower_block = block.lower()
                        
                        if not block:
                            continue
                            
                        # Identify sections based on headers
                        if 'background' in lower_block or 'introduction' in lower_block:
                            current_section = 'background'
                            continue
                        elif 'concept' in lower_block or 'terminology' in lower_block:
                            current_section = 'key_concepts'
                            continue
                        elif 'current' in lower_block or 'state of' in lower_block:
                            current_section = 'current_state'
                            continue
                        elif 'perspective' in lower_block or 'approach' in lower_block:
                            current_section = 'perspectives'
                            continue
                        elif 'application' in lower_block or 'example' in lower_block:
                            current_section = 'applications'
                            continue
                        elif 'analysis' in lower_block or 'insight' in lower_block:
                            current_section = 'analysis'
                            continue
                        elif 'future' in lower_block or 'trend' in lower_block:
                            current_section = 'future_trends'
                            continue
                        elif 'statistic' in lower_block or 'data show' in lower_block:
                            current_section = 'statistics'
                            continue
                        elif 'expert' in lower_block or 'research shows' in lower_block:
                            current_section = 'expert_opinions'
                            continue
                        elif 'recommend' in lower_block or 'suggest' in lower_block:
                            current_section = 'recommendations'
                            continue
                            
                        # Add content to appropriate section
                        if current_section in ['key_concepts', 'perspectives', 'applications', 'statistics', 'expert_opinions', 'recommendations']:
                            if isinstance(sections[current_section], list):
                                sections[current_section].append(block)
                        else:
                            if isinstance(sections[current_section], str):
                                sections[current_section] += '\n\n' + block if sections[current_section] else block

                    # Extract key points from the content
                    key_points = []
                    for section, content in sections.items():
                        if isinstance(content, str) and content:
                            # Extract sentences that look like key points
                            sentences = content.split('. ')
                            for sentence in sentences:
                                if len(sentence) > 30 and any(kw in sentence.lower() for kw in ['important', 'key', 'significant', 'major', 'crucial', 'essential']):
                                    key_points.append(sentence.strip() + '.')
                        elif isinstance(content, list):
                            key_points.extend([point for point in content if len(point) > 30])
                    
                    # Limit key points to the most relevant ones
                    key_points = key_points[:10]  # Keep top 10 key points

                    final_response = {
                        'done': True,
                        'results': {
                            'topic': search_term,
                            'summary': accumulated_text,
                            'key_points': key_points,
                            'sections': sections,
                            'practical_applications': sections['applications'],
                            'future_implications': sections['future_trends'],
                            'expert_insights': sections['expert_opinions'],
                            'recommendations': sections['recommendations']
                        }
                    }
                    yield f"data: {json.dumps(final_response)}\n\n"

        except requests.exceptions.Timeout:
            logger.error("API request timed out")
            yield f"data: {json.dumps({'error': 'Research query timed out after 60 seconds. The results shown are what was gathered so far.'})}\n\n"
            
        except requests.exceptions.ConnectionError:
            logger.error("Connection error to research service")
            yield f"data: {json.dumps({'error': 'Unable to connect to research service. Please check your internet connection and try again.'})}\n\n"
            
        except requests.exceptions.RequestException as e:
            logger.error(f"API request failed: {str(e)}")
            yield f"data: {json.dumps({'error': 'Failed to connect to the research service. Please try again later.'})}\n\n"
            
        except Exception as e:
            logger.error(f"Unexpected error in research API: {str(e)}")
            logger.error(traceback.format_exc())
            yield f"data: {json.dumps({'error': 'An unexpected error occurred. Please try again later.'})}\n\n"

    return Response(generate_stream(), mimetype='text/event-stream')

@app.route('/api/research/view/<id>', methods=['GET'])
@login_required
def view_research_entry(id):
    """View a specific research result by ID"""
    try:
        entry = mongo_db.db.research_history.find_one({'_id': ObjectId(id)})
        if not entry:
            return jsonify({'success': False, 'error': 'Entry not found'}), 404

        # Parse the stored JSON string into a Python object
        output = entry.get('output', 'No result available')
        try:
            # If the output is a JSON string, parse it
            if isinstance(output, str):
                parsed_output = json.loads(output)
                return jsonify({'success': True, 'results': parsed_output})
            else:
                # If it's already a dict/object, return it directly
                return jsonify({'success': True, 'results': output})
        except json.JSONDecodeError:
            # If parsing fails, return as is
            return jsonify({'success': True, 'output': output})
    except Exception as e:
        logger.error(f"Error retrieving research result: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/research/save', methods=['POST'])
@login_required
def save_research():
    """Save a research query and its results to the database"""
    try:
        data = request.get_json()
        if not data or 'query' not in data or 'results' not in data:
            return jsonify({'success': False, 'error': 'Missing required data'}), 400
            
        # Get user ID from session
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'error': 'User not authenticated'}), 401
            
        # Prepare data for saving
        research_data = {
            'user_id': user_id,
            'query': data['query'],
            'output': json.dumps(data['results']),  # Store as JSON string
            'timestamp': datetime.utcnow()
        }
        
        # Save to MongoDB
        result = mongo_db.db.research_history.insert_one(research_data)
        
        return jsonify({'success': True, 'id': str(result.inserted_id)})
        
    except Exception as e:
        logger.error(f"Error saving research query: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/research/history', methods=['GET'])
@login_required
def get_research_history():
    """Get research history for the current user"""
    try:
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'error': 'User not authenticated'}), 401
            
        # Check if collection exists
        if 'research_history' not in mongo_db.db.list_collection_names():
            logger.info("research_history collection does not exist yet")
            return jsonify({
                'success': True,
                'history': []  # Return empty history
            })
            
        # Get the user's research history
        try:
            history = list(mongo_db.db.research_history.find(
                {'user_id': user_id},
                {'query': 1, 'timestamp': 1}
            ).sort('timestamp', -1).limit(10))
            
            formatted_history = [{
                'id': str(item.get('_id')),
                'query': item.get('query'),
                'timestamp': item.get('timestamp').isoformat() if item.get('timestamp') else None
            } for item in history]
            
            return jsonify({
                'success': True,
                'history': formatted_history
            })
        except Exception as db_error:
            logger.error(f"Database error fetching research history: {str(db_error)}")
            return jsonify({
                'success': True,
                'history': [],
                'warning': 'Could not retrieve history due to database error'
            })
        
    except Exception as e:
        logger.error(f"Error fetching research history: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

@app.route('/api/research/delete/<id>', methods=['DELETE'])
@login_required
def delete_research_entry(id):
    """Delete a specific research result by ID"""
    try:
        result = mongo_db.db.research_history.delete_one({'_id': ObjectId(id)})
        if result.deleted_count == 1:
            return jsonify({'success': True, 'message': 'Entry deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Entry not found'}), 404
    except Exception as e:
        logger.error(f"Error deleting research result: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

# ─── Automation Routes ────────────────────────────────────────────────────────

BD_PROXY_FILE = os.path.join(os.path.dirname(__file__), 'data', 'bd_proxies.json')

def load_bd_proxies():
    """Load Bangladesh proxy list from the JSON file."""
    try:
        with open(BD_PROXY_FILE, 'r') as f:
            data = json.load(f)
            return data.get('proxies', [])
    except Exception as e:
        logger.error(f'Failed to load proxy list: {e}')
        return []

def save_bd_proxies(proxies):
    """Save Bangladesh proxy list back to the JSON file."""
    try:
        os.makedirs(os.path.dirname(BD_PROXY_FILE), exist_ok=True)
        with open(BD_PROXY_FILE, 'w') as f:
            json.dump({'description': 'Bangladesh proxy list for IVAC BD automation', 'proxies': proxies}, f, indent=2)
        return True
    except Exception as e:
        logger.error(f'Failed to save proxy list: {e}')
        return False

def find_chrome():
    """Find the Chrome/Chromium binary on this system."""
    for candidate in ['google-chrome', 'google-chrome-stable', 'chromium-browser', 'chromium']:
        try:
            result = subprocess.run(['which', candidate], capture_output=True, text=True)
            if result.returncode == 0 and result.stdout.strip():
                return candidate
        except Exception:
            continue
    return None

def test_proxy(host, port, target_url, timeout=5):
    """Test if a proxy can reach the target URL."""
    try:
        proxy_url = f'http://{host}:{port}'
        resp = requests.head(target_url, proxies={'http': proxy_url, 'https': proxy_url},
                             timeout=timeout, allow_redirects=True)
        return resp.status_code < 500
    except Exception:
        return False

def launch_chrome_with_proxy(chrome_bin, proxy_host, proxy_port, target_url):
    """Launch Chrome as a popup app window with the given proxy."""
    cmd = [
        chrome_bin,
        f'--proxy-server=http://{proxy_host}:{proxy_port}',
        '--window-size=1280,900',
        '--window-position=100,50',
        f'--app={target_url}',
    ]
    subprocess.Popen(cmd)


@app.route('/automation')
@login_required
def automation():
    return render_template('automation.html', active_page='automation', title='Automation', user=g.get('user'))


@app.route('/api/automation/proxies', methods=['GET'])
@login_required
def automation_get_proxies():
    """Return the full Bangladesh proxy list."""
    return jsonify({'proxies': load_bd_proxies()})


@app.route('/api/automation/proxies', methods=['POST'])
@login_required
def automation_add_proxy():
    """Add a new proxy to the list."""
    data = request.get_json()
    host = (data.get('host') or '').strip()
    port = data.get('port')
    label = (data.get('label') or f'{host}:{port}').strip()
    if not host or not port:
        return jsonify({'success': False, 'error': 'host and port are required'}), 400
    proxies = load_bd_proxies()
    proxies.append({'host': host, 'port': int(port), 'label': label})
    save_bd_proxies(proxies)
    return jsonify({'success': True, 'proxies': proxies})


@app.route('/api/automation/proxies/<int:index>', methods=['DELETE'])
@login_required
def automation_delete_proxy(index):
    """Delete a proxy by its index in the list."""
    proxies = load_bd_proxies()
    if index < 0 or index >= len(proxies):
        return jsonify({'success': False, 'error': 'Index out of range'}), 400
    removed = proxies.pop(index)
    save_bd_proxies(proxies)
    return jsonify({'success': True, 'removed': removed, 'proxies': proxies})



def create_proxy_auth_extension(host, port, user, password, output_dir, form_fill_data=None):
    """
    Creates a Chrome extension to handle proxy authentication for the given credentials.
    Returns the path to the extension directory.
    """
    manifest_json = {
        "version": "1.0.0",
        "manifest_version": 2,
        "name": "Chrome Proxy Auth Extension",
        "permissions": [
            "proxy",
            "tabs",
            "storage",
            "webRequest",
            "webRequestBlocking",
            "<all_urls>"
        ],
        "background": {
            "scripts": ["background.js"],
            "persistent": True
        },
        "minimum_chrome_version": "22.0.0"
    }

    # If form data is provided, add content script
    if form_fill_data:
        manifest_json["content_scripts"] = [{
            "matches": ["*://*.ivacbd.com/*", "*://*.appointment.ivacbd.com/*"],
            "js": ["content.js"],
            "run_at": "document_end"
        }]

    background_js = f"""
        var config = {{
            mode: "fixed_servers",
            rules: {{
                singleProxy: {{
                    scheme: "http",
                    host: "{host}",
                    port: parseInt({port})
                }},
                bypassList: ["foobar.com"]
            }}
        }};

        chrome.proxy.settings.set({{value: config, scope: "regular"}}, function() {{}});

        function callbackFn(details) {{
            return {{
                authCredentials: {{
                    username: "{user}",
                    password: "{password}"
                }}
            }};
        }}

        chrome.webRequest.onAuthRequired.addListener(
            callbackFn,
            {{urls: ["<all_urls>"]}},
            ['blocking']
        );
    """

    os.makedirs(output_dir, exist_ok=True)
    
    with open(os.path.join(output_dir, "manifest.json"), "w") as f:
        json.dump(manifest_json, f)
        
    with open(os.path.join(output_dir, "background.js"), "w") as f:
        f.write(background_js)

    if form_fill_data:
        fill_phone = form_fill_data.get('phone', '')
        fill_password = form_fill_data.get('password', '')
        content_js = f"""
        console.log("IVAC Automation Content Script Loaded");
        
        function fillForm() {{
            // Wait for elements to appear
            const phoneInput = document.querySelector('input[type="tel"]') || document.querySelector('input[name*="phone"]') || document.querySelector('input[placeholder*="Phone"]');
            const passwordInput = document.querySelector('input[type="password"]');
            
            if (phoneInput && passwordInput) {{
                console.log("Found inputs, filling...");
                phoneInput.value = "{fill_phone}";
                phoneInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                phoneInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                
                passwordInput.value = "{fill_password}";
                passwordInput.dispatchEvent(new Event('input', {{ bubbles: true }}));
                passwordInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
                
                // Optional: Look for captcha or submit button, but let user handle captcha
                console.log("Form filled.");
            }} else {{
                console.log("Inputs not found yet, retrying...");
                setTimeout(fillForm, 1000);
            }}
        }}

        // Run when page loads
        if (document.readyState === 'complete') {{
            fillForm();
        }} else {{
            window.addEventListener('load', fillForm);
        }}
        """
        with open(os.path.join(output_dir, "content.js"), "w") as f:
            f.write(content_js)
        
    return output_dir

@app.route('/api/automation/launch', methods=['POST'])
@login_required
def automation_launch():
    """Launch Chrome with a random working Bangladesh proxy from the list (with auto-failover)."""
    target_url = 'https://www.appointment.ivacbd.com/'

    chrome_bin = find_chrome()
    if not chrome_bin:
        return jsonify({'success': False, 'error': 'Chrome or Chromium not found. Please install Google Chrome.'}), 500

    # Use shuffled working proxies from file
    proxies = proxy_manager.get_shuffled_proxies()
    
    # Fallback to legacy validation list if no working proxies found in file
    if not proxies:
        logger.warning("No working proxies found in tested_proxies.txt or bd_paid_proxies.json, falling back to legacy list")
        proxies = load_bd_proxies()
        
    if not proxies:
        return jsonify({'success': False, 'error': 'No proxies configured. Add proxies in the Automation page or check tested_proxies.txt/bd_paid_proxies.json.'}), 400

    # Try up to 20 proxies (or all available)
    max_retries = 20
    attempts = 0
    
    # Ensure we don't exceed the number of available proxies
    proxies_to_try = proxies[:max_retries]
    
    for proxy in proxies_to_try:
        attempts += 1
        host = proxy.get('host')
        port = int(proxy.get('port'))
        user = proxy.get('username')
        password = proxy.get('password')
        label = proxy.get('label', f"{host}:{port}")
        
        # Construct proxy string for display/logging (mask password)
        if user and password:
            proxy_display = f"{user}:***@{host}:{port}"
            proxy_server_arg = None # We use extension for auth proxies
        else:
            proxy_display = f"{host}:{port}"
            proxy_server_arg = f"{host}:{port}"
        
        logger.info(f"Automation (Attempt {attempts}/{len(proxies_to_try)}): launching Chrome via proxy {label} ({proxy_display})")

        # Generate random user agent
        try:
            ua_str = UserAgent().random
        except Exception:
            ua_str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"

        unique_id = str(uuid.uuid4())
        debug_port = random.randint(9222, 9999)
        user_data_dir = os.path.abspath(f'chrome_data_{unique_id}')
            
        cmd = [
            chrome_bin,
            f'--remote-debugging-port={debug_port}',
            f'--user-data-dir={user_data_dir}', # Unique user data dir
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-blink-features=AutomationControlled',
            '--no-sandbox',
            '--disable-dev-shm-usage',
            '--ignore-certificate-errors',  # Added to ignore SSL errors
            f'--user-agent={ua_str}',
            '--window-size=1920,1080',
            target_url
        ]

        # Add proxy configuration
        extension_dir = None
        if user and password:
            # Use extension for authenticated proxies
            extension_dir = os.path.join('data', 'extensions', unique_id)
            # Check if this is an apply-visa request
            form_data = request.json.get('form_data') if request.is_json else None
            create_proxy_auth_extension(host, port, user, password, extension_dir, form_fill_data=form_data)
            time.sleep(0.5)  # ensure files are written
            cmd.append(f'--load-extension={os.path.abspath(extension_dir)}')
        elif proxy_server_arg:
            # Use command line flag for unauthenticated proxies
            cmd.append(f'--proxy-server={proxy_server_arg}')
        
        proc = None
        try:
            proc = subprocess.Popen(cmd)
            
            # Poll for page load status
            max_poll_time = 30
            poll_interval = 2
            start_time = time.time()
            success = False
            
            while (time.time() - start_time) < max_poll_time:
                time.sleep(poll_interval)
                
                # Verify if page loaded successfully using Chrome DevTools Protocol
                try:
                    # Get list of open tabs
                    resp = requests.get(f'http://127.0.0.1:{debug_port}/json', timeout=2)
                    if resp.status_code == 200:
                        tabs = resp.json()
                        # Find the tab with our target URL
                        page_tab = next((t for t in tabs if 'ivacbd.com' in t.get('url', '')), None)
                        
                        if not page_tab:
                             # Maybe it's the active tab but URL hasn't updated in list yet, or it's the first tab
                             page_tab = tabs[0] if tabs else None

                        if page_tab:
                            title = page_tab.get('title', '')
                            logger.info(f"DEBUG Poll: Title='{title}'") # Debug logging
                            
                            # Check for common failure titles
                            if any(x in title for x in ['Error', 'Problem', 'Untitled', "This site can't be reached"]):
                                logger.warning(f"Proxy {label} failed early. Page title indicates failure: {title}")
                                # Break inner poll loop to try next proxy
                                break 
                            
                            # Valid success titles
                            if any(x in title for x in ['IVAC', 'Visa', 'Appointment', 'High Commission']):
                                logger.info(f"SUCCESS! Website opened using Proxy IP: {host}:{port} | Title: {title}")
                                success = True
                                return jsonify({
                                    'success': True, 
                                    'message': f"Chrome launched with proxy {label}. Page title: {title}",
                                    'proxy_used': {
                                        'label': label,
                                        'host': host,
                                        'port': port
                                    }
                                })
                except Exception:
                    # Ignore connection errors during polling (Chrome starting up)
                    pass
            
            if not success:
                logger.warning(f"Proxy {label} timed out or failed verification after {max_poll_time}s.")
                
        except Exception as e:
            logger.error(f"Automation: Chrome launch failed for {label}: {e}")
            
        # If we are here, it means we didn't return success.
        # Kill the process if it's running
        if proc:
            try:
                logger.info("Killing failed Chrome process...")
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except Exception as ex:
                logger.error(f"Error killing process: {ex}")
                
        # Loop continues to next proxy
        
    return jsonify({
        'success': False, 
        'error': f"Failed to launch successfully after {attempts} attempts. Check logs."
    }), 500


@app.route('/api/apply-visa', methods=['POST'])
@login_required
def apply_visa():
    """
    Launches the visa application automation.
    Can be triggered by Admin/Operator for a specific client.
    """
    current_user_id = session.get('user_id')
    current_user_role = g.user.get('role')

    target_user_id = None
    
    # Check if request has user_id (Admin/Operator triggering for a client)
    if request.is_json:
        target_user_id = request.json.get('user_id')

    target_user = None

    if target_user_id:
        # Only Admin or Operator can trigger for others
        try:
            user_role = int(current_user_role) if str(current_user_role).isdigit() else current_user_role
        except (ValueError, TypeError):
            user_role = None
            
        if user_role not in [ROLE_ADMIN, ROLE_OPERATOR]:
             return jsonify({'success': False, 'error': f'Unauthorized (Role: {current_user_role})'}), 403
        
        target_user = users_col.find_one({'_id': ObjectId(target_user_id)})
        if not target_user:
            return jsonify({'success': False, 'error': 'Target user not found'}), 404
            
    else:
        # Legacy/Self trigger - Disabling for now as per requirements, 
        # or we could leave it but frontend won't have the button.
        # Let's return unauthorized to be strict as per "Client cannot trigger".
        return jsonify({'success': False, 'error': 'Action allowed only for Admins/Operators'}), 403

    if not target_user or not target_user.get('profileCompleted'):
        return jsonify({'success': False, 'error': 'Profile not completed'}), 400

    # Get user credentials
    phone = target_user.get('phone_number')
    portal_password = target_user.get('portal_password')
    
    if not phone or not portal_password:
        return jsonify({'success': False, 'error': 'Missing phone or portal password'}), 400

    target_url = 'https://www.appointment.ivacbd.com/'
    
    # Load proxies (use paid proxies if available, else free)
    proxies_to_try = []
    
    # Try to load paid proxies first
    bd_paid_proxies_file = os.path.join('data', 'bd_paid_proxies.json')
    if os.path.exists(bd_paid_proxies_file):
        try:
            with open(bd_paid_proxies_file, 'r') as f:
                paid_data = json.load(f)
                if isinstance(paid_data, list):
                    proxies_to_try.extend(paid_data)
                elif isinstance(paid_data, dict):
                    proxies_to_try.extend(paid_data.get('proxies', []))
        except Exception as e:
            logger.error(f"Error loading paid proxies: {e}")

    # Fallback to free proxies
    if not proxies_to_try:
        try:
            with open('data/bd_proxies.json', 'r') as f:
                proxies_data = json.load(f)
                if isinstance(proxies_data, list):
                    proxies_to_try = proxies_data
                elif isinstance(proxies_data, dict):
                    proxies_to_try = proxies_data.get('proxies', [])
        except Exception as e:
            logger.error(f"Error loading proxies: {e}")
            return jsonify({'success': False, 'error': 'No proxies available'}), 500

    # Shuffle and pick one
    random.shuffle(proxies_to_try)
    selected_proxy = proxies_to_try[0]
    
    # Parse proxy
    proxy_server = None
    proxy_user = None
    proxy_pass = None
    proxy_protocol = 'http'

    if isinstance(selected_proxy, str):
        # Basic parsing for string format
        try:
            temp = selected_proxy
            if '://' in temp:
                proxy_protocol, temp = temp.split('://', 1)
            if '@' in temp:
                creds, addr = temp.split('@', 1)
                if ':' in creds:
                    proxy_user, proxy_pass = creds.split(':', 1)
            else:
                addr = temp
            proxy_server = addr
        except:
            pass
    elif isinstance(selected_proxy, dict):
        host = selected_proxy.get('host')
        port = selected_proxy.get('port')
        proxy_server = f"{host}:{port}"
        proxy_user = selected_proxy.get('username')
        proxy_pass = selected_proxy.get('password')
        proxy_protocol = selected_proxy.get('protocol', 'http')

    # Fetch latest webfile for the user
    webfile_doc = mongo_db.db['webfiles'].find_one(
        {'client_id': target_user_id},
        sort=[('uploaded_at', -1)]
    )
    webfile_path = None
    if webfile_doc and webfile_doc.get('url'):
        url = webfile_doc['url']
        if url.startswith('/static/'):
            # local file in static dir
            webfile_path = os.path.join(os.getcwd(), url.lstrip('/'))
        else:
            # remote file (e.g. Cloudinary) - download it temporarily
            try:
                import urllib.request
                tmp_dir = os.path.join(os.getcwd(), 'tmp_webfiles')
                os.makedirs(tmp_dir, exist_ok=True)
                ext = url.split('.')[-1]
                if len(ext) > 4: ext = 'pdf' # fallback
                # Use a somewhat unique name
                webfile_path = os.path.join(tmp_dir, f"{target_user_id}_webfile.{ext}")
                urllib.request.urlretrieve(url, webfile_path)
            except Exception as e:
                logger.error(f"Failed to download remote webfile from {url}: {e}")
                webfile_path = None

    # Construct command
    cmd = [
        sys.executable, 'visa_automation.py',
        '--phone', phone,
        '--password', portal_password,
        '--webhook-url', 'https://webhook.site/token/271d5b1d-0b72-49fb-b120-d2286a4aac19/requests'
    ]
    
    if webfile_path:
        cmd.extend(['--webfile', webfile_path])
    
    if proxy_server:
        cmd.extend(['--proxy-server', proxy_server])
        cmd.extend(['--proxy-protocol', proxy_protocol])
        if proxy_user and proxy_pass:
            cmd.extend(['--proxy-user', proxy_user])
            cmd.extend(['--proxy-pass', proxy_pass])
            
    try:
        # Launch as subprocess
        # We use a separate process group so it survives if main app restarts (optional)
        # But standard Popen is fine for now.
        logger.info(f"Launching visa automation for {phone} with proxy {proxy_server}")
        subprocess.Popen(cmd)
        
        return jsonify({
            'success': True, 
            'message': f"Visa automation started. Proxy: {proxy_server}",
            'debug': f"Script launched for {phone}"
        })

    except Exception as e:
        logger.error(f"Failed to launch automation script: {e}")
        return jsonify({'success': False, 'error': f"Failed to launch: {str(e)}"}), 500


# ─── Custom Webhook Endpoints ───────────────────────────────────────────────
@app.route("/api/webhook/otp", methods=["GET", "POST"])
def webhook_receive():
    """Endpoint for SMS forwarding apps to send OTPs to."""
    try:
        content = ""
        if request.is_json:
            content = json.dumps(request.json)
        elif request.form:
            content = json.dumps(dict(request.form))
        else:
            content = request.get_data(as_text=True)

        req_id = str(uuid.uuid4())
        
        mongo_db.db['webhook_requests'].insert_one({
            'uuid': req_id,
            'content': content,
            'timestamp': datetime.utcnow()
        })
        
        return jsonify({"status": "success", "id": req_id}), 200
    except Exception as e:
        logger.error(f"Webhook receive error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/api/webhook/requests", methods=["GET"])
def webhook_fetch():
    """Endpoint for visa_automation.py to poll for recent OTPs matching webhook.site format."""
    try:
        # Fetch the 10 most recent webhook payloads
        recent_requests = list(mongo_db.db['webhook_requests'].find().sort('timestamp', DESCENDING).limit(10))
        
        formatted_data = []
        for req in recent_requests:
            formatted_data.append({
                "uuid": req.get("uuid"),
                "content": req.get("content")
            })
            
        return jsonify({"data": formatted_data}), 200
    except Exception as e:
        logger.error(f"Webhook fetch error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


if __name__ == '__main__':
    flask_port = int(os.getenv('FLASK_PORT', '5001'))
    flask_host = os.getenv('FLASK_HOST', '0.0.0.0')
    print(f'Starting Flask on http://127.0.0.1:{flask_port}/')
    app.run(debug=True, host=flask_host, port=flask_port)