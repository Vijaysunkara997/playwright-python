# LMS Loan Management System

The application uses a static HTML/CSS/JavaScript frontend, a Python API, and PostgreSQL. The intended deployment is Vercel for the frontend, Render for the backend, and Neon for PostgreSQL.

## Database and existing SQLite data

`server.py` connects only to PostgreSQL through `DATABASE_URL` and requires SSL. At startup it creates missing LMS tables and seeds the demo CASA account only when that account is absent. It does not open, modify, or copy from `lms_loans.sqlite3`.

The existing SQLite schema was inspected before defining the PostgreSQL schema. It contains `app_settings`, `casa_accounts`, `loan_transactions`, `loans`, and `repayment_schedule`, plus SQLite's internal `sqlite_sequence`. The actual database has `loan_transactions.principal_amount` and `loan_transactions.charges`, which were not present in the old Python schema; the PostgreSQL schema retains both columns. No SQLite customer rows were read for this inspection or copied during implementation.

The optional `migrate_sqlite_to_postgres.py` script is separate from normal server startup. It checks the source table and column lists, creates a SQLite backup, refuses a non-empty PostgreSQL target, copies all five application tables inside a PostgreSQL transaction, and verifies row counts. It requires `--confirm-migration`. Do not run it until the owner explicitly approves the data migration and confirms the destination database.

## Files

- `server.py` — PostgreSQL API server and local static-file server.
- `script.js` — existing LMS workflows, with API requests routed through `config.js`.
- `config.js` — public Render backend URL; it contains no secrets.
- `requirements.txt` — Python dependency list.
- `.env.example` — environment variable names with placeholder values only.
- `migrate_sqlite_to_postgres.py` — manual, guarded migration tool; never called by the server.

## Local backend and database test

Use a development Neon database or another non-production PostgreSQL database for local testing. Install the dependencies and set variables in the same PowerShell window that starts the server:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://USER:PASSWORD@HOST/DBNAME?sslmode=require"
$env:FRONTEND_ORIGIN = "http://127.0.0.1:8000"
$env:PORT = "8000"
python server.py
```

Keep the backend running, then open <http://127.0.0.1:8000>. With `config.js` left at its default empty URL, the local page uses the same-origin API. The backend creates its PostgreSQL schema on first start.

Check the API and database connection from another PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

The expected response is `status: ok`. This endpoint runs `SELECT 1` against PostgreSQL, so it checks the Neon connection as well as the API process. A database connection failure returns HTTP 503 without logging credentials.

## Render backend deployment

Create a Render **Web Service** from this repository. Set the service root directory to the directory containing `server.py`.

- Build command: `pip install -r requirements.txt`
- Start command: `python server.py`
- Environment variable `DATABASE_URL`: the Neon PostgreSQL connection string, copied directly into Render's secret environment variable field. Keep `sslmode=require` in the URL; the server also enforces SSL.
- Environment variable `FRONTEND_ORIGIN`: the exact Vercel origin, for example `https://your-project.vercel.app`, with no path or trailing slash. Multiple approved origins may be comma-separated.
- `PORT`: Render supplies this automatically; the server binds to `0.0.0.0` and reads it.

Do not put `DATABASE_URL` in GitHub, `config.js`, or Vercel. The frontend configuration is public. The backend creates the schema but does not migrate SQLite records.

After Render deploys, test `https://YOUR-RENDER-SERVICE.onrender.com/api/health`. Expect `{"status":"ok"}`. A 503 means the Render service could not connect to Neon; check the Render `DATABASE_URL` and Neon network settings without printing the secret.

## Vercel frontend deployment

Deploy this directory as a static site. In Vercel, select the **Other** framework preset, leave the build command empty, and set the output directory to the project root containing `index.html`. No frontend build command is required; `index.html`, `style.css`, `script.js`, and `config.js` are served as static files.

Before deploying, edit `config.js` and set the public Render service origin:

```javascript
window.LMS_CONFIG = {
  API_BASE_URL: "https://YOUR-RENDER-SERVICE.onrender.com"
};
```

Do not add a trailing slash. Redeploy Vercel after changing `config.js`. The API helper fails with a clear configuration message if a remote frontend is deployed without a backend URL. In Render, set `FRONTEND_ORIGIN` to the Vercel production domain exactly. If you use Vercel preview URLs, add the approved preview origins as a comma-separated list in Render.

To deploy from the Vercel CLI after linking the project and configuring `config.js`:

```powershell
npm install --global vercel
vercel link
vercel deploy --prod
```

## End-to-end checks

Use a development database, not production customer data.

1. Open the Vercel URL and confirm the browser's Network panel sends API requests to the Render domain.
2. Check `GET https://YOUR-RENDER-SERVICE.onrender.com/api/health` and confirm `{"status":"ok"}`.
3. In Account Opening, submit an 8-digit CIF and choose a loan product.
4. Enter a positive loan amount, a 12-digit repayment account, and ECS or NACH.
5. Set interest from 10% to 12%, choose fixed/floating and a repayment frequency, then generate and review the schedule and CSV export.
6. Save the loan and note the returned 12-digit loan account number.
7. Look up that number in Loan Accounts.
8. In Repayments, test an installment or part payment and verify the updated CASA and loan balances. Test foreclosure with the exact outstanding balance.

The attachment control retains the existing behavior: it records file metadata in the loan record, not the file contents.

## Manual SQLite migration (not run)

The migration script is intentionally not part of deployment or server startup. Only after explicit approval, set `DATABASE_URL` to the approved destination, stop application writes, and run this command from this directory:

```powershell
python migrate_sqlite_to_postgres.py --confirm-migration
```

The script creates a timestamped backup alongside `lms_loans.sqlite3`, validates the complete inspected table and column lists, rejects a populated destination, and commits the PostgreSQL copy only after row-count verification. The SQLite source and its backup are retained. Do not run this command without approval.
