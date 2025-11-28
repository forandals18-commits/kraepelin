# 📊 Aplikasi Tes Pauli

Aplikasi web untuk melakukan Tes Pauli (tes psikologi) dengan sistem authentication, database, dan analytics lengkap.

## ✨ Features

### 👤 User Features
- ✅ Registrasi & Login
- ✅ Dashboard pribadi
- ✅ Tes Pauli 10 sesi (30 detik per sesi)
- ✅ Riwayat tes dengan detail lengkap
- ✅ Grafik performa per sesi
- ✅ Export hasil ke CSV/Excel
- ✅ Auto-resume jika refresh
- ✅ Anti-cheat (server-side timer)

### 👑 Admin Features
- ✅ Dashboard admin
- ✅ Kelola users
- ✅ Monitoring semua tes
- ✅ Analytics & charts
- ✅ Leaderboard
- ✅ Export semua data (CSV/Excel)

### 📈 Metrik Psikologis
- Ketelitian
- Ketahanan Kerja
- Konsentrasi Kerja
- Stabilitas Kerja
- Tempo Kerja

## 🚀 Tech Stack

- **Backend:** Flask (Python)
- **Database:** SQLite (dev) / PostgreSQL (production)
- **Authentication:** Flask-Login
- **Frontend:** HTML, CSS, JavaScript
- **Charts:** Chart.js

## 📦 Installation

### Local Development

1. **Clone repository:**
```bash
git clone https://github.com/YOUR_USERNAME/pauli-test.git
cd pauli-test
```

2. **Create virtual environment:**
```bash
python -m venv venv
source venv/bin/activate  # Mac/Linux
# atau
venv\Scripts\activate  # Windows
```

3. **Install dependencies:**
```bash
pip install -r requirements.txt
```

4. **Run application:**
```bash
python app.py
```

5. **Open browser:**
```
http://127.0.0.1:5000
```

### Default Admin Account
- **Username:** admin
- **Password:** admin123

## 🌐 Deploy to Railway

1. **Push ke GitHub** (lihat instruksi di bawah)

2. **Login ke Railway:**
   - Buka [railway.app](https://railway.app)
   - Login dengan GitHub

3. **Create New Project:**
   - Click "New Project"
   - Select "Deploy from GitHub repo"
   - Pilih repository `pauli-test`

4. **Configure Environment Variables:**
   - Add variable: `SECRET_KEY` = `your-secret-key-here`
   - Railway akan auto-detect Flask app

5. **Deploy:**
   - Railway akan otomatis deploy
   - Tunggu build selesai
   - Klik "View Logs" untuk monitoring

6. **Access App:**
   - Railway akan generate URL publik
   - Contoh: `pauli-test-production.up.railway.app`

## 📝 Environment Variables

Untuk production, set environment variables berikut:

```bash
SECRET_KEY=your-super-secret-key-here
DATABASE_URL=postgresql://... (optional, Railway auto-provide)
```

## 🗂️ Project Structure

```
pauli-test/
├── app.py                 # Main application
├── requirements.txt       # Dependencies
├── Procfile              # Railway/Heroku config
├── runtime.txt           # Python version
├── .gitignore
├── README.md
└── templates/
    ├── login.html
    ├── register.html
    ├── user_dashboard.html
    ├── admin_dashboard.html
    ├── admin_analytics.html
    ├── admin_user_detail.html
    ├── test.html
    └── result.html
```

## 🔒 Security Features

- ✅ Password hashing (werkzeug)
- ✅ Login required decorators
- ✅ Role-based access control
- ✅ Server-side timer validation
- ✅ Anti-cheat protection
- ✅ Session management

## 📊 Database Schema

### Users
- id, username, email, password_hash, is_admin, created_at

### TestResult
- id, user_id, test_date, sessions_data (JSON), metrics

### ActiveTest
- id, user_id, sessions_data, current_session, session_start_time

## 🤝 Contributing

Pull requests are welcome! For major changes, please open an issue first.

## 📄 License

MIT License

## 👨‍💻 Developer

Developed with ❤️ using Flask and Claude AI

---

**Happy Testing! 🎯**