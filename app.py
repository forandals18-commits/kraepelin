from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import random
import statistics
import json
import os

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'pauli-test-secret-key-2024')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///pauli_test.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Fix for Railway/Heroku postgres URL
if app.config['SQLALCHEMY_DATABASE_URI'].startswith('postgres://'):
    app.config['SQLALCHEMY_DATABASE_URI'] = app.config['SQLALCHEMY_DATABASE_URI'].replace('postgres://', 'postgresql://', 1)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    tests = db.relationship('TestResult', backref='user', lazy=True, cascade='all, delete-orphan')
    active_test = db.relationship('ActiveTest', backref='user', uselist=False, cascade='all, delete-orphan')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class TestResult(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    test_date = db.Column(db.DateTime, default=datetime.utcnow)
    sessions_data = db.Column(db.Text, nullable=False)
    total_answered = db.Column(db.Integer)
    total_correct = db.Column(db.Integer)
    total_wrong = db.Column(db.Integer)
    
    # 4 Metrik Baru
    kecepatan = db.Column(db.Float)  # Rata-rata soal per sesi
    ketelitian = db.Column(db.Float)  # Akurasi (%)
    stabilitas_kerja = db.Column(db.Float)  # Konsistensi kecepatan
    ketahanan_kerja = db.Column(db.Float)  # Konsistensi akurasi

class ActiveTest(db.Model):
    """Store ongoing test data to prevent conflicts and allow resume"""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True)
    sessions_data = db.Column(db.Text, nullable=False)  # JSON
    current_session = db.Column(db.Integer, default=0)
    start_time = db.Column(db.DateTime, default=datetime.utcnow)
    session_start_time = db.Column(db.DateTime, default=datetime.utcnow)  # Track per-session time
    last_activity = db.Column(db.DateTime, default=datetime.utcnow)

class TestConfiguration(db.Model):
    """Store test configuration settings"""
    id = db.Column(db.Integer, primary_key=True)
    session_duration = db.Column(db.Integer, default=30)  # seconds
    total_sessions = db.Column(db.Integer, default=10)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = db.Column(db.Integer, db.ForeignKey('user.id'))

def get_test_config():
    """Get current test configuration or create default"""
    config = TestConfiguration.query.first()
    if not config:
        config = TestConfiguration(session_duration=30, total_sessions=10)
        db.session.add(config)
        db.session.commit()
    return config

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Routes
@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for('admin_dashboard'))
        else:
            return redirect(url_for('user_dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash('Username atau password salah!', 'danger')
    
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        
        if password != confirm_password:
            flash('Password tidak cocok!', 'danger')
            return redirect(url_for('register'))
        
        if User.query.filter_by(username=username).first():
            flash('Username sudah digunakan!', 'danger')
            return redirect(url_for('register'))
        
        if User.query.filter_by(email=email).first():
            flash('Email sudah terdaftar!', 'danger')
            return redirect(url_for('register'))
        
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        flash('Registrasi berhasil! Silakan login.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    # Clean up any active test
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    if active_test:
        db.session.delete(active_test)
        db.session.commit()
    
    logout_user()
    return redirect(url_for('login'))

@app.route('/user/dashboard')
@login_required
def user_dashboard():
    if current_user.is_admin:
        return redirect(url_for('admin_dashboard'))
    
    # Check if there's an active test
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    has_active_test = active_test is not None
    
    tests = TestResult.query.filter_by(user_id=current_user.id).order_by(TestResult.test_date.desc()).all()
    return render_template('user_dashboard.html', tests=tests, has_active_test=has_active_test)

@app.route('/admin/dashboard')
@login_required
def admin_dashboard():
    if not current_user.is_admin:
        flash('Anda tidak memiliki akses ke halaman ini!', 'danger')
        return redirect(url_for('user_dashboard'))
    
    users = User.query.filter_by(is_admin=False).all()
    all_tests = TestResult.query.order_by(TestResult.test_date.desc()).all()
    
    return render_template('admin_dashboard.html', users=users, tests=all_tests)

@app.route('/admin/user/<int:user_id>')
@login_required
def admin_user_detail(user_id):
    if not current_user.is_admin:
        flash('Anda tidak memiliki akses ke halaman ini!', 'danger')
        return redirect(url_for('user_dashboard'))
    
    user = User.query.get_or_404(user_id)
    tests = TestResult.query.filter_by(user_id=user_id).order_by(TestResult.test_date.desc()).all()
    
    return render_template('admin_user_detail.html', user=user, tests=tests)

@app.route('/admin/delete_user/<int:user_id>', methods=['POST'])
@login_required
def admin_delete_user(user_id):
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    user = User.query.get_or_404(user_id)
    db.session.delete(user)
    db.session.commit()
    
    flash(f'User {user.username} berhasil dihapus!', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/admin/settings', methods=['GET', 'POST'])
@login_required
def admin_settings():
    if not current_user.is_admin:
        flash('Anda tidak memiliki akses ke halaman ini!', 'danger')
        return redirect(url_for('user_dashboard'))
    
    config = get_test_config()
    
    if request.method == 'POST':
        try:
            session_duration = int(request.form.get('session_duration'))
            total_sessions = int(request.form.get('total_sessions'))
            
            # Validation
            if session_duration < 10 or session_duration > 600:
                flash('Durasi sesi harus antara 10-600 detik!', 'danger')
                return redirect(url_for('admin_settings'))
            
            if total_sessions < 1 or total_sessions > 20:
                flash('Jumlah sesi harus antara 1-20!', 'danger')
                return redirect(url_for('admin_settings'))
            
            config.session_duration = session_duration
            config.total_sessions = total_sessions
            config.updated_by = current_user.id
            config.updated_at = datetime.utcnow()
            
            db.session.commit()
            
            flash(f'Konfigurasi berhasil diupdate! Durasi: {session_duration}s, Sesi: {total_sessions}', 'success')
            return redirect(url_for('admin_settings'))
            
        except ValueError:
            flash('Input tidak valid!', 'danger')
            return redirect(url_for('admin_settings'))
    
    return render_template('admin_settings.html', config=config)

@app.route('/admin/analytics')
@login_required
def admin_analytics():
    if not current_user.is_admin:
        flash('Anda tidak memiliki akses ke halaman ini!', 'danger')
        return redirect(url_for('user_dashboard'))
    
    # Get all users and tests
    users = User.query.filter_by(is_admin=False).all()
    all_tests = TestResult.query.all()
    
    # Calculate overall statistics
    total_tests = len(all_tests)
    
    if total_tests > 0:
        avg_ketelitian = sum(t.ketelitian for t in all_tests) / total_tests
        avg_ketahanan = sum(t.ketahanan_kerja for t in all_tests) / total_tests
        avg_konsentrasi = sum(t.konsentrasi_kerja for t in all_tests) / total_tests
        avg_stabilitas = sum(t.stabilitas_kerja for t in all_tests) / total_tests
        avg_tempo = sum(t.tempo_kerja for t in all_tests) / total_tests
    else:
        avg_ketelitian = avg_ketahanan = avg_konsentrasi = avg_stabilitas = avg_tempo = 0
    
    # Top performers
    if all_tests:
        top_ketelitian = sorted(all_tests, key=lambda x: x.ketelitian, reverse=True)[:5]
        top_tempo = sorted(all_tests, key=lambda x: x.tempo_kerja, reverse=True)[:5]
    else:
        top_ketelitian = []
        top_tempo = []
    
    # User performance data for chart
    user_stats = []
    for user in users:
        user_tests = [t for t in all_tests if t.user_id == user.id]
        if user_tests:
            avg_user_ketelitian = sum(t.ketelitian for t in user_tests) / len(user_tests)
            avg_user_tempo = sum(t.tempo_kerja for t in user_tests) / len(user_tests)
            user_stats.append({
                'username': user.username,
                'total_tests': len(user_tests),
                'avg_ketelitian': round(avg_user_ketelitian, 2),
                'avg_tempo': round(avg_user_tempo, 2)
            })
    
    # Tests over time (last 30 days)
    from datetime import timedelta
    today = datetime.utcnow()
    daily_tests = {}
    
    for i in range(30):
        date = (today - timedelta(days=29-i)).date()
        daily_tests[date.strftime('%d/%m')] = 0
    
    for test in all_tests:
        test_date = test.test_date.date()
        if (today.date() - test_date).days < 30:
            daily_tests[test_date.strftime('%d/%m')] = daily_tests.get(test_date.strftime('%d/%m'), 0) + 1
    
    return render_template('admin_analytics.html',
                         total_tests=total_tests,
                         total_users=len(users),
                         avg_ketelitian=round(avg_ketelitian, 2),
                         avg_ketahanan=round(avg_ketahanan, 2),
                         avg_konsentrasi=round(avg_konsentrasi, 2),
                         avg_stabilitas=round(avg_stabilitas, 2),
                         avg_tempo=round(avg_tempo, 2),
                         top_ketelitian=top_ketelitian,
                         top_tempo=top_tempo,
                         user_stats=user_stats,
                         daily_tests=daily_tests)

@app.route('/admin/export_all_data')
@login_required
def admin_export_all_data():
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    users = User.query.filter_by(is_admin=False).all()
    all_tests = TestResult.query.order_by(TestResult.test_date.desc()).all()
    
    # Create CSV content
    csv_content = "DAFTAR USERS\n"
    csv_content += "Username,Email,Tanggal Daftar,Jumlah Tes\n"
    
    for user in users:
        csv_content += f"{user.username},{user.email},{user.created_at.strftime('%d/%m/%Y')},{len(user.tests)}\n"
    
    csv_content += "\n\nHASIL SEMUA TES\n"
    csv_content += "User,Tanggal Tes,Total Soal,Benar,Salah,Ketelitian (%),Ketahanan Kerja (%),Konsentrasi Kerja (%),Stabilitas Kerja (%),Tempo Kerja\n"
    
    for test in all_tests:
        csv_content += f"{test.user.username},{test.test_date.strftime('%d/%m/%Y %H:%M')},{test.total_answered},{test.total_correct},{test.total_wrong},{test.ketelitian},{test.ketahanan_kerja},{test.konsentrasi_kerja},{test.stabilitas_kerja},{test.tempo_kerja}\n"
    
    # Return as downloadable file
    from flask import Response
    return Response(
        csv_content,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename=data_lengkap_pauli_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
    )

@app.route('/admin/export_excel')
@login_required
def admin_export_excel():
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    users = User.query.filter_by(is_admin=False).all()
    all_tests = TestResult.query.order_by(TestResult.test_date.desc()).all()
    
    # Create HTML table for Excel export
    html = '<html><head><meta charset="utf-8"><style>'
    html += 'table { border-collapse: collapse; width: 100%; margin-bottom: 30px; }'
    html += 'th { background-color: #667eea; color: white; padding: 10px; border: 1px solid #ddd; }'
    html += 'td { padding: 8px; border: 1px solid #ddd; }'
    html += 'h2 { color: #667eea; margin-top: 30px; }'
    html += '</style></head><body>'
    
    html += '<h1>Data Lengkap Tes Pauli</h1>'
    html += f'<p>Exported: {datetime.now().strftime("%d/%m/%Y %H:%M:%S")}</p>'
    
    html += '<h2>Daftar Users</h2>'
    html += '<table><tr><th>Username</th><th>Email</th><th>Tanggal Daftar</th><th>Jumlah Tes</th></tr>'
    
    for user in users:
        html += f'<tr><td>{user.username}</td><td>{user.email}</td><td>{user.created_at.strftime("%d/%m/%Y")}</td><td>{len(user.tests)}</td></tr>'
    
    html += '</table>'
    
    html += '<h2>Hasil Semua Tes</h2>'
    html += '<table><tr><th>User</th><th>Tanggal Tes</th><th>Total Soal</th><th>Benar</th><th>Salah</th>'
    html += '<th>Ketelitian (%)</th><th>Ketahanan (%)</th><th>Konsentrasi (%)</th><th>Stabilitas (%)</th><th>Tempo</th></tr>'
    
    for test in all_tests:
        html += f'<tr><td>{test.user.username}</td>'
        html += f'<td>{test.test_date.strftime("%d/%m/%Y %H:%M")}</td>'
        html += f'<td>{test.total_answered}</td><td>{test.total_correct}</td><td>{test.total_wrong}</td>'
        html += f'<td>{test.ketelitian}</td><td>{test.ketahanan_kerja}</td>'
        html += f'<td>{test.konsentrasi_kerja}</td><td>{test.stabilitas_kerja}</td><td>{test.tempo_kerja}</td></tr>'
    
    html += '</table></body></html>'
    
    from flask import Response
    return Response(
        html,
        mimetype="application/vnd.ms-excel",
        headers={"Content-disposition": f"attachment; filename=data_lengkap_pauli_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xls"}
    )

@app.route('/start_test', methods=['POST'])
@login_required
def start_test():
    # Check if user already has an active test
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if active_test:
        # Delete old active test
        db.session.delete(active_test)
        db.session.commit()
    
    # Get current test configuration
    config = get_test_config()
    
    # Create new active test with session timer
    now = datetime.utcnow()
    new_test = ActiveTest(
        user_id=current_user.id,
        sessions_data=json.dumps([[] for _ in range(config.total_sessions)]),
        current_session=0,
        start_time=now,
        session_start_time=now,  # Initialize session timer
        last_activity=now
    )
    db.session.add(new_test)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'session_duration': config.session_duration,
        'total_sessions': config.total_sessions
    })

@app.route('/check_active_test', methods=['GET'])
@login_required
def check_active_test():
    """Check if user has an active test and return its state with time validation"""
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    config = get_test_config()
    
    if active_test:
        # Calculate elapsed time for current session
        elapsed_seconds = (datetime.utcnow() - active_test.session_start_time).total_seconds()
        remaining_seconds = max(0, config.session_duration - int(elapsed_seconds))
        
        # Check if session time expired
        session_expired = elapsed_seconds >= config.session_duration
        
        # Count total sessions from sessions_data
        sessions_data = json.loads(active_test.sessions_data)
        total_sessions = len(sessions_data)
        
        return jsonify({
            'has_active_test': True,
            'current_session': active_test.current_session,
            'sessions_data': sessions_data,
            'remaining_seconds': remaining_seconds,
            'session_expired': session_expired,
            'session_start_time': active_test.session_start_time.isoformat(),
            'session_duration': config.session_duration,
            'total_sessions': total_sessions
        })
    else:
        return jsonify({
            'has_active_test': False,
            'session_duration': config.session_duration,
            'total_sessions': config.total_sessions
        })

@app.route('/get_question', methods=['GET'])
@login_required
def get_question():
    num1 = random.randint(1, 9)
    num2 = random.randint(1, 9)
    return jsonify({'num1': num1, 'num2': num2})

@app.route('/submit_answer', methods=['POST'])
@login_required
def submit_answer():
    data = request.json
    num1 = data['num1']
    num2 = data['num2']
    answer = data['answer']
    session_index = data['session']
    
    # Get active test from database
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if not active_test:
        return jsonify({'success': False, 'error': 'No active test found'}), 404
    
    # Get test configuration
    config = get_test_config()
    
    # CRITICAL: Validate session time - prevent time manipulation
    elapsed_seconds = (datetime.utcnow() - active_test.session_start_time).total_seconds()
    
    if elapsed_seconds > config.session_duration:
        return jsonify({
            'success': False, 
            'error': 'Session time expired',
            'session_expired': True
        }), 400
    
    # Validate session index matches
    if session_index != active_test.current_session:
        return jsonify({
            'success': False,
            'error': 'Session mismatch'
        }), 400
    
    correct_answer = (num1 + num2) % 10
    is_correct = (int(answer) == correct_answer)
    
    # Update test data
    sessions_data = json.loads(active_test.sessions_data)
    sessions_data[session_index].append({
        'num1': num1,
        'num2': num2,
        'answer': answer,
        'correct': correct_answer,
        'is_correct': is_correct,
        'timestamp': datetime.utcnow().isoformat()
    })
    
    active_test.sessions_data = json.dumps(sessions_data)
    active_test.last_activity = datetime.utcnow()
    db.session.commit()
    
    return jsonify({'success': True, 'is_correct': is_correct})

@app.route('/test')
@login_required
def test():
    # Check if user has an active test
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if not active_test:
        flash('Tidak ada tes aktif. Silakan mulai tes baru.', 'warning')
        return redirect(url_for('user_dashboard'))
    
    return render_template('test.html')

@app.route('/cancel_test', methods=['POST'])
@login_required
def cancel_test():
    """Allow user to cancel ongoing test"""
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if active_test:
        db.session.delete(active_test)
        db.session.commit()
    
    return jsonify({'success': True})

@app.route('/force_save_test', methods=['POST'])
@login_required
def force_save_test():
    """Force save test when user exits - fill remaining sessions with 0"""
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if not active_test:
        return jsonify({'success': False, 'error': 'No active test'}), 404
    
    try:
        sessions_data = json.loads(active_test.sessions_data)
        config = get_test_config()
        
        # Fill remaining sessions with empty data (count as 0)
        # This ensures all sessions have data for calculation
        total_sessions = len(sessions_data)
        
        # Calculate statistics with current data
        stats = calculate_statistics(sessions_data)
        
        # Save to test results
        test_result = TestResult(
            user_id=current_user.id,
            sessions_data=active_test.sessions_data,
            total_answered=stats['total_answered'],
            total_correct=stats['total_correct'],
            total_wrong=stats['total_wrong'],
            kecepatan=stats['kecepatan'],
            ketelitian=stats['ketelitian'],
            stabilitas_kerja=stats['stabilitas_kerja'],
            ketahanan_kerja=stats['ketahanan_kerja']
        )
        db.session.add(test_result)
        
        # Delete active test
        db.session.delete(active_test)
        db.session.commit()
        
        return jsonify({'success': True, 'test_id': test_result.id})
    
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/next_session', methods=['POST'])
@login_required
def next_session():
    """Move to next session and reset session timer"""
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if not active_test:
        return jsonify({'success': False, 'error': 'No active test found'}), 404
    
    # Get test configuration
    config = get_test_config()
    
    # Validate current session time has passed
    elapsed_seconds = (datetime.utcnow() - active_test.session_start_time).total_seconds()
    
    if elapsed_seconds < config.session_duration:
        return jsonify({
            'success': False,
            'error': 'Session not finished yet'
        }), 400
    
    # Move to next session
    active_test.current_session += 1
    active_test.session_start_time = datetime.utcnow()  # Reset session timer
    active_test.last_activity = datetime.utcnow()
    
    db.session.commit()
    
    # Get total sessions from sessions_data
    sessions_data = json.loads(active_test.sessions_data)
    total_sessions = len(sessions_data)
    
    # Check if test is complete
    if active_test.current_session >= total_sessions:
        return jsonify({
            'success': True,
            'test_complete': True
        })
    
    return jsonify({
        'success': True,
        'test_complete': False,
        'current_session': active_test.current_session
    })

@app.route('/result')
@login_required
def result():
    # Get active test from database
    active_test = ActiveTest.query.filter_by(user_id=current_user.id).first()
    
    if not active_test:
        flash('Tidak ada data tes yang ditemukan.', 'warning')
        return redirect(url_for('user_dashboard'))
    
    sessions_data = json.loads(active_test.sessions_data)
    stats = calculate_statistics(sessions_data)
    
    # Save to test results
    test_result = TestResult(
        user_id=current_user.id,
        sessions_data=active_test.sessions_data,
        total_answered=stats['total_answered'],
        total_correct=stats['total_correct'],
        total_wrong=stats['total_wrong'],
        kecepatan=stats['kecepatan'],
        ketelitian=stats['ketelitian'],
        stabilitas_kerja=stats['stabilitas_kerja'],
        ketahanan_kerja=stats['ketahanan_kerja']
    )
    db.session.add(test_result)
    
    # Delete active test
    db.session.delete(active_test)
    db.session.commit()
    
    # Regular users get thank you page, admins can see results
    if current_user.is_admin:
        return render_template('result.html', sessions=sessions_data, stats=stats, show_full_result=True)
    else:
        return render_template('thankyou.html', test_id=test_result.id)

@app.route('/view_result/<int:test_id>')
@login_required
def view_result(test_id):
    test = TestResult.query.get_or_404(test_id)
    
    # Check authorization - ONLY ADMIN can view results
    if not current_user.is_admin:
        flash('Hanya admin yang dapat melihat hasil tes detail!', 'danger')
        return redirect(url_for('user_dashboard'))
    
    sessions = json.loads(test.sessions_data)
    stats = {
        'session_stats': [],
        'total_answered': test.total_answered,
        'total_correct': test.total_correct,
        'total_wrong': test.total_wrong,
        'kecepatan': test.kecepatan,
        'ketelitian': test.ketelitian,
        'stabilitas_kerja': test.stabilitas_kerja,
        'ketahanan_kerja': test.ketahanan_kerja
    }
    
    # Recalculate session stats
    for i, session_data in enumerate(sessions):
        answered = len(session_data)
        correct = sum(1 for item in session_data if item['is_correct'])
        accuracy = (correct / answered * 100) if answered > 0 else 0
        
        stats['session_stats'].append({
            'session': i + 1,
            'answered': answered,
            'correct': correct,
            'wrong': answered - correct,
            'accuracy': round(accuracy, 2)
        })
    
    return render_template('result.html', sessions=sessions, stats=stats, test_date=test.test_date, show_full_result=True)

def calculate_statistics(sessions):
    """Calculate test statistics - handles incomplete tests"""
    session_stats = []
    total_correct = 0
    total_answered = 0
    
    # Calculate per session
    for i, session_data in enumerate(sessions):
        answered = len(session_data)
        correct = sum(1 for item in session_data if item['is_correct'])
        accuracy = (correct / answered * 100) if answered > 0 else 0
        
        session_stats.append({
            'session': i + 1,
            'answered': answered,
            'correct': correct,
            'wrong': answered - correct,
            'accuracy': round(accuracy, 2)
        })
        
        total_correct += correct
        total_answered += answered
    
    # 1. KECEPATAN = Rata-rata jumlah soal yang dijawab per sesi
    # Hanya hitung sesi yang ada jawaban (tidak termasuk sesi kosong)
    sessions_with_answers = [len(s) for s in sessions if len(s) > 0]
    if sessions_with_answers:
        kecepatan = sum(sessions_with_answers) / len(sessions_with_answers)
    else:
        kecepatan = 0
    
    # 2. KETELITIAN = (Jumlah benar / Total jawaban) × 100
    ketelitian = (total_correct / total_answered * 100) if total_answered > 0 else 0
    
    # 3. STABILITAS KERJA = Konsistensi kecepatan (semakin kecil std dev, semakin stabil)
    # Hitung standard deviation dari jumlah jawaban per sesi (yang ada jawaban)
    if len(sessions_with_answers) > 1:
        std_dev = statistics.stdev(sessions_with_answers)
        mean = statistics.mean(sessions_with_answers)
        # Stabilitas = 100 - (coefficient of variation), max 100
        coefficient_variation = (std_dev / mean * 100) if mean > 0 else 0
        stabilitas_kerja = max(0, 100 - coefficient_variation)
    elif len(sessions_with_answers) == 1:
        stabilitas_kerja = 100  # Perfect stability if only 1 session
    else:
        stabilitas_kerja = 0  # No data
    
    # 4. KETAHANAN KERJA = Konsistensi akurasi dari awal hingga akhir
    # Bandingkan akurasi 3 sesi pertama vs 3 sesi terakhir (yang ada jawaban)
    sessions_with_data = [s for s in sessions if len(s) > 0]
    
    if len(sessions_with_data) >= 6:
        # Ambil 3 awal dan 3 akhir
        first_three = sessions_with_data[:3]
        last_three = sessions_with_data[-3:]
    elif len(sessions_with_data) >= 2:
        # Jika kurang dari 6 sesi, bagi 2
        mid = len(sessions_with_data) // 2
        first_three = sessions_with_data[:mid]
        last_three = sessions_with_data[mid:]
    else:
        # Tidak cukup data untuk perbandingan
        first_three = sessions_with_data
        last_three = sessions_with_data
    
    first_correct = sum(sum(1 for item in s if item['is_correct']) for s in first_three)
    first_total = sum(len(s) for s in first_three)
    last_correct = sum(sum(1 for item in s if item['is_correct']) for s in last_three)
    last_total = sum(len(s) for s in last_three)
    
    first_acc = (first_correct / first_total * 100) if first_total > 0 else 0
    last_acc = (last_correct / last_total * 100) if last_total > 0 else 0
    
    # Ketahanan = 100 - |penurunan akurasi|
    # Semakin kecil perbedaan, semakin baik ketahanan
    ketahanan_kerja = max(0, 100 - abs(first_acc - last_acc))
    
    return {
        'session_stats': session_stats,
        'total_answered': total_answered,
        'total_correct': total_correct,
        'total_wrong': total_answered - total_correct,
        'kecepatan': round(kecepatan, 2),
        'ketelitian': round(ketelitian, 2),
        'stabilitas_kerja': round(stabilitas_kerja, 2),
        'ketahanan_kerja': round(ketahanan_kerja, 2)
    }

# Initialize database and create admin
@app.before_request
def create_tables():
    db.create_all()
    
    # Create default admin if not exists
    admin = User.query.filter_by(username='admin').first()
    if not admin:
        admin = User(username='admin', email='admin@paulitest.com', is_admin=True)
        admin.set_password('admin123')
        db.session.add(admin)
        db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)