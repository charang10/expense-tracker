"""
Personal Expense Tracker
Tech Stack: Python, SQLite (encrypted via hashlib/Fernet), Validation, Monthly/Quarterly Summaries
"""

import sqlite3
import hashlib
import json
import os
from datetime import datetime, date
from cryptography.fernet import Fernet
from collections import defaultdict
import calendar

# ─── Database connection helper ────────────────────────────────────────────
# Vercel's filesystem is read-only except /tmp, and /tmp is wiped on every
# cold start — a local expenses.db file would lose all data constantly.
# If TURSO_DATABASE_URL is set (a free Turso/libSQL database — see README),
# connect to that instead. Falls back to plain local SQLite for local dev,
# which is exactly how this file worked before.
TURSO_URL = os.environ.get("TURSO_DATABASE_URL")
TURSO_TOKEN = os.environ.get("TURSO_AUTH_TOKEN")


def get_connection(db_file):
    if TURSO_URL and TURSO_TOKEN:
        import libsql_experimental as libsql
        conn = libsql.connect("local-replica.db", sync_url=TURSO_URL, auth_token=TURSO_TOKEN)
        conn.sync()
        return conn
    return sqlite3.connect(db_file)


# ─── Encryption Setup ────────────────────────────────────────────────────────
# The key was previously written to a local secret.key file. On Vercel that
# file is wiped on every cold start, which would silently generate a NEW key
# each time — permanently breaking decryption of all previously-saved data.
# Fix: read the key from the ENCRYPTION_KEY environment variable in
# production; only fall back to a local file for local development.

KEY_FILE = "secret.key"

def generate_key():
    if os.environ.get("ENCRYPTION_KEY"):
        return  # key comes from the environment in production — nothing to generate
    if not os.path.exists(KEY_FILE):
        key = Fernet.generate_key()
        with open(KEY_FILE, "wb") as f:
            f.write(key)

def load_key():
    env_key = os.environ.get("ENCRYPTION_KEY")
    if env_key:
        return env_key.encode()
    with open(KEY_FILE, "rb") as f:
        return f.read()

def encrypt(text: str) -> str:
    f = Fernet(load_key())
    return f.encrypt(text.encode()).decode()

def decrypt(token: str) -> str:
    f = Fernet(load_key())
    return f.decrypt(token.encode()).decode()


# ─── Database Setup ───────────────────────────────────────────────────────────

DB_FILE = "expenses.db"

CATEGORIES = [
    "Food & Dining", "Transport", "Entertainment", "Health",
    "Shopping", "Utilities", "Rent", "Education", "Travel", "Other"
]

def init_db():
    conn = get_connection(DB_FILE)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            category TEXT NOT NULL,
            amount_enc TEXT NOT NULL,
            description_enc TEXT NOT NULL,
            note_enc TEXT,
            created_at TEXT NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT UNIQUE NOT NULL,
            monthly_limit_enc TEXT NOT NULL
        )
    """)
    conn.commit()
    if TURSO_URL and TURSO_TOKEN:
        conn.sync()
    conn.close()


# ─── Validation ───────────────────────────────────────────────────────────────

class ValidationError(Exception):
    pass

def validate_amount(amount_str: str) -> float:
    try:
        amount = float(amount_str)
    except (ValueError, TypeError):
        raise ValidationError(f"Invalid amount: '{amount_str}'. Must be a number.")
    if amount <= 0:
        raise ValidationError("Amount must be greater than 0.")
    if amount > 1_000_000:
        raise ValidationError("Amount exceeds maximum allowed (₹10,00,000).")
    return round(amount, 2)

def validate_date(date_str: str) -> str:
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        raise ValidationError(f"Invalid date format: '{date_str}'. Use YYYY-MM-DD.")
    if d.date() > date.today():
        raise ValidationError("Expense date cannot be in the future.")
    return date_str

def validate_category(category: str) -> str:
    if category not in CATEGORIES:
        raise ValidationError(f"Invalid category. Choose from: {', '.join(CATEGORIES)}")
    return category

def validate_description(desc: str) -> str:
    desc = desc.strip()
    if not desc:
        raise ValidationError("Description cannot be empty.")
    if len(desc) > 200:
        raise ValidationError("Description too long (max 200 chars).")
    return desc


# ─── CRUD Operations ──────────────────────────────────────────────────────────

def add_expense(date_str: str, category: str, amount_str: str, description: str, note: str = "") -> int:
    date_val = validate_date(date_str)
    cat_val = validate_category(category)
    amount_val = validate_amount(amount_str)
    desc_val = validate_description(description)

    conn = get_connection(DB_FILE)
    c = conn.cursor()
    c.execute("""
        INSERT INTO expenses (date, category, amount_enc, description_enc, note_enc, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        date_val,
        cat_val,
        encrypt(str(amount_val)),
        encrypt(desc_val),
        encrypt(note) if note else "",
        datetime.now().isoformat()
    ))
    conn.commit()
    if TURSO_URL and TURSO_TOKEN:
        conn.sync()
    new_id = c.lastrowid
    conn.close()
    return new_id

def get_all_expenses() -> list:
    conn = get_connection(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT id, date, category, amount_enc, description_enc, note_enc FROM expenses ORDER BY date DESC")
    rows = c.fetchall()
    conn.close()
    result = []
    for row in rows:
        try:
            result.append({
                "id": row[0],
                "date": row[1],
                "category": row[2],
                "amount": float(decrypt(row[3])),
                "description": decrypt(row[4]),
                "note": decrypt(row[5]) if row[5] else ""
            })
        except Exception:
            continue
    return result

def delete_expense(expense_id: int) -> bool:
    conn = get_connection(DB_FILE)
    c = conn.cursor()
    c.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
    affected = c.rowcount
    conn.commit()
    if TURSO_URL and TURSO_TOKEN:
        conn.sync()
    conn.close()
    return affected > 0

def set_budget(category: str, limit: float):
    validate_category(category)
    validate_amount(str(limit))
    conn = get_connection(DB_FILE)
    c = conn.cursor()
    c.execute("""
        INSERT INTO budgets (category, monthly_limit_enc)
        VALUES (?, ?)
        ON CONFLICT(category) DO UPDATE SET monthly_limit_enc = excluded.monthly_limit_enc
    """, (category, encrypt(str(limit))))
    conn.commit()
    if TURSO_URL and TURSO_TOKEN:
        conn.sync()
    conn.close()

def get_budgets() -> dict:
    conn = get_connection(DB_FILE)
    c = conn.cursor()
    c.execute("SELECT category, monthly_limit_enc FROM budgets")
    rows = c.fetchall()
    conn.close()
    return {row[0]: float(decrypt(row[1])) for row in rows}


# ─── Summary Scripts ──────────────────────────────────────────────────────────

def monthly_summary(year: int, month: int) -> dict:
    expenses = get_all_expenses()
    filtered = [e for e in expenses if e["date"].startswith(f"{year}-{month:02d}")]

    total = sum(e["amount"] for e in filtered)
    by_category = defaultdict(float)
    for e in filtered:
        by_category[e["category"]] += e["amount"]

    budgets = get_budgets()
    budget_status = {}
    for cat, spent in by_category.items():
        limit = budgets.get(cat, None)
        budget_status[cat] = {
            "spent": round(spent, 2),
            "limit": limit,
            "over_budget": spent > limit if limit else False,
            "pct": round((spent / limit * 100), 1) if limit else None
        }

    month_name = calendar.month_name[month]
    return {
        "period": f"{month_name} {year}",
        "total": round(total, 2),
        "count": len(filtered),
        "by_category": dict(by_category),
        "budget_status": budget_status,
        "daily_avg": round(total / calendar.monthrange(year, month)[1], 2)
    }

def quarterly_summary(year: int, quarter: int) -> dict:
    if quarter not in [1, 2, 3, 4]:
        raise ValidationError("Quarter must be 1, 2, 3, or 4.")

    start_month = (quarter - 1) * 3 + 1
    months = [start_month, start_month + 1, start_month + 2]
    expenses = get_all_expenses()

    filtered = [e for e in expenses
                if int(e["date"].split("-")[0]) == year
                and int(e["date"].split("-")[1]) in months]

    total = sum(e["amount"] for e in filtered)
    by_category = defaultdict(float)
    by_month = defaultdict(float)

    for e in filtered:
        by_category[e["category"]] += e["amount"]
        by_month[e["date"][:7]] += e["amount"]

    monthly_breakdown = {
        calendar.month_name[m]: round(by_month.get(f"{year}-{m:02d}", 0), 2)
        for m in months
    }

    return {
        "period": f"Q{quarter} {year}",
        "total": round(total, 2),
        "count": len(filtered),
        "by_category": {k: round(v, 2) for k, v in by_category.items()},
        "monthly_breakdown": monthly_breakdown,
        "avg_monthly": round(total / 3, 2),
        "top_category": max(by_category, key=by_category.get) if by_category else "N/A"
    }


# ─── Flask API Server ─────────────────────────────────────────────────────────

from flask import Flask, request, jsonify, send_from_directory

# Serverless runtimes (Vercel included) don't guarantee the working directory
# is the folder your file lives in — "." can silently fail to resolve to
# index.html, which is exactly what caused the live "Not Found" 404. Using
# the file's own absolute location fixes it regardless of runtime cwd.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app_flask = Flask(__name__, static_folder=BASE_DIR)

@app_flask.route("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")

@app_flask.route("/api/expenses", methods=["GET"])
def api_get_expenses():
    return jsonify(get_all_expenses())

@app_flask.route("/api/expenses", methods=["POST"])
def api_add_expense():
    data = request.json
    try:
        new_id = add_expense(
            data.get("date", ""),
            data.get("category", ""),
            str(data.get("amount", "")),
            data.get("description", ""),
            data.get("note", "")
        )
        return jsonify({"success": True, "id": new_id})
    except ValidationError as e:
        return jsonify({"success": False, "error": str(e)}), 400

@app_flask.route("/api/expenses/<int:expense_id>", methods=["DELETE"])
def api_delete_expense(expense_id):
    success = delete_expense(expense_id)
    return jsonify({"success": success})

@app_flask.route("/api/summary/monthly", methods=["GET"])
def api_monthly():
    year = int(request.args.get("year", datetime.now().year))
    month = int(request.args.get("month", datetime.now().month))
    return jsonify(monthly_summary(year, month))

@app_flask.route("/api/summary/quarterly", methods=["GET"])
def api_quarterly():
    year = int(request.args.get("year", datetime.now().year))
    quarter = int(request.args.get("quarter", (datetime.now().month - 1) // 3 + 1))
    try:
        return jsonify(quarterly_summary(year, quarter))
    except ValidationError as e:
        return jsonify({"error": str(e)}), 400

@app_flask.route("/api/categories", methods=["GET"])
def api_categories():
    return jsonify(CATEGORIES)

@app_flask.route("/api/budgets", methods=["GET"])
def api_get_budgets():
    return jsonify(get_budgets())

@app_flask.route("/api/budgets", methods=["POST"])
def api_set_budget():
    data = request.json
    try:
        set_budget(data["category"], float(data["limit"]))
        return jsonify({"success": True})
    except (ValidationError, KeyError, ValueError) as e:
        return jsonify({"success": False, "error": str(e)}), 400


if __name__ == "__main__":
    generate_key()
    init_db()
    print("🚀 Personal Expense Tracker running at http://localhost:5000")
    app_flask.run(debug=True, port=5000)
