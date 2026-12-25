"""Regression tests for SIPINANG core authentication and CF behaviour.

Run from the project folder:
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import re
import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing, contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

_ADMIN_PASSWORD = secrets.token_urlsafe(24)
_USER_PASSWORD = secrets.token_urlsafe(24)
_TEST_DIR = tempfile.TemporaryDirectory(prefix="sipinang-tests-")
unittest.addModuleCleanup(_TEST_DIR.cleanup)
# The local test suite must never connect to a configured deployment.
os.environ.pop("SIPINANG_POSTGRES_URL", None)
os.environ.pop("VERCEL", None)
os.environ["SIPINANG_DATABASE"] = os.path.join(_TEST_DIR.name, "test_sipinang.db")
os.environ["SIPINANG_SECRET_KEY"] = secrets.token_urlsafe(48)
os.environ["SIPINANG_ADMIN_PASSWORD"] = _ADMIN_PASSWORD

import app as sipinang  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402


@contextmanager
def _database(path=None):
    # The transaction context alone leaves SQLite files locked on Windows.
    with closing(sqlite3.connect(path or sipinang.app.config["DATABASE"])) as db, db:
        yield db


class SipinangTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sipinang.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
        root = Path(_TEST_DIR.name)
        cls.enterClassContext(patch.multiple(
            sipinang, INSTANCE_DIR=root, BACKUP_DIR=root / "backups", STAGING_DIR=root / "import_staging",
        ))
        sipinang.BACKUP_DIR.mkdir()
        sipinang.STAGING_DIR.mkdir()

    def setUp(self):
        self.client = sipinang.app.test_client()
        with _database() as db:
            db.execute("DELETE FROM diagnosis_history")
            db.execute("DELETE FROM admin_audit")
            db.execute("DELETE FROM rules")
            db.execute("DELETE FROM symptoms")
            db.execute("DELETE FROM diseases")
            db.execute("DELETE FROM login_attempts")
            db.execute("DELETE FROM users WHERE role <> 'admin'")
            db.execute(
                "UPDATE users SET password_hash = ? WHERE username = 'admin' COLLATE NOCASE",
                (generate_password_hash(_ADMIN_PASSWORD),),
            )

    def register_and_login(self, username: str) -> None:
        response = self.client.post(
            "/register",
            data={
                "username": username,
                "password": _USER_PASSWORD,
                "confirm_password": _USER_PASSWORD,
            },
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            "/login",
            data={"username": username, "password": _USER_PASSWORD},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)

    def new_form_id(self) -> str:
        page = self.client.get("/diagnosis").get_data(as_text=True)
        match = re.search(r'name="form_id" value="([a-f0-9]{32})"', page)
        self.assertIsNotNone(match)
        return match.group(1)

    @staticmethod
    def seed_diagnosis_data() -> tuple[int, int]:
        with _database() as db:
            disease_a = db.execute(
                "INSERT INTO diseases (name, description) VALUES (?, ?)",
                ("Diagnosis Contoh A", "Data simulasi untuk pengujian."),
            ).lastrowid
            disease_b = db.execute(
                "INSERT INTO diseases (name, description) VALUES (?, ?)",
                ("Diagnosis Contoh B", "Data simulasi untuk pengujian."),
            ).lastrowid
            symptom_a = db.execute(
                "INSERT INTO symptoms (code, name) VALUES (?, ?)",
                ("G01", "Gejala simulasi satu"),
            ).lastrowid
            symptom_b = db.execute(
                "INSERT INTO symptoms (code, name) VALUES (?, ?)",
                ("G02", "Gejala simulasi dua"),
            ).lastrowid
            db.executemany(
                "INSERT INTO rules (disease_id, symptom_id, cf_expert) VALUES (?, ?, ?)",
                [
                    (disease_a, symptom_a, 0.8),
                    (disease_a, symptom_b, 0.6),
                    (disease_b, symptom_a, 0.4),
                    (disease_b, symptom_b, 0.8),
                ],
            )
            return symptom_a, symptom_b

    def test_positive_cf_combination_matches_questionnaire_formula(self):
        result = sipinang.combine_positive_cf([0.8 * 0.8, 0.6 * 0.8])
        self.assertAlmostEqual(result, 0.8128, places=8)

    def test_cloud_import_only_reads_knowledge_tables(self):
        from provision import read_knowledge

        symptom_id, _ = self.seed_diagnosis_data()
        self.register_and_login("private_user")
        response = self.client.post("/diagnosis", data={
            "form_id": self.new_form_id(), f"symptom_{symptom_id}": "1", "patient_label": "private_history",
        })
        self.assertEqual(response.status_code, 303)
        data = read_knowledge(Path(sipinang.app.config["DATABASE"]))
        self.assertEqual(set(data), {"diseases", "symptoms", "rules"})
        self.assertEqual(sorted(row[3] for row in data["rules"]), [0.4, 0.6, 0.8, 0.8])
        self.assertNotIn("private_user", str(data))
        self.assertNotIn("private_history", str(data))

    def test_registration_creates_user_role_and_admin_route_is_restricted(self):
        self.register_and_login("petani_uji")
        with _database() as db:
            role = db.execute(
                "SELECT role FROM users WHERE username = ?", ("petani_uji",)
            ).fetchone()[0]
        self.assertEqual(role, "user")
        response = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/", response.headers.get("Location", "/"))

    def test_admin_can_open_admin_area(self):
        response = self.client.post(
            "/login",
            data={"username": "admin", "password": _ADMIN_PASSWORD},
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Kelola Basis Pengetahuan", response.data)

    def test_diagnosis_orders_results_and_displays_cf_percentage(self):
        symptom_a, symptom_b = self.seed_diagnosis_data()
        self.register_and_login("petani_cf")
        response = self.client.post(
            "/diagnosis",
            data={
                "form_id": self.new_form_id(),
                "patient_label": "Sampel uji CF",
                f"symptom_{symptom_a}": "0.8",
                f"symptom_{symptom_b}": "0.8",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data.count(b'>Tertinggi</span>'), 1)
        self.assertIn(b"Diagnosis Contoh A", response.data)
        self.assertIn(b"81.28%", response.data)
        self.assertLess(
            response.data.find(b"Diagnosis Contoh A"),
            response.data.find(b"Diagnosis Contoh B"),
        )

    def test_all_equal_leaders_appear_in_result_details_and_history(self):
        symptom_a, _ = self.seed_diagnosis_data()
        with _database() as db:
            db.execute("UPDATE rules SET cf_expert = 0.4 WHERE symptom_id = ?", (symptom_a,))
        self.register_and_login("petani_seri")
        response = self.client.post(
            "/diagnosis", data={"form_id": self.new_form_id(), f"symptom_{symptom_a}": "1"},
            follow_redirects=True,
        )
        self.assertEqual(response.data.count(b'>Tertinggi</span>'), 2)
        self.assertEqual(response.data.count(b'40.00%</strong>'), 2)
        history = self.client.get("/history")
        for name in (b"Diagnosis Contoh A", b"Diagnosis Contoh B"):
            self.assertIn(b"<h2>" + name + b"</h2>", response.data)
            self.assertIn(b"Kontribusi gejala untuk " + name, response.data)
            self.assertIn(b"<strong>" + name + b"</strong>", history.data)

    def test_duplicate_submit_and_result_reload_save_once_but_new_form_can_repeat(self):
        symptom_a, _ = self.seed_diagnosis_data()
        self.register_and_login("petani_ulang")
        data = {"form_id": self.new_form_id(), f"symptom_{symptom_a}": "0.8"}
        first = self.client.post("/diagnosis", data=data)
        self.assertEqual(first.status_code, 303)
        repeat = self.client.post("/diagnosis", data=data)
        self.assertEqual(repeat.location, first.location)
        for _ in range(2):
            self.assertIn(b"64.00%", self.client.get(first.location).data)
        with _database() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM diagnosis_history").fetchone()[0], 1)
        data["form_id"] = self.new_form_id()
        second = self.client.post("/diagnosis", data=data)
        self.assertNotEqual(second.location, first.location)
        with _database() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM diagnosis_history").fetchone()[0], 2)

    def test_empty_selection_can_be_corrected_and_no_match_is_rendered(self):
        symptom_a, _ = self.seed_diagnosis_data()
        self.register_and_login("petani_kosong")
        empty = self.client.post("/diagnosis", data={"form_id": self.new_form_id()})
        self.assertIn(b"Pilih setidaknya satu gejala", empty.data)
        form_id = re.search(rb'name="form_id" value="([a-f0-9]{32})"', empty.data).group(1).decode()
        with _database() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM diagnosis_history").fetchone()[0], 0)
            db.execute("UPDATE rules SET is_active = 0")
        page = self.client.post("/diagnosis", data={"form_id": form_id, f"symptom_{symptom_a}": "1"},
                                follow_redirects=True)
        self.assertIn(b"Belum ada hasil yang dapat dihitung", page.data)
        self.assertIn(b"Tidak ada aturan pengetahuan", self.client.get("/history").data)

    def test_history_is_separated_by_account(self):
        symptom_a, symptom_b = self.seed_diagnosis_data()
        self.register_and_login("petani_satu")
        first = self.client.post(
            "/diagnosis", data={"form_id": self.new_form_id(), "patient_label": "Sampel uji",
                                f"symptom_{symptom_a}": "0.8", f"symptom_{symptom_b}": "0.8"},
        )
        self.assertIn(b"Sampel uji", self.client.get(first.location).data)
        self.client.post("/logout")
        self.register_and_login("petani_dua")
        self.assertEqual(self.client.get(first.location).status_code, 404)
        response = self.client.get("/history")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Belum ada riwayat diagnosis", response.data)
        self.assertNotIn(b"Sampel uji", response.data)

    def test_admin_import_accepts_template_shaped_workbook(self):
        from openpyxl import Workbook

        self.client.post(
            "/login",
            data={"username": "admin", "password": _ADMIN_PASSWORD},
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Data_Diagnosis"
        sheet.append([
            "nama_hama_penyakit", "nama_lokal", "nama_ilmiah", "deskripsi_diagnosis",
            "kode_gejala", "nama_gejala", "deskripsi_gejala", "cf_pakar", "catatan_pakar",
            "penanganan", "pencegahan", "sumber_referensi",
        ])
        sheet.append([
            "Diagnosis Import Uji", "", "", "Simulasi pengujian",
            "G99", "Gejala import uji", "", 0.8, "Data tes, bukan data lapangan",
            "", "", "Pengujian otomatis",
        ])
        payload = BytesIO()
        workbook.save(payload)
        payload.seek(0)
        import re
        response = self.client.post(
            "/admin/import",
            data={"workbook": (payload, "uji.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Pratinjau basis pengetahuan", response.data)
        with _database() as db:
            before = db.execute(
                "SELECT COUNT(*) FROM diseases WHERE name = ?", ("Diagnosis Import Uji",)
            ).fetchone()[0]
        self.assertEqual(before, 0)
        token_match = re.search(rb'name="token" value="([A-Za-z0-9_-]+)"', response.data)
        self.assertIsNotNone(token_match)
        committed = self.client.post(
            "/admin/import/confirm",
            data={"token": token_match.group(1).decode("ascii")},
            follow_redirects=True,
        )
        self.assertIn(b"Impor berhasil", committed.data)
        with _database() as db:
            count = db.execute(
                "SELECT COUNT(*) FROM rules r JOIN diseases d ON d.id = r.disease_id WHERE d.name = ?",
                ("Diagnosis Import Uji",),
            ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_admin_can_edit_and_deactivate_knowledge_without_deleting_it(self):
        self.client.post(
            "/login",
            data={"username": "admin", "password": _ADMIN_PASSWORD},
        )
        with _database() as db:
            disease_id = db.execute(
                "INSERT INTO diseases (name) VALUES (?)", ("Penyakit Uji Edit",)
            ).lastrowid
        response = self.client.post(
            f"/admin/diseases/{disease_id}/edit",
            data={"name": "Penyakit Uji Diperbarui", "local_name": "Nama lokal uji",
                  "scientific_name": "", "description": "Deskripsi uji", "handling": "",
                  "prevention": "", "source_reference": "Sumber uji"},
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"berhasil diperbarui", response.data)
        response = self.client.post(f"/admin/diseases/{disease_id}/toggle", follow_redirects=True)
        self.assertIn(b"sekarang nonaktif", response.data)
        with _database() as db:
            row = db.execute("SELECT name, is_active FROM diseases WHERE id = ?", (disease_id,)).fetchone()
            log_count = db.execute("SELECT COUNT(*) FROM admin_audit").fetchone()[0]
        self.assertEqual(row, ("Penyakit Uji Diperbarui", 0))
        self.assertGreaterEqual(log_count, 2)

    def test_import_preview_requires_confirm_before_database_write(self):
        import re
        from openpyxl import Workbook

        self.client.post(
            "/login",
            data={"username": "admin", "password": _ADMIN_PASSWORD},
        )
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Data_Diagnosis"
        sheet.append([
            "nama_hama_penyakit", "nama_lokal", "nama_ilmiah", "deskripsi_diagnosis",
            "kode_gejala", "nama_gejala", "deskripsi_gejala", "cf_pakar", "catatan_pakar",
            "penanganan", "pencegahan", "sumber_referensi",
        ])
        sheet.append([
            "Diagnosis Pratinjau Uji", "", "", "Simulasi", "G88", "Gejala pratinjau", "", 0.8,
            "Catatan simulasi", "", "", "Sumber pengujian",
        ])
        payload = BytesIO()
        workbook.save(payload)
        payload.seek(0)
        preview = self.client.post(
            "/admin/import/preview",
            data={"workbook": (payload, "pratinjau.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(preview.status_code, 200)
        self.assertIn(b"Pratinjau basis pengetahuan", preview.data)
        with _database() as db:
            before = db.execute("SELECT COUNT(*) FROM diseases WHERE name = ?", ("Diagnosis Pratinjau Uji",)).fetchone()[0]
        self.assertEqual(before, 0)
        token_match = re.search(rb'name="token" value="([A-Za-z0-9_-]+)"', preview.data)
        self.assertIsNotNone(token_match)
        confirm = self.client.post(
            "/admin/import/confirm",
            data={"token": token_match.group(1).decode("ascii")},
            follow_redirects=True,
        )
        self.assertEqual(confirm.status_code, 200)
        self.assertIn(b"Impor berhasil", confirm.data)
        with _database() as db:
            after = db.execute("SELECT COUNT(*) FROM diseases WHERE name = ?", ("Diagnosis Pratinjau Uji",)).fetchone()[0]
        self.assertEqual(after, 1)

    def test_admin_can_download_sqlite_backup(self):
        self.client.post(
            "/login",
            data={"username": "admin", "password": _ADMIN_PASSWORD},
        )
        backup_path = Path(_TEST_DIR.name) / "download.sqlite"
        with self.client.post("/admin/backup") as response:
            self.assertEqual(response.status_code, 200)
            self.assertIn("SIPINANG_backup_", response.headers.get("Content-Disposition", ""))
            backup_path.write_bytes(response.data)
        self.assertFalse(list(sipinang.BACKUP_DIR.glob("sipinang_backup_*.sqlite")))
        with _database(backup_path) as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(integrity, "ok")
        self.assertIn("admin_audit", tables)

    def test_admin_restore_replaces_database_and_logs_out(self):
        self.client.post(
            "/login",
            data={"username": "admin", "password": _ADMIN_PASSWORD},
        )
        backup_path = Path(_TEST_DIR.name) / "restore.sqlite"
        sipinang._create_database_backup(backup_path)
        with _database() as db:
            db.execute("INSERT INTO diseases (name) VALUES (?)", ("Data setelah backup",))
        response = self.client.post(
            "/admin/restore",
            data={"database_backup": (BytesIO(backup_path.read_bytes()), "sipinang_backup.sqlite")},
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/login"))
        with _database() as db:
            restored = db.execute("SELECT COUNT(*) FROM diseases WHERE name = ?", ("Data setelah backup",)).fetchone()[0]
        self.assertEqual(restored, 0)

    def test_inactive_rule_is_not_used_in_diagnosis_ranking(self):
        symptom_a, symptom_b = self.seed_diagnosis_data()
        with _database() as db:
            disease_a = db.execute("SELECT id FROM diseases WHERE name = ?", ("Diagnosis Contoh A",)).fetchone()[0]
            db.execute("UPDATE rules SET is_active = 0 WHERE disease_id = ?", (disease_a,))
        with sipinang.app.app_context():
            results = sipinang.calculate_diagnoses({symptom_a: 0.8, symptom_b: 0.8})
        self.assertEqual([item["name"] for item in results], ["Diagnosis Contoh B"])

    def test_v4_database_migration_adds_status_and_audit_without_dropping_rows(self):
        old_dir = tempfile.TemporaryDirectory(prefix="sipinang-v4-migration-")
        old_path = os.path.join(old_dir.name, "v4.sqlite")
        previous_path = sipinang.app.config["DATABASE"]
        try:
            with _database(old_path) as db:
                db.executescript("""
                    CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL UNIQUE,
                        password_hash TEXT NOT NULL, role TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE diseases (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
                        description TEXT DEFAULT '', handling TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE symptoms (id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT NOT NULL UNIQUE,
                        name TEXT NOT NULL UNIQUE, description TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE rules (id INTEGER PRIMARY KEY AUTOINCREMENT, disease_id INTEGER NOT NULL,
                        symptom_id INTEGER NOT NULL, cf_expert REAL NOT NULL, expert_note TEXT DEFAULT '',
                        source_reference TEXT DEFAULT '', UNIQUE(disease_id, symptom_id));
                    CREATE TABLE diagnosis_history (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                        patient_label TEXT DEFAULT '', selected_symptoms TEXT NOT NULL, results TEXT NOT NULL, user_id INTEGER);
                    CREATE TABLE login_attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
                        client_ip TEXT NOT NULL, attempted_at TEXT NOT NULL);
                    INSERT INTO diseases (name) VALUES ('Data lama migrasi');
                """)
            sipinang.app.config["DATABASE"] = old_path
            sipinang.init_db()
            with _database(old_path) as db:
                history_columns = {row[1] for row in db.execute("PRAGMA table_info(diagnosis_history)")}
                disease_columns = {row[1] for row in db.execute("PRAGMA table_info(diseases)")}
                symptom_columns = {row[1] for row in db.execute("PRAGMA table_info(symptoms)")}
                rule_columns = {row[1] for row in db.execute("PRAGMA table_info(rules)")}
                data_count = db.execute("SELECT COUNT(*) FROM diseases WHERE name = ?", ("Data lama migrasi",)).fetchone()[0]
                audit_exists = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='admin_audit'").fetchone()[0]
            self.assertIn("submission_key", history_columns)
            self.assertIn("is_active", disease_columns)
            self.assertIn("is_active", symptom_columns)
            self.assertIn("is_active", rule_columns)
            self.assertEqual(data_count, 1)
            self.assertEqual(audit_exists, 1)
        finally:
            sipinang.app.config["DATABASE"] = previous_path
            old_dir.cleanup()


if __name__ == "__main__":
    unittest.main(verbosity=2)
