# LMS loan creation API

The LMS prototype supports loan creation, loan account lookup, and repayments backed by a local SQLite database. Personal, Home, and Education Loans use product codes 001, 002, and 003. A 2% processing fee is deducted from the net disbursement. The app seeds a CASA account (`100000000001`) with a balance of ₹10,000,000.

## Start the app

From this folder, run:

```powershell
py -3 server.py
```

Then open <http://127.0.0.1:8000> (you can check the API at <http://127.0.0.1:8000/api/health>, which should show `{"status":"ok"}`). Do not open `index.html` directly or use an editor's Live Server: the page and API must both be served by `server.py`. The database file `lms_loans.sqlite3` is created automatically on first start. Keep the server running while using the page. No third-party packages are required.

## API

- `GET /api/health` — server status
- `POST /api/loans` — validate and save an application plus all schedule rows; returns the new `id`
- `GET /api/loans` — list saved applications
- `GET /api/loans/{id}` — get one application and its repayment schedule
- `GET /api/loan-accounts/{12-digit-account-number}` — get loan details, disbursed amount, outstanding balance, and schedule
- `GET /api/casa-account` — get the demo CASA account and current balance
- `POST /api/repayments` — debit the demo CASA account and apply a partial payment, repayment, foreclosure, or prepayment to a loan

After updating the app, stop and restart `server.py` so it can migrate the existing SQLite database. If startup reports that the database is locked, save any pending changes and close the database viewer, then start the server again.

The browser submits JSON to the same server that serves the page. The collateral field currently persists its filename, MIME type and size as metadata; the file contents are not uploaded.
