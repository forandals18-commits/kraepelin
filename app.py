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
    
    # Get test history
    tests = TestResult.query.filter_by(user_id=current_user.id).order_by(TestResult.test_date.desc()).all()
    
    # Debug: print to console
    print(f"DEBUG: User {current_user.username} has {len(tests)} tests")
    for test in tests:
        print(f"  - Test ID: {test.id}, Date: {test.test_date}, Kecepatan: {test.kecepatan}, Ketelitian: {test.ketelitian}")
    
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
        avg_stabilitas = sum(t.stabilitas_kerja for t in all_tests) / total_tests
        avg_kecepatan = sum(t.kecepatan for t in all_tests) / total_tests
    else:
        avg_ketelitian = avg_ketahanan = avg_stabilitas = avg_kecepatan = 0
    
    # Top performers
    if all_tests:
        top_ketelitian = sorted(all_tests, key=lambda x: x.ketelitian, reverse=True)[:5]
        top_tempo = sorted(all_tests, key=lambda x: x.kecepatan, reverse=True)[:5]
    else:
        top_ketelitian = []
        top_tempo = []
    
    # User performance data for chart
    user_stats = []
    for user in users:
        user_tests = [t for t in all_tests if t.user_id == user.id]
        if user_tests:
            avg_user_ketelitian = sum(t.ketelitian for t in user_tests) / len(user_tests)
            avg_user_kecepatan = sum(t.kecepatan for t in user_tests) / len(user_tests)
            user_stats.append({
                'username': user.username,
                'total_tests': len(user_tests),
                'avg_ketelitian': round(avg_user_ketelitian, 2),
                'avg_kecepatan': round(avg_user_kecepatan, 2)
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
                         avg_stabilitas=round(avg_stabilitas, 2),
                         avg_kecepatan=round(avg_kecepatan, 2),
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
    csv_content += "User,Tanggal Tes,Total Soal,Benar,Salah,Ketelitian (%),Ketahanan Kerja (%),Stabilitas Kerja (%),Kecepatan\n"
    
    for test in all_tests:
        csv_content += f"{test.user.username},{test.test_date.strftime('%d/%m/%Y %H:%M')},{test.total_answered},{test.total_correct},{test.total_wrong},{test.ketelitian},{test.ketahanan_kerja},{test.stabilitas_kerja},{test.kecepatan}\n"
    
    # Return as downloadable file
    from flask import Response
    return Response(
        csv_content,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename=data_lengkap_pauli_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"}
    )

def interpret_score(value, metric_type):
    """
    Interpretasi skor menjadi skala 1-5
    1 = Sangat Kurang
    2 = Kurang
    3 = Cukup
    4 = Baik
    5 = Sangat Baik
    """
    if metric_type == 'ketelitian':
        # Ketelitian berdasarkan persentase
        if value >= 90:
            return 5
        elif value >= 80:
            return 4
        elif value >= 70:
            return 3
        elif value >= 60:
            return 2
        else:
            return 1
    
    elif metric_type == 'ketahanan':
        # Ketahanan kerja berdasarkan persentase
        if value >= 90:
            return 5
        elif value >= 80:
            return 4
        elif value >= 70:
            return 3
        elif value >= 60:
            return 2
        else:
            return 1
    
    elif metric_type == 'stabilitas':
        # Stabilitas kerja berdasarkan persentase
        if value >= 90:
            return 5
        elif value >= 80:
            return 4
        elif value >= 70:
            return 3
        elif value >= 60:
            return 2
        else:
            return 1
    
    elif metric_type == 'kecepatan':
        # Kecepatan berdasarkan total soal (sesuai D-Class)
        if value >= 125:
            return 5  # Sangat Baik
        elif value >= 100:
            return 4  # Baik
        elif value >= 75:
            return 3  # Cukup
        elif value >= 50:
            return 2  # Kurang
        else:
            return 1  # Sangat Kurang

def calculate_final_score(ketelitian_score, ketahanan_score, stabilitas_score, kecepatan_score):
    """
    Hitung skor akhir dalam skala 20-100
    Formula: rata-rata × 20
    Hasil: 20 - 100
    """
    total = ketelitian_score + ketahanan_score + stabilitas_score + kecepatan_score
    average = total / 4
    final_score = average * 20
    return round(final_score, 2)

@app.route('/admin/export_excel')
@login_required
def admin_export_excel():
    if not current_user.is_admin:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403
    
    users = User.query.filter_by(is_admin=False).all()
    all_tests = TestResult.query.order_by(TestResult.test_date.desc()).all()
    
    # Create HTML table for Excel export
    html = '<html><head><meta charset="utf-8"><style>'
    html += 'table { border-collapse: collapse; width: 100%; margin-bottom: 30px; font-family: Arial, sans-serif; }'
    html += 'th { background-color: #667eea; color: white; padding: 12px; border: 1px solid #ddd; text-align: center; font-weight: bold; }'
    html += 'td { padding: 10px; border: 1px solid #ddd; text-align: center; }'
    html += 'td.left { text-align: left; }'
    html += '.section-header { background-color: #764ba2; font-weight: bold; font-size: 11pt; }'
    html += '.score-1 { background-color: #ffcccc; }'  # Sangat Kurang - Merah muda
    html += '.score-2 { background-color: #ffe6cc; }'  # Kurang - Orange muda
    html += '.score-3 { background-color: #ffffcc; }'  # Cukup - Kuning muda
    html += '.score-4 { background-color: #d9f2d9; }'  # Baik - Hijau muda
    html += '.score-5 { background-color: #ccffcc; }'  # Sangat Baik - Hijau
    html += 'h1 { color: #667eea; }'
    html += 'h2 { color: #667eea; margin-top: 30px; border-bottom: 2px solid #667eea; padding-bottom: 5px; }'
    html += '.info { color: #666; margin-bottom: 20px; }'
    html += '.legend { margin: 20px 0; padding: 15px; background-color: #f5f5f5; border-radius: 5px; }'
    html += '.legend-title { font-weight: bold; margin-bottom: 10px; color: #667eea; }'
    html += '.legend-item { display: inline-block; margin-right: 20px; padding: 5px 10px; border-radius: 3px; }'
    html += '</style></head><body>'
    
    html += '<h1>📊 Data Hasil Tes Kraepelin</h1>'
    html += f'<p class="info"><strong>Tanggal Export:</strong> {datetime.now().strftime("%d/%m/%Y %H:%M:%S")}</p>'
    
    # Legenda Interpretasi
    html += '<div class="legend">'
    html += '<div class="legend-title">Legenda Interpretasi Skor (1-5):</div>'
    html += '<span class="legend-item score-1">1 = Sangat Kurang (20)</span>'
    html += '<span class="legend-item score-2">2 = Kurang (40)</span>'
    html += '<span class="legend-item score-3">3 = Cukup (60)</span>'
    html += '<span class="legend-item score-4">4 = Baik (80)</span>'
    html += '<span class="legend-item score-5">5 = Sangat Baik (100)</span>'
    html += '</div>'
    
    # Tabel Utama - Format untuk perhitungan psikotes
    html += '<h2>📋 Tabel Master - Hasil Tes Kraepelin</h2>'
    html += '<table>'
    html += '<tr>'
    html += '<th rowspan="2">No</th>'
    html += '<th rowspan="2">Nama Peserta</th>'
    html += '<th rowspan="2">Email</th>'
    html += '<th rowspan="2">Tanggal Tes</th>'
    html += '<th colspan="3" class="section-header">Data Mentah</th>'
    html += '<th colspan="4" class="section-header">Interpretasi Skor (1-5)</th>'
    html += '<th rowspan="2">Skor Akhir<br>(20-100)</th>'
    html += '</tr>'
    
    html += '<tr>'
    # Data Mentah
    html += '<th>Total Soal</th>'
    html += '<th>Benar</th>'
    html += '<th>Salah</th>'
    # Interpretasi Skor
    html += '<th>Ketelitian<br>(%)</th>'
    html += '<th>Ketahanan<br>(%)</th>'
    html += '<th>Stabilitas<br>(%)</th>'
    html += '<th>Kecepatan<br>(Soal)</th>'
    html += '</tr>'
    
    # Isi data
    no = 1
    for test in all_tests:
        # Hitung interpretasi untuk setiap metrik
        ketelitian_score = interpret_score(test.ketelitian, 'ketelitian')
        ketahanan_score = interpret_score(test.ketahanan_kerja, 'ketahanan')
        stabilitas_score = interpret_score(test.stabilitas_kerja, 'stabilitas')
        kecepatan_score = interpret_score(test.total_answered, 'kecepatan')
        
        # Hitung skor akhir
        final_score = calculate_final_score(ketelitian_score, ketahanan_score, stabilitas_score, kecepatan_score)
        
        html += '<tr>'
        html += f'<td>{no}</td>'
        html += f'<td class="left">{test.user.username}</td>'
        html += f'<td class="left">{test.user.email}</td>'
        html += f'<td>{test.test_date.strftime("%d/%m/%Y %H:%M")}</td>'
        
        # Data Mentah
        html += f'<td>{test.total_answered}</td>'
        html += f'<td>{test.total_correct}</td>'
        html += f'<td>{test.total_wrong}</td>'
        
        # Interpretasi Skor dengan warna
        html += f'<td class="score-{ketelitian_score}"><strong>{ketelitian_score}</strong><br><small>({test.ketelitian}%)</small></td>'
        html += f'<td class="score-{ketahanan_score}"><strong>{ketahanan_score}</strong><br><small>({test.ketahanan_kerja}%)</small></td>'
        html += f'<td class="score-{stabilitas_score}"><strong>{stabilitas_score}</strong><br><small>({test.stabilitas_kerja}%)</small></td>'
        html += f'<td class="score-{kecepatan_score}"><strong>{kecepatan_score}</strong><br><small>({test.total_answered} soal)</small></td>'
        
        # Skor Akhir dengan warna berdasarkan nilai
        final_score_class = f"score-{round(final_score)}"
        html += f'<td class="{final_score_class}"><strong style="font-size: 14pt;">{final_score}</strong></td>'
        
        html += '</tr>'
        no += 1
    
    html += '</table>'
    
    # Tabel Detail Raw Data (untuk referensi)
    html += '<h2>📈 Detail Data Mentah Per Peserta</h2>'
    html += '<table>'
    html += '<tr>'
    html += '<th>No</th>'
    html += '<th>Nama Peserta</th>'
    html += '<th>Tanggal Tes</th>'
    html += '<th>Total Soal</th>'
    html += '<th>Benar</th>'
    html += '<th>Salah</th>'
    html += '<th>Ketelitian (%)</th>'
    html += '<th>Ketahanan (%)</th>'
    html += '<th>Stabilitas (%)</th>'
    html += '<th>Kecepatan (Soal)</th>'
    html += '</tr>'
    
    no = 1
    for test in all_tests:
        html += '<tr>'
        html += f'<td>{no}</td>'
        html += f'<td class="left">{test.user.username}</td>'
        html += f'<td>{test.test_date.strftime("%d/%m/%Y %H:%M")}</td>'
        html += f'<td>{test.total_answered}</td>'
        html += f'<td>{test.total_correct}</td>'
        html += f'<td>{test.total_wrong}</td>'
        html += f'<td>{test.ketelitian}</td>'
        html += f'<td>{test.ketahanan_kerja}</td>'
        html += f'<td>{test.stabilitas_kerja}</td>'
        html += f'<td>{test.total_answered}</td>'
        html += '</tr>'
        no += 1
    
    html += '</table>'
    
    # Footer dengan keterangan
    html += '<div style="margin-top: 30px; padding: 15px; background-color: #f0f0f0; border-radius: 5px;">'
    html += '<h3 style="color: #667eea;">Catatan:</h3>'
    html += '<ul style="line-height: 1.8;">'
    html += '<li><strong>Ketelitian:</strong> Kemampuan menjawab dengan benar (akurasi)</li>'
    html += '<li><strong>Ketahanan:</strong> Konsistensi performa dari awal hingga akhir tes</li>'
    html += '<li><strong>Stabilitas:</strong> Konsistensi kecepatan mengerjakan per sesi</li>'
    html += '<li><strong>Kecepatan:</strong> Total jumlah soal yang dikerjakan</li>'
    html += '<li><strong>Skor Akhir:</strong> Rata-rata dari 4 metrik × 20 (rentang 20-100)</li>'
    html += '<li><strong>Konversi:</strong> 1→20, 2→40, 3→60, 4→80, 5→100</li>'
    html += '</ul>'
    html += '</div>'
    
    html += '</body></html>'
    
    from flask import Response
    return Response(
        html,
        mimetype="application/vnd.ms-excel",
        headers={"Content-disposition": f"attachment; filename=hasil_kraepelin_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xls"}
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
    """
    Calculate test statistics based on Kraepelin/Pauli standard
    
    Metrics:
    1. Kecepatan = Total soal dikerjakan (D)
    2. Ketelitian = (1 - Kesalahan/Dmax) × 100
    3. Stabilitas Kerja = Konsistensi kecepatan
    4. Ketahanan Kerja = Konsistensi akurasi
    """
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
    
    # Calculate total wrong answers
    total_wrong = total_answered - total_correct
    
    # ============================================================
    # 1. KECEPATAN = Total soal yang dikerjakan (D)
    # ============================================================
    kecepatan = total_answered
    
    # Determine D-Class and category
    if kecepatan <= 49:
        d_class = "K1"
        d_max = 49
        kategori_kecepatan = "Sangat Kurang"
    elif kecepatan <= 74:
        d_class = "K2"
        d_max = 74
        kategori_kecepatan = "Kurang"
    elif kecepatan <= 99:
        d_class = "K3"
        d_max = 99
        kategori_kecepatan = "Cukup"
    elif kecepatan <= 124:
        d_class = "K4"
        d_max = 124
        kategori_kecepatan = "Baik"
    else:  # >= 125
        d_class = "K5"
        d_max = 200
        kategori_kecepatan = "Sangat Baik"
    
    # ============================================================
    # 2. KETELITIAN = (1 - Kesalahan/Dmax) × 100
    # ============================================================
    # Dmax is the upper bound of the D-Class
    if d_max > 0:
        ketelitian = (1 - (total_answered / d_max)) * 100
        # Ensure ketelitian is between 0-100
        ketelitian = max(0, min(100, ketelitian))
    else:
        ketelitian = 0
    # ============================================================
    # 3. STABILITAS KERJA = Konsistensi kecepatan per sesi
    # ============================================================
    # Calculate standard deviation of answered counts per session
    sessions_with_answers = [len(s) for s in sessions if len(s) > 0]
    
    if len(sessions_with_answers) > 1:
        std_dev = statistics.stdev(sessions_with_answers)
        mean = statistics.mean(sessions_with_answers)
        # Coefficient of variation (lower is better)
        if mean > 0:
            cv = (std_dev / mean) * 100
            # Stabilitas = 100 - CV (max 100, min 0)
            stabilitas_kerja = max(0, min(100, 100 - cv))
        else:
            stabilitas_kerja = 0
    elif len(sessions_with_answers) == 1:
        stabilitas_kerja = 100  # Perfect stability if only 1 session
    else:
        stabilitas_kerja = 0  # No data
    
    # ============================================================
    # 4. KETAHANAN KERJA = Konsistensi akurasi awal vs akhir
    # ============================================================
    # Compare accuracy of first half vs second half
    sessions_with_data = [s for s in sessions if len(s) > 0]
    
    if len(sessions_with_data) >= 2:
        # Split into two halves
        mid = len(sessions_with_data) // 2
        first_half = sessions_with_data[:mid]
        second_half = sessions_with_data[mid:]
        
        # Calculate accuracy for each half
        first_correct = sum(sum(1 for item in s if item['is_correct']) for s in first_half)
        first_total = sum(len(s) for s in first_half)
        second_correct = sum(sum(1 for item in s if item['is_correct']) for s in second_half)
        second_total = sum(len(s) for s in second_half)
        
        first_acc = (first_correct / first_total * 100) if first_total > 0 else 0
        second_acc = (second_correct / second_total * 100) if second_total > 0 else 0
        
        # Ketahanan = 100 - |difference in accuracy|
        # The smaller the difference, the better the endurance
        ketahanan_kerja = max(0, 100 - abs(first_acc - second_acc))
    else:
        # Not enough data for comparison
        ketahanan_kerja = 100 if len(sessions_with_data) == 1 else 0
    
    return {
        'session_stats': session_stats,
        'total_answered': total_answered,
        'total_correct': total_correct,
        'total_wrong': total_wrong,
        'kecepatan': kecepatan,  # Now returns total count, not average
        'd_class': d_class,
        'd_max': d_max,
        'kategori_kecepatan': kategori_kecepatan,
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