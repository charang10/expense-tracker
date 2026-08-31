# Personal Expense Tracker

A small Flask app I built to actually track where my money goes, instead of forgetting about it after the third day of a spreadsheet. You log an expense, pick a category, and it gives you monthly/quarterly breakdowns without you doing any of the adding up yourself.

## About

I kept starting expense-tracking spreadsheets and abandoning them within a week — mostly because nothing summarized itself. So this is a REST API + simple frontend that does the boring part: category totals, daily averages, budget checks, all computed on the fly from whatever you've logged.

Sensitive fields (amount, description, note) are encrypted with Fernet before they touch the database, so a copy of the DB file on its own isn't readable.

## Features

- Add and delete expenses, with basic validation on amount/date/category/description
- Filter by category, month, or keyword
- Monthly summary — total spend, category breakdown, daily average, budget status
- Quarterly summary — Q1–Q4 view with month-wise breakdown and top spending category
- Per-category budget limits

## Tech stack

- Python + Flask (backend, REST API)
- SQLite for local dev, Turso (hosted SQLite) in production
- Fernet encryption for sensitive fields
- Plain HTML/CSS/JS on the frontend — no framework

## Running it locally

```bash
pip install -r requirements.txt
python app.py
```

Open `http://localhost:5000`. On first run it creates a local `expenses.db` and a `secret.key` file for encryption — nothing else to configure.

## Deploying (Vercel)

Vercel's serverless functions don't have a persistent disk, so a local `.db`/`.key` file gets wiped between cold starts. To get around that, the app switches to Turso automatically once three environment variables are set — locally it just uses the SQLite file like before.

| Mode | Trigger | Storage |
|---|---|---|
| Local dev | no env vars | `expenses.db` + `secret.key` files |
| Production | `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `ENCRYPTION_KEY` set | Turso + key from env |

1. Sign up at [turso.tech](https://turso.tech) and run `turso db create expenses-db`
2. `turso db show expenses-db --url` → this is your `TURSO_DATABASE_URL`
3. `turso db tokens create expenses-db` → this is your `TURSO_AUTH_TOKEN`
4. Generate an encryption key locally (don't do this step on Vercel):
   ```bash
   python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Save it somewhere safe — this is `ENCRYPTION_KEY`, and if you lose it, any data already encrypted with it is gone for good.
5. Push this repo to GitHub, then import it on vercel.com (Add New → Project)
6. In Project Settings → Environment Variables, add all three: `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `ENCRYPTION_KEY`
7. Deploy, then add a test expense and refresh the page to make sure it's actually persisting

## Validation rules

| Field | Rule |
|---|---|
| date | `YYYY-MM-DD`, can't be in the future |
| category | must be one of the predefined categories |
| amount | positive number, capped at ₹10,00,000 |
| description | required, up to 200 characters |

## Author

Built by [Charan G](https://github.com/charang10).
