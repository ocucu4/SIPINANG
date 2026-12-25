from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import hmac
from datetime import datetime, timedelta
from functools import wraps
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from flask import Flask, abort, flash, g, redirect, render_template, request, send_file, session, url_for
from flask_login import (
    LoginManager,
    UserMixin,
    current_user,
    login_required,
    login_user,
    logout_user,
)
from flask_wtf.csrf import CSRFError, CSRFProtect
from openpyxl import load_workbook
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
ON_VERCEL = os.environ.get("VERCEL") == "1"
POSTGRES_URL = os.environ.get("SIPINANG_POSTGRES_URL") or (
    os.environ.get("POSTGRES_URL") if ON_VERCEL else None
)
if ON_VERCEL and not POSTGRES_URL:
    raise RuntimeError("Hubungkan Supabase ke proyek Vercel sebelum menjalankan SIPINANG.")
if POSTGRES_URL:
    from postgres_store import PostgresStore

INSTANCE_DIR = BASE_DIR / "instance"
DATABASE = Path(os.environ.get("SIPINANG_DATABASE", str(INSTANCE_DIR / "sipinang.db")))
TEMPLATE_FILE = BASE_DIR / "static" / "downloads" / "template_basis_pengetahuan_SIPINANG.xlsx"
STAGING_DIR = INSTANCE_DIR / "import_staging"
BACKUP_DIR = INSTANCE_DIR / "backups"
if not POSTGRES_URL:
    for private_dir in (INSTANCE_DIR, STAGING_DIR, BACKUP_DIR):
        private_dir.mkdir(parents=True, exist_ok=True)
        try:
            private_dir.chmod(0o700)
        except OSError:
            pass
SECRET_FILE = INSTANCE_DIR / "secret_key.txt"
ALLOWED_EXPERT_CF = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)


def load_or_create_secret() -> str:
    """Use an environment secret when deployed, otherwise persist a local random key."""
    configured = os.environ.get("SIPINANG_SECRET_KEY", "").strip()
    if POSTGRES_URL and len(configured) < 32:
        raise RuntimeError("Atur SIPINANG_SECRET_KEY acak minimal 32 karakter untuk PostgreSQL.")
    if configured:
        return configured
    if SECRET_FILE.exists():
        return SECRET_FILE.read_text(encoding="utf-8").strip()
    secret = secrets.token_urlsafe(48)
    SECRET_FILE.write_text(secret, encoding="utf-8")
    try:
        SECRET_FILE.chmod(0o600)
    except OSError:
        pass
    return secret


app = Flask(__name__)
app.config.update(
    SECRET_KEY=load_or_create_secret(),
    DATABASE=str(DATABASE),
    POSTGRES_ENABLED=bool(POSTGRES_URL),
    MAX_CONTENT_LENGTH=(4 if ON_VERCEL else 20) * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    # Enable this only when the app is served over HTTPS.
    SESSION_COOKIE_SECURE=ON_VERCEL or os.environ.get("SIPINANG_COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    SESSION_REFRESH_EACH_REQUEST=False,
    WTF_CSRF_TIME_LIMIT=3600,
)

csrf = CSRFProtect(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Silakan login untuk mengakses fitur tersebut."
login_manager.login_message_category = "warning"


class User(UserMixin):
    def __init__(self, row: sqlite3.Row):
        self.id = str(row["id"])
        self.username = row["username"]
        self.role = row["role"]
        self.created_at = row["created_at"]

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


@login_manager.user_loader
def load_user(user_id: str):
    try:
        numeric_id = int(user_id)
    except (TypeError, ValueError):
        return None
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE id = ?", (numeric_id,)).fetchone()
    return User(row) if row else None


def get_db():
    if "db" not in g:
        if POSTGRES_URL:
            g.db = PostgresStore(POSTGRES_URL)
            return g.db
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 5000")
    return g.db


@app.teardown_appcontext
def close_db(_error=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _ensure_column(db: sqlite3.Connection, table: str, column: str, declaration: str) -> None:
    existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def init_db() -> str | None:
    """Create tables, migrate a v2 database, and bootstrap the first admin account."""
    if POSTGRES_URL:
        raise RuntimeError("Gunakan provision.py untuk inisialisasi PostgreSQL.")
    db = sqlite3.connect(app.config["DATABASE"])
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS diseases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            handling TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS symptoms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            disease_id INTEGER NOT NULL,
            symptom_id INTEGER NOT NULL,
            cf_expert REAL NOT NULL CHECK (cf_expert >= 0 AND cf_expert <= 1),
            UNIQUE(disease_id, symptom_id),
            FOREIGN KEY (disease_id) REFERENCES diseases(id) ON DELETE CASCADE,
            FOREIGN KEY (symptom_id) REFERENCES symptoms(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS diagnosis_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            patient_label TEXT DEFAULT '',
            selected_symptoms TEXT NOT NULL,
            results TEXT NOT NULL,
            user_id INTEGER,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            client_ip TEXT NOT NULL,
            attempted_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS admin_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_user_id INTEGER,
            action TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id INTEGER,
            summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (admin_user_id) REFERENCES users(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_login_attempts_lookup
            ON login_attempts(username, client_ip, attempted_at);
        """
    )

    # Additive migrations preserve knowledge data created in SIPINANG v1/v2.
    for column, declaration in [
        ("local_name", "TEXT DEFAULT ''"),
        ("scientific_name", "TEXT DEFAULT ''"),
        ("prevention", "TEXT DEFAULT ''"),
        ("source_reference", "TEXT DEFAULT ''"),
    ]:
        _ensure_column(db, "diseases", column, declaration)
    for column, declaration in [
        ("expert_note", "TEXT DEFAULT ''"),
        ("source_reference", "TEXT DEFAULT ''"),
    ]:
        _ensure_column(db, "rules", column, declaration)
    _ensure_column(db, "diagnosis_history", "user_id", "INTEGER")
    # Riwayat lama tetap memiliki kunci NULL. SQLite mengizinkan beberapa NULL.
    _ensure_column(db, "diagnosis_history", "submission_key", "TEXT")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_history_submission "
        "ON diagnosis_history(user_id, submission_key)"
    )
    _ensure_column(db, "diseases", "is_active", "INTEGER NOT NULL DEFAULT 1")
    _ensure_column(db, "symptoms", "is_active", "INTEGER NOT NULL DEFAULT 1")
    _ensure_column(db, "rules", "is_active", "INTEGER NOT NULL DEFAULT 1")

    admin_row = db.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
    generated_password = None
    if admin_row is None:
        configured_password = os.environ.get("SIPINANG_ADMIN_PASSWORD", "").strip()
        if configured_password and len(configured_password) < 12:
            raise ValueError("SIPINANG_ADMIN_PASSWORD harus minimal 12 karakter.")
        generated_password = configured_password or secrets.token_urlsafe(15)
        db.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'admin')",
            ("admin", generate_password_hash(generated_password),),
        )
        admin_id = db.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()[0]
        # Historical rows created before accounts existed are assigned to the initial administrator.
        db.execute("UPDATE diagnosis_history SET user_id = ? WHERE user_id IS NULL", (admin_id,))
    db.commit()
    db.close()
    return generated_password


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            flash("Halaman tersebut hanya dapat diakses oleh Admin.", "danger")
            return redirect(url_for("index"))
        return view(*args, **kwargs)
    return wrapped


def combine_positive_cf(values: list[float]) -> float:
    """Combine positive CF evidence values in sequence."""
    combined = 0.0
    for value in values:
        combined = combined + value * (1.0 - combined)
    return max(0.0, min(combined, 1.0))


def calculate_diagnoses(selected_confidences: dict[int, float]) -> list[dict]:
    """Calculate each diagnosis from expert weight × user's confidence per matched symptom."""
    db = get_db()
    diseases = db.execute("SELECT * FROM diseases WHERE is_active = 1 ORDER BY name").fetchall()
    output = []

    for disease in diseases:
        matched_rules = db.execute(
            """
            SELECT s.id AS symptom_id, s.code, s.name AS symptom_name,
                   r.cf_expert, r.expert_note, r.source_reference
            FROM rules r
            JOIN symptoms s ON s.id = r.symptom_id
            WHERE r.disease_id = ? AND r.is_active = 1 AND s.is_active = 1
            ORDER BY s.code
            """,
            (disease["id"],),
        ).fetchall()

        evidence = []
        matched_symptoms = []
        for rule in matched_rules:
            user_cf = selected_confidences.get(rule["symptom_id"], 0.0)
            evidence_cf = float(rule["cf_expert"]) * user_cf
            # Zero-valued relationships do not add support to this diagnosis.
            if evidence_cf <= 0:
                continue
            evidence.append(evidence_cf)
            matched_symptoms.append(
                {
                    "code": rule["code"],
                    "name": rule["symptom_name"],
                    "cf_expert": float(rule["cf_expert"]),
                    "cf_user": user_cf,
                    "cf_evidence": evidence_cf,
                    "expert_note": rule["expert_note"] or "",
                    "source_reference": rule["source_reference"] or "",
                }
            )

        if evidence:
            final_cf = combine_positive_cf(evidence)
            output.append(
                {
                    "disease_id": disease["id"],
                    "name": disease["name"],
                    "local_name": disease["local_name"] or "",
                    "scientific_name": disease["scientific_name"] or "",
                    "description": disease["description"] or "",
                    "handling": disease["handling"] or "",
                    "prevention": disease["prevention"] or "",
                    "source_reference": disease["source_reference"] or "",
                    "cf": final_cf,
                    "percentage": round(final_cf * 100, 2),
                    "matched_symptoms": matched_symptoms,
                }
            )

    output.sort(key=lambda item: item["cf"], reverse=True)
    return output


def confidence_options() -> list[tuple[str, float]]:
    # User confidence scale follows questionnaire section G2.
    return [
        ("Tidak yakin / gejala tidak ditemukan", 0.0),
        ("Sedikit yakin", 0.2),
        ("Cukup yakin", 0.4),
        ("Yakin", 0.6),
        ("Sangat yakin", 0.8),
        ("Pasti / sangat yakin", 1.0),
    ]


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


@app.route("/")
def index():
    db = get_db()
    stats = {
        "diseases": db.execute("SELECT COUNT(*) AS total FROM diseases WHERE is_active = 1").fetchone()["total"],
        "symptoms": db.execute("SELECT COUNT(*) AS total FROM symptoms WHERE is_active = 1").fetchone()["total"],
        "rules": db.execute("SELECT COUNT(*) AS total FROM rules WHERE is_active = 1").fetchone()["total"],
    }
    return render_template("index.html", stats=stats)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,30}", username):
            flash("Username harus 3–30 karakter dan hanya boleh berisi huruf, angka, titik, garis bawah, atau tanda hubung.", "warning")
        elif len(password) < 8:
            flash("Kata sandi minimal 8 karakter.", "warning")
        elif password != confirm_password:
            flash("Konfirmasi kata sandi tidak sama.", "warning")
        else:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'user')",
                    (username, generate_password_hash(password)),
                )
                db.commit()
                flash("Akun pengguna berhasil dibuat. Silakan login.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                db.rollback()
                flash("Username sudah digunakan. Silakan pilih username lain.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        row = db.execute("SELECT * FROM users WHERE lower(username) = lower(?)", (username,)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            # Clear the pre-login session before creating the authenticated session.
            session.clear()
            login_user(User(row), remember=False, fresh=True)
            session.permanent = True
            db.execute("DELETE FROM login_attempts WHERE lower(username) = lower(?) AND client_ip = ?", (username, request.remote_addr or "unknown"))
            db.commit()
            flash(f"Selamat datang, {row['username']}!", "success")
            return redirect(url_for("index"))

        client_ip = request.remote_addr or "unknown"
        window_start = (datetime.now() - timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
        db.execute("DELETE FROM login_attempts WHERE attempted_at < ?", (window_start,))
        attempts = db.execute(
            "SELECT COUNT(*) AS total FROM login_attempts WHERE lower(username) = lower(?) AND client_ip = ? AND attempted_at >= ?",
            (username, client_ip, window_start),
        ).fetchone()["total"]
        if attempts >= 7:
            flash("Terlalu banyak percobaan login. Coba lagi sekitar 10 menit kemudian.", "danger")
        else:
            db.execute(
                "INSERT INTO login_attempts (username, client_ip, attempted_at) VALUES (?, ?, ?)",
                (username, client_ip, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
            db.commit()
            flash("Username atau kata sandi tidak cocok.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Kamu sudah logout.", "success")
    return redirect(url_for("index"))


@app.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        db = get_db()
        row = db.execute("SELECT * FROM users WHERE id = ?", (int(current_user.id),)).fetchone()
        if not row or not check_password_hash(row["password_hash"], current_password):
            flash("Kata sandi saat ini tidak benar.", "danger")
        elif len(new_password) < 8:
            flash("Kata sandi baru minimal 8 karakter.", "warning")
        elif new_password != confirm_password:
            flash("Konfirmasi kata sandi baru tidak sama.", "warning")
        else:
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new_password), int(current_user.id)))
            db.commit()
            flash("Kata sandi berhasil diperbarui.", "success")
            return redirect(url_for("index"))
    return render_template("change_password.html")


def _history_entry(row: sqlite3.Row) -> dict:
    results = json.loads(row["results"])
    # Gunakan presisi yang ditampilkan, tanpa mengubah CF atau urutan hasil.
    top_results = [item for item in results if item["percentage"] == results[0]["percentage"]]
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "patient_label": row["patient_label"],
        "selected_symptoms": json.loads(row["selected_symptoms"]),
        "results": results,
        "top_results": top_results,
    }


@app.route("/diagnosis", methods=["GET", "POST"])
@login_required
def diagnosis():
    db = get_db()
    symptoms = db.execute("SELECT * FROM symptoms WHERE is_active = 1 ORDER BY code").fetchall()

    if request.method == "POST":
        if not symptoms:
            flash("Belum ada data gejala. Admin perlu mengimpor basis pengetahuan tervalidasi terlebih dahulu.", "warning")
            return redirect(url_for("diagnosis"))

        patient_label = request.form.get("patient_label", "").strip()[:100]
        selected_confidences: dict[int, float] = {}
        selected_names = []
        valid_values = {value for _, value in confidence_options()}
        for symptom in symptoms:
            raw_value = request.form.get(f"symptom_{symptom['id']}", "0")
            try:
                value = float(raw_value)
            except (ValueError, TypeError):
                value = 0.0
            if value not in valid_values:
                value = 0.0
            if value > 0:
                selected_confidences[symptom["id"]] = value
                selected_names.append(
                    {"id": symptom["id"], "code": symptom["code"], "name": symptom["name"], "cf_user": value}
                )

        form_id = request.form.get("form_id", "")
        if not selected_confidences:
            flash("Pilih setidaknya satu gejala dan tingkat keyakinannya.", "warning")
        elif not re.fullmatch(r"[0-9a-f]{32}", form_id):
            flash("Formulir sudah tidak berlaku. Silakan pilih kembali gejala.", "warning")
        else:
            # Kiriman ulang identik memakai hasil yang sama. Formulir baru atau
            # pilihan yang diubah setelah menekan Kembali tetap bisa disimpan.
            payload = json.dumps([form_id, patient_label, selected_confidences], sort_keys=True)
            key = hashlib.sha256(payload.encode()).hexdigest()
            results = calculate_diagnoses(selected_confidences)
            with db:
                db.execute(
                    """INSERT INTO diagnosis_history
                       (created_at, patient_label, selected_symptoms, results, user_id, submission_key)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(user_id, submission_key) DO NOTHING""",
                    (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), patient_label,
                     json.dumps(selected_names, ensure_ascii=False), json.dumps(results, ensure_ascii=False),
                     int(current_user.id), key),
                )
            return redirect(url_for("diagnosis_result", submission_key=key), code=303)

    return render_template(
        "diagnosis.html", symptoms=symptoms, confidence_options=confidence_options(), form_id=secrets.token_hex(16)
    )


@app.get("/diagnosis/hasil/<submission_key>")
@login_required
def diagnosis_result(submission_key: str):
    row = get_db().execute(
        "SELECT * FROM diagnosis_history WHERE user_id = ? AND submission_key = ?",
        (int(current_user.id), submission_key),
    ).fetchone()
    if row is None:
        abort(404)
    return render_template("result.html", **_history_entry(row))


def _normalise_text(value) -> str:
    if value is None:
        return ""
    return " ".join(str(value).strip().split())


def _normalise_code(value) -> str:
    return _normalise_text(value).upper()


def _parse_cf(value) -> float:
    if value is None or str(value).strip() == "":
        raise ValueError("CF pakar wajib diisi")
    if isinstance(value, str):
        value = value.strip().replace(",", ".")
    parsed = float(value)
    if not any(abs(parsed - allowed) < 1e-9 for allowed in ALLOWED_EXPERT_CF):
        raise ValueError("CF pakar harus salah satu dari 0,00; 0,20; 0,40; 0,60; 0,80; atau 1,00 sesuai skala kuesioner")
    return parsed


def parse_knowledge_workbook(file_storage) -> list[dict]:
    """Validate workbook structure and return normalized rows without writing to the database."""
    filename = secure_filename(file_storage.filename or "")
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Gunakan file Excel .xlsx dari template SIPINANG.")

    try:
        workbook = load_workbook(BytesIO(file_storage.read()), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("File Excel tidak dapat dibaca. Gunakan template .xlsx SIPINANG.") from exc

    if "Data_Diagnosis" not in workbook.sheetnames:
        raise ValueError("Sheet bernama 'Data_Diagnosis' tidak ditemukan. Unduh template dari halaman Admin.")

    sheet = workbook["Data_Diagnosis"]
    headers = [_normalise_text(cell.value).lower() for cell in sheet[1]]
    required = ["nama_hama_penyakit", "kode_gejala", "nama_gejala", "cf_pakar"]
    missing = [name for name in required if name not in headers]
    if missing:
        workbook.close()
        raise ValueError("Kolom wajib tidak ditemukan: " + ", ".join(missing))
    col = {header: index for index, header in enumerate(headers)}

    rows = []
    errors = []
    for excel_row, values in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not values or all(value is None or str(value).strip() == "" for value in values):
            continue
        item = {header: (values[index] if index < len(values) else None) for header, index in col.items()}
        disease_name = _normalise_text(item.get("nama_hama_penyakit"))
        symptom_code = _normalise_code(item.get("kode_gejala"))
        symptom_name = _normalise_text(item.get("nama_gejala"))
        if not disease_name or not symptom_code or not symptom_name:
            errors.append(f"Baris {excel_row}: nama hama/penyakit, kode gejala, dan nama gejala wajib diisi.")
            continue
        if len(disease_name) > 150 or len(symptom_code) > 20 or len(symptom_name) > 180:
            errors.append(f"Baris {excel_row}: ada teks yang melebihi batas panjang kolom.")
            continue
        try:
            cf_expert = _parse_cf(item.get("cf_pakar"))
        except (ValueError, TypeError) as exc:
            errors.append(f"Baris {excel_row}: {exc}.")
            continue

        rows.append({
            "excel_row": excel_row,
            "disease_name": disease_name,
            "local_name": _normalise_text(item.get("nama_lokal")),
            "scientific_name": _normalise_text(item.get("nama_ilmiah")),
            "description": _normalise_text(item.get("deskripsi_diagnosis")),
            "symptom_code": symptom_code,
            "symptom_name": symptom_name,
            "symptom_description": _normalise_text(item.get("deskripsi_gejala")),
            "cf_expert": cf_expert,
            "expert_note": _normalise_text(item.get("catatan_pakar")),
            "handling": _normalise_text(item.get("penanganan")),
            "prevention": _normalise_text(item.get("pencegahan")),
            "source_reference": _normalise_text(item.get("sumber_referensi")),
        })

    workbook.close()
    if not rows and not errors:
        raise ValueError("Belum ada baris data untuk diimpor pada sheet Data_Diagnosis.")
    if errors:
        preview = " | ".join(errors[:8])
        more = f" (+{len(errors) - 8} kesalahan lain)" if len(errors) > 8 else ""
        raise ValueError("Impor dibatalkan. Periksa: " + preview + more)

    # Check duplicate conflicts inside the workbook before checking existing database values.
    seen_codes: dict[str, str] = {}
    seen_names: dict[str, str] = {}
    seen_pairs: set[tuple[str, str]] = set()
    for row in rows:
        code, name = row["symptom_code"], row["symptom_name"].lower()
        if code in seen_codes and seen_codes[code] != name:
            raise ValueError(f"File Excel memakai kode {code} untuk lebih dari satu nama gejala. Perbaiki kode/gejalanya.")
        if name in seen_names and seen_names[name] != code:
            raise ValueError(f"Gejala '{row['symptom_name']}' memakai kode berbeda dalam satu file. Gunakan satu kode yang sama.")
        seen_codes[code] = name
        seen_names[name] = code
        pair = (row["disease_name"].lower(), code)
        if pair in seen_pairs:
            raise ValueError(f"Pasangan diagnosis–gejala {row['disease_name']} / {code} tercantum lebih dari sekali.")
        seen_pairs.add(pair)

    # Check conflicts against existing data before showing the preview.
    db = get_db()
    for row in rows:
        symptom = db.execute("SELECT code, name FROM symptoms WHERE code = ?", (row["symptom_code"],)).fetchone()
        if symptom and symptom["name"].strip().lower() != row["symptom_name"].lower():
            raise ValueError(
                f"Baris Excel {row['excel_row']}: kode {row['symptom_code']} sudah digunakan untuk gejala '{symptom['name']}', bukan '{row['symptom_name']}'."
            )
        same_name = db.execute("SELECT code FROM symptoms WHERE lower(name) = lower(?)", (row["symptom_name"],)).fetchone()
        if same_name and same_name["code"] != row["symptom_code"]:
            raise ValueError(
                f"Baris Excel {row['excel_row']}: gejala '{row['symptom_name']}' sudah menggunakan kode {same_name['code']}. Gunakan kode yang sama."
            )
    return rows


def _audit_log(action: str, entity: str, entity_id: int | None, summary: str) -> None:
    """Write a minimal administrative audit trail for knowledge/base-data changes."""
    if not getattr(current_user, "is_authenticated", False) or not getattr(current_user, "is_admin", False):
        return
    db = get_db()
    db.execute(
        "INSERT INTO admin_audit (admin_user_id, action, entity, entity_id, summary) VALUES (?, ?, ?, ?, ?)",
        (int(current_user.id), action[:40], entity[:40], entity_id, summary[:500]),
    )


def _apply_knowledge_rows(rows: list[dict]) -> tuple[int, int]:
    """Apply previously validated rows atomically; re-check code/name conflicts before commit."""
    db = get_db()
    imported = 0
    try:
        for row in rows:
            disease = db.execute("SELECT * FROM diseases WHERE lower(name) = lower(?)", (row["disease_name"],)).fetchone()
            if disease is None:
                cursor = db.execute(
                    """INSERT INTO diseases
                       (name, local_name, scientific_name, description, handling, prevention, source_reference, is_active)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 1) RETURNING id""",
                    (row["disease_name"], row["local_name"], row["scientific_name"], row["description"],
                     row["handling"], row["prevention"], row["source_reference"]),
                )
                disease_id = cursor.fetchone()["id"]
            else:
                disease_id = disease["id"]
                db.execute(
                    """UPDATE diseases SET
                       local_name = CASE WHEN ? <> '' THEN ? ELSE local_name END,
                       scientific_name = CASE WHEN ? <> '' THEN ? ELSE scientific_name END,
                       description = CASE WHEN ? <> '' THEN ? ELSE description END,
                       handling = CASE WHEN ? <> '' THEN ? ELSE handling END,
                       prevention = CASE WHEN ? <> '' THEN ? ELSE prevention END,
                       source_reference = CASE WHEN ? <> '' THEN ? ELSE source_reference END,
                       is_active = 1
                       WHERE id = ?""",
                    (row["local_name"], row["local_name"], row["scientific_name"], row["scientific_name"],
                     row["description"], row["description"], row["handling"], row["handling"],
                     row["prevention"], row["prevention"], row["source_reference"], row["source_reference"], disease_id),
                )

            symptom = db.execute("SELECT * FROM symptoms WHERE code = ?", (row["symptom_code"],)).fetchone()
            if symptom is not None and symptom["name"].strip().lower() != row["symptom_name"].lower():
                raise ValueError(
                    f"Baris Excel {row['excel_row']}: kode {row['symptom_code']} sudah digunakan untuk gejala '{symptom['name']}', bukan '{row['symptom_name']}'."
                )
            if symptom is None:
                same_name = db.execute("SELECT * FROM symptoms WHERE lower(name) = lower(?)", (row["symptom_name"],)).fetchone()
                if same_name is not None and same_name["code"] != row["symptom_code"]:
                    raise ValueError(
                        f"Baris Excel {row['excel_row']}: gejala '{row['symptom_name']}' sudah menggunakan kode {same_name['code']}. Gunakan kode yang sama."
                    )
                cursor = db.execute(
                    "INSERT INTO symptoms (code, name, description, is_active) VALUES (?, ?, ?, 1) RETURNING id",
                    (row["symptom_code"], row["symptom_name"], row["symptom_description"]),
                )
                symptom_id = cursor.fetchone()["id"]
            else:
                symptom_id = symptom["id"]
                db.execute("UPDATE symptoms SET description = CASE WHEN ? <> '' THEN ? ELSE description END, is_active = 1 WHERE id = ?",
                           (row["symptom_description"], row["symptom_description"], symptom_id))

            existing_rule = db.execute(
                "SELECT id FROM rules WHERE disease_id = ? AND symptom_id = ?", (disease_id, symptom_id)
            ).fetchone()
            if existing_rule:
                db.execute(
                    "UPDATE rules SET cf_expert = ?, expert_note = ?, source_reference = ?, is_active = 1 WHERE id = ?",
                    (row["cf_expert"], row["expert_note"], row["source_reference"], existing_rule["id"]),
                )
            else:
                db.execute(
                    """INSERT INTO rules (disease_id, symptom_id, cf_expert, expert_note, source_reference, is_active)
                       VALUES (?, ?, ?, ?, ?, 1)""",
                    (disease_id, symptom_id, row["cf_expert"], row["expert_note"], row["source_reference"]),
                )
            imported += 1
        _audit_log("impor_excel", "basis_pengetahuan", None, f"Impor {imported} baris pasangan diagnosis-gejala.")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return imported, len(rows)



def _stage_import_rows(rows: list[dict]) -> str:
    if POSTGRES_URL:
        token = secrets.token_urlsafe(24)
        db = get_db()
        db.execute("DELETE FROM import_staging WHERE expires_at <= now()")
        db.execute("INSERT INTO import_staging (token, admin_id, payload) VALUES (?, ?, ?)",
                   (token, int(current_user.id), json.dumps(rows, ensure_ascii=False)))
        db.commit()
        return token
    # Remove stale previews; staged data is only a short-lived intermediate artifact.
    cutoff = datetime.now().timestamp() - 24 * 60 * 60
    for old_file in STAGING_DIR.glob("*.json"):
        try:
            if old_file.stat().st_mtime < cutoff:
                old_file.unlink()
        except OSError:
            pass
    token = secrets.token_urlsafe(24)
    stage_path = STAGING_DIR / f"{token}.json"
    stage_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    try:
        stage_path.chmod(0o600)
    except OSError:
        pass
    return token


def _load_staged_import(token: str) -> list[dict]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,80}", token or ""):
        raise ValueError("Pratinjau impor tidak valid atau sudah kedaluwarsa.")
    if POSTGRES_URL:
        # Consumed in the same transaction as the import. A rollback keeps the preview.
        row = get_db().execute(
            """DELETE FROM import_staging WHERE token = ? AND admin_id = ?
               AND expires_at > now() RETURNING payload""", (token, int(current_user.id))
        ).fetchone()
        if row is None:
            raise ValueError("Pratinjau sudah kedaluwarsa atau telah diproses. Unggah ulang file Excel.")
        return json.loads(row["payload"])
    path = STAGING_DIR / f"{token}.json"
    if not path.is_file():
        raise ValueError("Pratinjau impor tidak ditemukan atau sudah kedaluwarsa. Unggah ulang file Excel.")
    if path.stat().st_mtime < datetime.now().timestamp() - 24 * 60 * 60:
        path.unlink(missing_ok=True)
        raise ValueError("Pratinjau impor sudah kedaluwarsa. Unggah ulang file Excel.")
    return json.loads(path.read_text(encoding="utf-8"))


def _create_database_backup(destination: Path) -> None:
    source = sqlite3.connect(app.config["DATABASE"])
    target = sqlite3.connect(str(destination))
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()


@app.route("/admin/import/preview", methods=["POST"])
@admin_required
def admin_import_preview():
    uploaded = request.files.get("workbook")
    if not uploaded or not uploaded.filename:
        flash("Pilih file Excel .xlsx terlebih dahulu.", "warning")
        return redirect(url_for("admin"))
    try:
        rows = parse_knowledge_workbook(uploaded)
        token = _stage_import_rows(rows)
        session["pending_import_token"] = token
        return render_template("admin_import_preview.html", rows=rows, token=token)
    except (ValueError, sqlite3.IntegrityError) as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin"))


@app.route("/admin/import/confirm", methods=["POST"])
@admin_required
def admin_import_confirm():
    token = request.form.get("token", "")
    expected = session.get("pending_import_token", "")
    if not expected or not hmac.compare_digest(token, expected):
        flash("Pratinjau impor tidak cocok dengan sesi Admin. Silakan unggah ulang file.", "danger")
        return redirect(url_for("admin"))
    try:
        rows = _load_staged_import(token)
        imported, total = _apply_knowledge_rows(rows)
        if not POSTGRES_URL:
            (STAGING_DIR / f"{token}.json").unlink(missing_ok=True)
        session.pop("pending_import_token", None)
        flash(f"Impor berhasil: {total} baris pasangan diagnosis–gejala diproses.", "success")
    except (ValueError, sqlite3.IntegrityError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin"))


@app.route("/admin/import", methods=["POST"])
@admin_required
def admin_import():
    """Compatibility endpoint: all imports still pass through preview and confirmation."""
    uploaded = request.files.get("workbook")
    if not uploaded or not uploaded.filename:
        flash("Pilih file Excel .xlsx terlebih dahulu.", "warning")
        return redirect(url_for("admin"))
    try:
        rows = parse_knowledge_workbook(uploaded)
        token = _stage_import_rows(rows)
        session["pending_import_token"] = token
        return render_template("admin_import_preview.html", rows=rows, token=token)
    except (ValueError, sqlite3.IntegrityError) as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin"))


@app.route("/admin/backup", methods=["POST"])
@admin_required
def admin_backup():
    if POSTGRES_URL:
        abort(404)
    db = get_db()
    _audit_log("backup_database", "database", None, "Admin membuat cadangan database.")
    db.commit()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    temp_handle = NamedTemporaryFile(prefix="sipinang_backup_", suffix=".sqlite", dir=BACKUP_DIR, delete=False)
    backup_path = Path(temp_handle.name)
    temp_handle.close()
    try:
        _create_database_backup(backup_path)
    except Exception:
        backup_path.unlink(missing_ok=True)
        raise
    response = send_file(
        backup_path,
        as_attachment=True,
        download_name=f"SIPINANG_backup_{timestamp}.sqlite",
        mimetype="application/vnd.sqlite3",
    )
    response.headers["Cache-Control"] = "no-store, private"
    # Ensure the response closes the file before running the cleanup callback on Windows.
    response.direct_passthrough = False
    response.call_on_close(lambda: backup_path.unlink(missing_ok=True))
    return response


@app.route("/admin/restore", methods=["POST"])
@admin_required
def admin_restore():
    if POSTGRES_URL:
        abort(404)
    uploaded = request.files.get("database_backup")
    if not uploaded or not uploaded.filename:
        flash("Pilih file cadangan SIPINANG terlebih dahulu.", "warning")
        return redirect(url_for("admin"))
    extension = Path(secure_filename(uploaded.filename)).suffix.lower()
    if extension not in {".sqlite", ".db"}:
        flash("Gunakan file cadangan .sqlite atau .db dari SIPINANG.", "danger")
        return redirect(url_for("admin"))

    restore_path = INSTANCE_DIR / f"restore_{secrets.token_hex(12)}.sqlite"
    try:
        uploaded.save(restore_path)
        candidate = sqlite3.connect(str(restore_path))
        candidate.execute("PRAGMA query_only = ON")
        try:
            integrity = candidate.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {row[0] for row in candidate.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            required_tables = {"users", "diseases", "symptoms", "rules", "diagnosis_history"}
            if integrity != "ok" or not required_tables.issubset(tables):
                raise ValueError("File bukan cadangan database SIPINANG yang valid atau integritasnya bermasalah.")
            required_columns = {
                "users": {"id", "username", "password_hash", "role"},
                "diseases": {"id", "name", "description", "handling"},
                "symptoms": {"id", "code", "name", "description"},
                "rules": {"id", "disease_id", "symptom_id", "cf_expert"},
                "diagnosis_history": {"id", "created_at", "patient_label", "selected_symptoms", "results"},
            }
            for table_name, expected_columns in required_columns.items():
                actual_columns = {row[1] for row in candidate.execute(f"PRAGMA table_info({table_name})")}
                if not expected_columns.issubset(actual_columns):
                    raise ValueError(f"Struktur tabel {table_name} tidak sesuai dengan database SIPINANG.")
            if candidate.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("Relasi data pada file cadangan tidak konsisten.")
            unknown_objects = candidate.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type IN ('trigger', 'view')"
            ).fetchone()[0]
            if unknown_objects:
                raise ValueError("File cadangan mengandung objek database tambahan yang tidak dikenal.")
            invalid_roles = candidate.execute("SELECT COUNT(*) FROM users WHERE role NOT IN ('admin', 'user')").fetchone()[0]
            if invalid_roles:
                raise ValueError("File cadangan memiliki peran akun yang tidak dikenal.")
            admin_count = candidate.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
            if admin_count < 1:
                raise ValueError("File cadangan tidak memiliki akun Admin untuk masuk kembali.")
        finally:
            candidate.close()

        # Keep a pre-restore snapshot so the operation can be reversed manually if needed.
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        pre_restore = BACKUP_DIR / f"SIPINANG_sebelum_pemulihan_{timestamp}.sqlite"
        _create_database_backup(pre_restore)

        # The server is intended for a single local operator during restore.
        restoring_admin_id = int(current_user.id)
        existing_db = g.pop("db", None)
        if existing_db is not None:
            existing_db.close()
        logout_user()
        os.replace(restore_path, Path(app.config["DATABASE"]))
        init_db()
        db = get_db()
        restored_admin = db.execute("SELECT id FROM users WHERE id = ? AND role = 'admin'", (restoring_admin_id,)).fetchone()
        if restored_admin is None:
            restored_admin = db.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        db.execute(
            "INSERT INTO admin_audit (admin_user_id, action, entity, entity_id, summary) VALUES (?, ?, ?, NULL, ?)",
            (restored_admin["id"] if restored_admin else None, "restore_database", "database",
             f"Database dipulihkan. Snapshot sebelum pemulihan: {pre_restore.name}"),
        )
        db.commit()
        flash("Database berhasil dipulihkan. Silakan login kembali menggunakan akun dari file cadangan.", "success")
        return redirect(url_for("login"))
    except (OSError, sqlite3.DatabaseError, ValueError) as exc:
        flash(f"Pemulihan dibatalkan: {exc}", "danger")
        return redirect(url_for("admin"))
    finally:
        restore_path.unlink(missing_ok=True)


@app.route("/information")
def information():
    db = get_db()
    diseases = db.execute("SELECT * FROM diseases WHERE is_active = 1 ORDER BY name").fetchall()
    symptoms = db.execute("SELECT * FROM symptoms WHERE is_active = 1 ORDER BY code").fetchall()
    return render_template("information.html", diseases=diseases, symptoms=symptoms)


@app.route("/history")
@login_required
def history():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM diagnosis_history WHERE user_id = ? ORDER BY id DESC LIMIT 100",
        (int(current_user.id),),
    ).fetchall()
    entries = [_history_entry(row) for row in rows]
    return render_template("history.html", entries=entries)


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action", "")
        try:
            if action == "add_disease":
                name = _normalise_text(request.form.get("name"))
                if not name:
                    raise ValueError("Nama hama/penyakit wajib diisi.")
                cursor = db.execute(
                    """INSERT INTO diseases
                       (name, local_name, scientific_name, description, handling, prevention, source_reference)
                       VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                    (name, _normalise_text(request.form.get("local_name")),
                     _normalise_text(request.form.get("scientific_name")),
                     _normalise_text(request.form.get("description")),
                     _normalise_text(request.form.get("handling")),
                     _normalise_text(request.form.get("prevention")),
                     _normalise_text(request.form.get("source_reference"))),
                )
                _audit_log("tambah", "hama_penyakit", cursor.fetchone()["id"], f"Menambahkan data {name}.")
                db.commit()
                flash("Data hama/penyakit berhasil ditambahkan.", "success")

            elif action == "add_symptom":
                code = _normalise_code(request.form.get("code"))
                name = _normalise_text(request.form.get("name"))
                if not code or not name:
                    raise ValueError("Kode dan nama gejala wajib diisi.")
                cursor = db.execute(
                    "INSERT INTO symptoms (code, name, description) VALUES (?, ?, ?) RETURNING id",
                    (code, name, _normalise_text(request.form.get("description"))),
                )
                _audit_log("tambah", "gejala", cursor.fetchone()["id"], f"Menambahkan gejala {code} — {name}.")
                db.commit()
                flash("Data gejala berhasil ditambahkan.", "success")

            elif action == "add_rule":
                disease_id = int(request.form.get("disease_id", "0"))
                symptom_id = int(request.form.get("symptom_id", "0"))
                cf_expert = _parse_cf(request.form.get("cf_expert", "-1"))
                cursor = db.execute(
                    """INSERT INTO rules (disease_id, symptom_id, cf_expert, expert_note, source_reference)
                       VALUES (?, ?, ?, ?, ?) RETURNING id""",
                    (disease_id, symptom_id, cf_expert,
                     _normalise_text(request.form.get("expert_note")),
                     _normalise_text(request.form.get("source_reference"))),
                )
                _audit_log("tambah", "aturan_cf", cursor.fetchone()["id"], f"Menambahkan aturan dengan CF pakar {cf_expert:.2f}.")
                db.commit()
                flash("Aturan gejala dan bobot CF pakar berhasil ditambahkan.", "success")
            else:
                raise ValueError("Jenis tindakan tidak dikenal.")
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Data tidak dapat disimpan. Nama/kode mungkin sudah ada atau aturan gejala tersebut sudah terdaftar.", "danger")
        except (ValueError, TypeError) as error:
            db.rollback()
            flash(str(error), "danger")
        return redirect(url_for("admin"))

    diseases = db.execute("SELECT * FROM diseases ORDER BY is_active DESC, name").fetchall()
    symptoms = db.execute("SELECT * FROM symptoms ORDER BY is_active DESC, code").fetchall()
    rules = db.execute(
        """SELECT r.id, r.cf_expert, r.expert_note, r.source_reference, r.is_active,
                  d.id AS disease_id, d.name AS disease_name,
                  s.id AS symptom_id, s.code, s.name AS symptom_name
           FROM rules r JOIN diseases d ON d.id = r.disease_id
           JOIN symptoms s ON s.id = r.symptom_id
           ORDER BY r.is_active DESC, d.name, s.code"""
    ).fetchall()
    user_count = db.execute("SELECT COUNT(*) AS total FROM users WHERE role = 'user'").fetchone()["total"]
    audit_logs = db.execute(
        """SELECT a.*, u.username FROM admin_audit a
           LEFT JOIN users u ON u.id = a.admin_user_id
           ORDER BY a.id DESC LIMIT 40"""
    ).fetchall()
    active_diseases = [item for item in diseases if item["is_active"]]
    active_symptoms = [item for item in symptoms if item["is_active"]]
    active_rule_count = db.execute(
        """SELECT COUNT(*) AS total FROM rules r
           JOIN diseases d ON d.id = r.disease_id
           JOIN symptoms s ON s.id = r.symptom_id
           WHERE r.is_active = 1 AND d.is_active = 1 AND s.is_active = 1"""
    ).fetchone()["total"]
    stats = {
        "active_diseases": len(active_diseases),
        "active_symptoms": len(active_symptoms),
        "active_rules": active_rule_count,
    }
    return render_template("admin.html", diseases=diseases, symptoms=symptoms, rules=rules,
                           active_diseases=active_diseases, active_symptoms=active_symptoms,
                           user_count=user_count, audit_logs=audit_logs, stats=stats)


@app.route("/admin/diseases/<int:disease_id>/edit", methods=["POST"])
@admin_required
def edit_disease(disease_id: int):
    db = get_db()
    try:
        name = _normalise_text(request.form.get("name"))
        if not name:
            raise ValueError("Nama hama/penyakit wajib diisi.")
        cursor = db.execute(
            """UPDATE diseases SET name=?, local_name=?, scientific_name=?, description=?,
               handling=?, prevention=?, source_reference=? WHERE id=?""",
            (name, _normalise_text(request.form.get("local_name")),
             _normalise_text(request.form.get("scientific_name")),
             _normalise_text(request.form.get("description")),
             _normalise_text(request.form.get("handling")),
             _normalise_text(request.form.get("prevention")),
             _normalise_text(request.form.get("source_reference")), disease_id),
        )
        if cursor.rowcount == 0:
            raise ValueError("Data hama/penyakit tidak ditemukan.")
        _audit_log("ubah", "hama_penyakit", disease_id, f"Memperbarui data {name}.")
        db.commit()
        flash("Data hama/penyakit berhasil diperbarui.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Nama hama/penyakit sudah digunakan data lain.", "danger")
    except ValueError as exc:
        db.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("admin"))


@app.route("/admin/symptoms/<int:symptom_id>/edit", methods=["POST"])
@admin_required
def edit_symptom(symptom_id: int):
    db = get_db()
    try:
        code = _normalise_code(request.form.get("code"))
        name = _normalise_text(request.form.get("name"))
        if not code or not name:
            raise ValueError("Kode dan nama gejala wajib diisi.")
        cursor = db.execute("UPDATE symptoms SET code=?, name=?, description=? WHERE id=?",
                            (code, name, _normalise_text(request.form.get("description")), symptom_id))
        if cursor.rowcount == 0:
            raise ValueError("Data gejala tidak ditemukan.")
        _audit_log("ubah", "gejala", symptom_id, f"Memperbarui gejala {code} — {name}.")
        db.commit()
        flash("Data gejala berhasil diperbarui.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Kode atau nama gejala sudah digunakan data lain.", "danger")
    except ValueError as exc:
        db.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("admin"))


@app.route("/admin/rules/<int:rule_id>/edit", methods=["POST"])
@admin_required
def edit_rule(rule_id: int):
    db = get_db()
    try:
        cf_expert = _parse_cf(request.form.get("cf_expert", "-1"))
        cursor = db.execute(
            "UPDATE rules SET cf_expert=?, expert_note=?, source_reference=? WHERE id=?",
            (cf_expert, _normalise_text(request.form.get("expert_note")),
             _normalise_text(request.form.get("source_reference")), rule_id),
        )
        if cursor.rowcount == 0:
            raise ValueError("Aturan tidak ditemukan.")
        _audit_log("ubah", "aturan_cf", rule_id, f"Memperbarui aturan; CF pakar {cf_expert:.2f}.")
        db.commit()
        flash("Aturan CF berhasil diperbarui.", "success")
    except ValueError as exc:
        db.rollback()
        flash(str(exc), "danger")
    return redirect(url_for("admin"))


def _toggle_active(table: str, entity_id: int, label: str):
    if table not in {"diseases", "symptoms", "rules"}:
        raise ValueError("Tabel tidak diizinkan.")
    db = get_db()
    row = db.execute(f"SELECT is_active FROM {table} WHERE id = ?", (entity_id,)).fetchone()
    if row is None:
        flash(f"Data {label} tidak ditemukan.", "warning")
        return redirect(url_for("admin"))
    new_value = 0 if row["is_active"] else 1
    db.execute(f"UPDATE {table} SET is_active = ? WHERE id = ?", (new_value, entity_id))
    _audit_log("aktifkan" if new_value else "nonaktifkan", label, entity_id,
               f"Status data diubah menjadi {'aktif' if new_value else 'nonaktif' }.")
    db.commit()
    flash(f"Data {label} sekarang {'aktif' if new_value else 'nonaktif'}. Data tidak dihapus.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/diseases/<int:disease_id>/toggle", methods=["POST"])
@admin_required
def toggle_disease(disease_id: int):
    return _toggle_active("diseases", disease_id, "hama/penyakit")


@app.route("/admin/symptoms/<int:symptom_id>/toggle", methods=["POST"])
@admin_required
def toggle_symptom(symptom_id: int):
    return _toggle_active("symptoms", symptom_id, "gejala")


@app.route("/admin/rules/<int:rule_id>/toggle", methods=["POST"])
@admin_required
def toggle_rule(rule_id: int):
    return _toggle_active("rules", rule_id, "aturan CF")


@app.route("/admin/rules/<int:rule_id>/delete", methods=["POST"])
@admin_required
def delete_rule(rule_id: int):
    db = get_db()
    db.execute("DELETE FROM rules WHERE id = ?", (rule_id,))
    _audit_log("hapus", "aturan_cf", rule_id, "Menghapus aturan CF.")
    db.commit()
    flash("Aturan berhasil dihapus permanen.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/symptoms/<int:symptom_id>/delete", methods=["POST"])
@admin_required
def delete_symptom(symptom_id: int):
    db = get_db()
    db.execute("DELETE FROM symptoms WHERE id = ?", (symptom_id,))
    _audit_log("hapus", "gejala", symptom_id, "Menghapus gejala dan aturan terkait secara permanen.")
    db.commit()
    flash("Gejala dan aturan terkait berhasil dihapus permanen.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/diseases/<int:disease_id>/delete", methods=["POST"])
@admin_required
def delete_disease(disease_id: int):
    db = get_db()
    db.execute("DELETE FROM diseases WHERE id = ?", (disease_id,))
    _audit_log("hapus", "hama_penyakit", disease_id, "Menghapus data hama/penyakit dan aturan terkait secara permanen.")
    db.commit()
    flash("Hama/penyakit dan aturan terkait berhasil dihapus permanen.", "success")
    return redirect(url_for("admin"))


@app.errorhandler(404)
def page_not_found(_error):
    return render_template("404.html"), 404


@app.errorhandler(413)
def too_large(_error):
    flash(f"Ukuran permintaan terlalu besar. Maksimum {app.config['MAX_CONTENT_LENGTH'] // 1048576} MB.", "danger")
    if current_user.is_authenticated and current_user.is_admin:
        return redirect(url_for("admin"))
    return redirect(url_for("index"))


@app.errorhandler(CSRFError)
def handle_csrf_error(error):
    return render_template("csrf_error.html", reason=error.description), 400


initial_admin_password = None if POSTGRES_URL else init_db()

if __name__ == "__main__":
    print("SIPINANG Web berjalan di http://127.0.0.1:5000")
    if initial_admin_password:
        print("\n=== AKUN ADMIN PERTAMA SIPINANG ===")
        print("Username : admin")
        print(f"Password : {initial_admin_password}")
        print("Simpan password ini. Setelah login, segera ganti melalui menu Akun > Ganti Kata Sandi.")
        print("===================================\n")
    print("Server hanya mendengarkan koneksi lokal. Jangan publikasikan sebelum audit keamanan dan konfigurasi HTTPS.")
    app.run(host="127.0.0.1", port=5000, debug=False)
