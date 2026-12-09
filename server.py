"""Local LMS loan creation API backed by SQLite (Python standard library only)."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from datetime import date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "lms_loans.sqlite3"
# noinspection SpellCheckingInspection
FREQUENCIES = {"monthly", "quarterly", "halfyearly", "annually"}
PRODUCT_CODES = {"Personal Loan": "001", "Home Loan": "002", "Education Loan": "003"}
CASA_ACCOUNT_NUMBER = "100000000001"


class ScheduleRow(TypedDict):
    installment: int
    dueDate: str
    principal: float
    interest: float
    emi: float
    balance: float


def connect_db() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize_db() -> None:
    with connect_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS loans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loan_account_number TEXT UNIQUE,
                cif TEXT NOT NULL,
                product TEXT NOT NULL,
                product_code TEXT NOT NULL,
                loan_amount REAL NOT NULL,
                maturity_date TEXT,
                repayment_account TEXT NOT NULL,
                repayment_method TEXT NOT NULL DEFAULT 'ECS',
                collateral_json TEXT,
                interest_rate REAL NOT NULL,
                interest_type TEXT NOT NULL,
                frequency TEXT NOT NULL,
                installments INTEGER NOT NULL,
                processing_fee REAL NOT NULL DEFAULT 0,
                disbursed_amount REAL NOT NULL DEFAULT 0,
                outstanding_balance REAL NOT NULL DEFAULT 0,
                first_due_date TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS repayment_schedule (
                loan_id INTEGER NOT NULL REFERENCES loans(id) ON DELETE CASCADE,
                installment INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                principal REAL NOT NULL,
                interest REAL NOT NULL,
                emi REAL NOT NULL,
                balance REAL NOT NULL,
                PRIMARY KEY (loan_id, installment)
            );
            CREATE TABLE IF NOT EXISTS casa_accounts (
                account_number TEXT PRIMARY KEY,
                balance REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS loan_transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                loan_id INTEGER NOT NULL REFERENCES loans(id) ON DELETE CASCADE,
                transaction_type TEXT NOT NULL,
                amount REAL NOT NULL,
                casa_account_number TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        columns = {row["name"] for row in db.execute("PRAGMA table_info(loans)")}
        migrations = {
            "loan_account_number": "TEXT",
            "repayment_method": "TEXT NOT NULL DEFAULT 'ECS'",
            "disbursed_amount": "REAL NOT NULL DEFAULT 0",
            "outstanding_balance": "REAL NOT NULL DEFAULT 0",
        }
        added_columns = set()
        for name, definition in migrations.items():
            if name not in columns:
                db.execute(f"ALTER TABLE loans ADD COLUMN {name} {definition}")
                added_columns.add(name)
        for row in db.execute("SELECT id, loan_amount, processing_fee, loan_account_number FROM loans").fetchall():
            db.execute("UPDATE loans SET loan_account_number=COALESCE(loan_account_number, ?) WHERE id=?",
                       (f"{700000000000 + row['id']}", row["id"]))
            if "disbursed_amount" in added_columns:
                db.execute("UPDATE loans SET disbursed_amount=loan_amount-processing_fee WHERE id=?", (row["id"],))
            if "outstanding_balance" in added_columns:
                db.execute("UPDATE loans SET outstanding_balance=loan_amount WHERE id=?", (row["id"],))
        db.execute("INSERT OR IGNORE INTO casa_accounts (account_number, balance) VALUES (?, ?)", (CASA_ACCOUNT_NUMBER, 10000000))


def valid_date(value: Any, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{field} must be a date in YYYY-MM-DD format.")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be a date in YYYY-MM-DD format.") from exc
    return value


def validate(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Request body must be a JSON object.")
    cif = str(data.get("cif", ""))
    if not re.fullmatch(r"\d{8}", cif):
        raise ValueError("CIF must contain exactly 8 digits.")
    product_value = data.get("product")
    if not isinstance(product_value, str) or product_value not in PRODUCT_CODES:
        raise ValueError("Loan product is required.")
    product = product_value
    account = str(data.get("repaymentAccount", ""))
    if not re.fullmatch(r"\d{12}", account):
        raise ValueError("Repayment account must contain exactly 12 digits.")
    repayment_method = data.get("repaymentMethod")
    if repayment_method not in {"ECS", "NACH"}:
        raise ValueError("Select a repayment method: ECS or NACH.")
    try:
        amount = float(data.get("loanAmount", 0))
        rate = float(data.get("interestRate", 0))
        count = int(data.get("installments", 0))
        fee = float(data.get("processingFee", 0))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Loan amount, rate, installment count, and fee must be valid numbers.") from exc
    if not all(math.isfinite(value) for value in (amount, rate, fee)):
        raise ValueError("Loan amount, rate, and fee must be finite numbers.")
    expected_fee = math.floor(amount * 2 + 0.5) / 100
    if abs(fee - expected_fee) >= 0.005:
        raise ValueError("Processing fee must be 2% of the loan amount.")
    if amount <= 0 or rate < 10 or rate > 12 or not 1 <= count <= 600 or fee < 0:
        raise ValueError("Loan amount, rate, installment count, or processing fee is invalid.")
    frequency = data.get("frequency")
    if frequency not in FREQUENCIES:
        raise ValueError("Repayment frequency is invalid.")
    if data.get("interestType") not in {"fixed", "floating"}:
        raise ValueError("Interest type is invalid.")
    first_due = valid_date(data.get("firstDueDate"), "First installment date")
    maturity_date = data.get("maturityDate")
    if maturity_date:
        maturity_date = valid_date(maturity_date, "Loan maturity date")
    schedule = data.get("schedule")
    if not isinstance(schedule, list) or len(schedule) != count:
        raise ValueError("Repayment schedule must contain one row per installment.")
    normalized_schedule: list[ScheduleRow] = []
    principal_total = 0.0
    previous_balance = amount
    for index, row in enumerate(schedule, 1):
        if not isinstance(row, dict) or row.get("installment") != index:
            raise ValueError("Repayment schedule installment numbers are invalid.")
        due_date = valid_date(row.get("dueDate"), "Schedule due date")
        values: dict[str, float] = {}
        for key in ("principal", "interest", "emi", "balance"):
            try:
                value = float(row.get(key, -1))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("Repayment schedule contains an invalid amount.") from exc
            if not math.isfinite(value) or value < 0:
                raise ValueError("Repayment schedule contains an invalid amount.")
            values[key] = value
        if values["principal"] > previous_balance + 0.02:
            raise ValueError("Schedule principal exceeds the remaining loan balance.")
        if abs(values["emi"] - values["principal"] - values["interest"]) > 0.02:
            raise ValueError("Each installment EMI must equal its principal plus interest.")
        if abs(values["balance"] - max(0, previous_balance - values["principal"])) > 0.02:
            raise ValueError("Repayment schedule balances are inconsistent.")
        principal_total += values["principal"]
        previous_balance = values["balance"]
        normalized_row: ScheduleRow = {
            "installment": index,
            "dueDate": due_date,
            "principal": values["principal"],
            "interest": values["interest"],
            "emi": values["emi"],
            "balance": values["balance"],
        }
        normalized_schedule.append(normalized_row)
    if abs(principal_total - amount) > 0.02 or previous_balance > 0.02:
        raise ValueError("Repayment schedule must repay the full loan principal.")
    if maturity_date and maturity_date != normalized_schedule[-1]["dueDate"]:
        raise ValueError("Maturity date must match the final installment date.")
    return {
        "cif": cif, "product": product, "product_code": PRODUCT_CODES[product],
        "loan_amount": amount, "maturity_date": maturity_date, "repayment_account": account,
        "repayment_method": repayment_method,
        "collateral_json": json.dumps(data.get("collateral")) if data.get("collateral") else None,
        "interest_rate": rate, "interest_type": data["interestType"], "frequency": frequency,
        "installments": count, "processing_fee": fee, "first_due_date": first_due, "schedule": normalized_schedule,
    }


def loan_account_details(db: sqlite3.Connection, account_number: str) -> dict[str, Any] | None:
    loan = db.execute("SELECT * FROM loans WHERE loan_account_number=?", (account_number,)).fetchone()
    if not loan:
        return None
    result = dict(loan)
    result["schedule"] = [dict(row) for row in db.execute(
        "SELECT installment, due_date, principal, interest, emi, balance FROM repayment_schedule WHERE loan_id=? ORDER BY installment",
        (loan["id"],))]
    return result


# noinspection PyPep8Naming,SpellCheckingInspection
class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def send_json(self, status: int, body: Any) -> None:
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        request_target: str = self.path if isinstance(self.path, str) else "/"
        # Decode URL escapes before matching routes, so encoded path segments
        # cannot bypass the route checks. Keep the existing trailing-slash rule.
        try:
            path: str = unquote(urlparse(request_target).path, errors="strict").rstrip("/") or "/"
        except UnicodeDecodeError:
            self.send_json(400, {"error": "Invalid URL path encoding."})
            return
        if path == "/api/health":
            self.send_json(200, {"status": "ok"})
            return
        if path == "/api/casa-account":
            with connect_db() as db:
                account = db.execute("SELECT account_number, balance FROM casa_accounts WHERE account_number=?", (CASA_ACCOUNT_NUMBER,)).fetchone()
            self.send_json(200, dict(account) if account is not None else {})
            return
        if path == "/api/loans":
            with connect_db() as db:
                rows = db.execute("SELECT id, loan_account_number, cif, product, loan_amount, disbursed_amount, outstanding_balance, created_at FROM loans ORDER BY id DESC").fetchall()
            self.send_json(200, [dict(row) for row in rows])
            return
        match = re.fullmatch(r"/api/loans/(\d+)", path)
        if match:
            with connect_db() as db:
                loan = db.execute("SELECT * FROM loans WHERE id=?", (int(match.group(1)),)).fetchone()
                if not loan:
                    self.send_json(404, {"error": "Loan application not found."})
                    return
                result = dict(loan)
                result["collateral"] = json.loads(result.pop("collateral_json")) if result["collateral_json"] else None
                result["schedule"] = [dict(row) for row in db.execute(
                    "SELECT installment, due_date, principal, interest, emi, balance FROM repayment_schedule WHERE loan_id=? ORDER BY installment",
                    (loan["id"],))]
            self.send_json(200, result)
            return
        match = re.fullmatch(r"/api/loan-accounts/(\d{12})", path)
        if match:
            with connect_db() as db:
                loan = loan_account_details(db, match.group(1))
            if loan is None:
                self.send_json(404, {"error": "Loan account not found."})
                return
            self.send_json(200, loan)
            return
        if path in {"/server.py", "/lms_loan_creation"}:
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        # Serve the app when the folder is mounted under a project prefix too,
        # for example /lms_loan_creation/index.html.
        static_name = Path(str(path)).name
        if path == "/" or static_name in {"index.html", "script.js", "style.css"}:
            self.path = str("/" + static_name if path != "/" else "/index.html")
            super().do_GET()
            return
        self.send_json(404, {"error": "Resource not found."})

    def do_POST(self) -> None:
        request_target: str = self.path if isinstance(self.path, str) else "/"
        request_path = urlparse(request_target).path
        if request_path == "/api/repayments":
            self.post_repayment()
            return
        if request_path != "/api/loans":
            self.send_json(404, {"error": "API route not found."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 2_000_000:
                raise ValueError("Request body is missing or too large.")
            data: Any = json.loads(self.rfile.read(length))
            loan = validate(data)
            with connect_db() as db:
                cursor = db.execute("""INSERT INTO loans
                    (cif, product, product_code, loan_amount, maturity_date, repayment_account, repayment_method, collateral_json,
                     interest_rate, interest_type, frequency, installments, processing_fee, disbursed_amount, outstanding_balance, first_due_date)
                    VALUES (:cif, :product, :product_code, :loan_amount, :maturity_date, :repayment_account, :repayment_method, :collateral_json,
                     :interest_rate, :interest_type, :frequency, :installments, :processing_fee, :disbursed_amount, :outstanding_balance, :first_due_date)""",
                    {**loan, "disbursed_amount": round(loan["loan_amount"] - loan["processing_fee"], 2), "outstanding_balance": loan["loan_amount"]})
                loan_id = cursor.lastrowid
                loan_account_number = str(700000000000 + loan_id)
                db.execute("UPDATE loans SET loan_account_number=? WHERE id=?", (loan_account_number, loan_id))
                db.executemany("""INSERT INTO repayment_schedule
                    (loan_id, installment, due_date, principal, interest, emi, balance)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    [(loan_id, row["installment"], row["dueDate"], row["principal"], row["interest"], row["emi"], row["balance"])
                     for row in loan["schedule"]])
            self.send_json(201, {"id": loan_id, "loanAccountNumber": loan_account_number, "disbursedAmount": round(loan["loan_amount"] - loan["processing_fee"], 2), "message": "Loan application saved."})
        except (ValueError, TypeError, KeyError, json.JSONDecodeError, UnicodeDecodeError, sqlite3.Error) as exc:
            self.send_json(400, {"error": str(exc) or "Invalid loan application."})

    def post_repayment(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 100_000:
                raise ValueError("Request body is missing or too large.")
            data: Any = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Request body must be a JSON object.")
            kind = data.get("type")
            if not isinstance(kind, str) or kind not in {"installment", "part_payment", "partial payment", "repayment", "foreclosure", "prepayment"}:
                raise ValueError("Select a valid repayment type.")
            account_number = str(data.get("loanAccountNumber", ""))
            if not re.fullmatch(r"\d{12}", account_number):
                raise ValueError("Loan account number must contain 12 digits.")
            amount = float(data.get("amount", 0))
            if not math.isfinite(amount) or amount <= 0:
                raise ValueError("Payment amount must be greater than zero.")
            with connect_db() as db:
                loan = db.execute("SELECT id, outstanding_balance FROM loans WHERE loan_account_number=?", (account_number,)).fetchone()
                if not loan:
                    self.send_json(404, {"error": "Loan account not found."})
                    return
                casa = db.execute("SELECT balance FROM casa_accounts WHERE account_number=?", (CASA_ACCOUNT_NUMBER,)).fetchone()
                outstanding = float(loan["outstanding_balance"])
                amount = round(amount, 2)
                if amount > outstanding:
                    raise ValueError(f"Payment cannot exceed the outstanding balance of {outstanding:.2f}.")
                if kind == "foreclosure" and abs(amount - outstanding) > 0.01:
                    raise ValueError(f"Foreclosure amount must match the outstanding balance of {outstanding:.2f}.")
                if casa is None:
                    raise ValueError("CASA account is unavailable.")
                casa_balance = float(casa["balance"])
                if amount > casa_balance:
                    raise ValueError("Insufficient CASA balance.")
                db.execute("UPDATE loans SET outstanding_balance=outstanding_balance-? WHERE id=?", (amount, loan["id"]))
                db.execute("UPDATE casa_accounts SET balance=balance-? WHERE account_number=?", (amount, CASA_ACCOUNT_NUMBER))
                db.execute("INSERT INTO loan_transactions (loan_id, transaction_type, amount, casa_account_number) VALUES (?, ?, ?, ?)",
                           (loan["id"], kind, amount, CASA_ACCOUNT_NUMBER))
                balance = db.execute("SELECT balance FROM casa_accounts WHERE account_number=?", (CASA_ACCOUNT_NUMBER,)).fetchone()["balance"]
                new_outstanding = outstanding - amount
            self.send_json(201, {"message": "Payment applied to loan account.", "loanAccountNumber": account_number,
                                 "amountPaid": amount, "outstandingBalance": round(new_outstanding, 2),
                                 "casaAccountNumber": CASA_ACCOUNT_NUMBER, "casaBalance": round(balance, 2)})
        except (ValueError, TypeError, KeyError, json.JSONDecodeError, UnicodeDecodeError, sqlite3.Error) as exc:
            self.send_json(400, {"error": str(exc) or "Invalid repayment."})


if __name__ == "__main__":
    initialize_db()
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("LMS API running at http://127.0.0.1:8000 (Ctrl+C to stop)")
    server.serve_forever()



