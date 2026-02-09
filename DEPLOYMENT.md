# Deployment Guide: render.com

This guide explains how to deploy the TCM app on **render.com** (free tier PaaS).

## Overview

render.com offers:
- Free tier: 750 compute hours/month (~1 small app always running)
- Native Python/Flask support
- Built-in environment variables & secrets management
- PostgreSQL database (optional)
- Automatic HTTPS via Let's Encrypt
- Easy GitHub integration for auto-deployments

## Quick Start

### 1. Prepare Your Repository

Ensure your project root contains:
- `wsgi.py` → WSGI entry point
- `Procfile` → tells render.com how to run the app
- `requirements.txt` → Python dependencies (includes `gunicorn`)
- `tcm_app/` → Flask app code
- `data/tcm.db` → SQLite database (initial seed)

All these are now present in the repo.

### 2. Push to GitHub

```bash
git init
git add .
git commit -m "Initial commit: TCM app ready for render.com"
git remote add origin https://github.com/YourUsername/tcm-db.git
git branch -M main
git push -u origin main
```

### 3. Create a render.com Account & Deploy

1. Go to [render.com](https://render.com) and sign up (free).
2. Click **New → Web Service**.
3. Connect your GitHub repository (authorize render.com to access it).
4. Select the repo (`tcm-db`) and configure:
   - **Name:** tcm-app
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r tcm_app/requirements.txt` (or leave blank, render.com auto-detects)
   - **Start Command:** `gunicorn wsgi:app` (or leave blank, Procfile will be read)
   - **Plan:** Free (750 hours/month)
   - **Region:** Choose closest to your users (e.g., Germany: `fra`)

5. Click **Create Web Service**.

### 4. Set Environment Variables

In the render.com dashboard, go to your service → **Environment**:

| Variable | Value | Notes |
|----------|-------|-------|
| `FLASK_SECRET_KEY` | (generate a strong random string) | Use a long random value, e.g., `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `ADMIN_PASSWORD` | (your secure password) | Keep this private! |
| `TOKEN_TTL_DAYS` | 7 | Adjust as needed |
| `PORT` | (leave blank or 10000) | render.com sets this automatically |

**Do NOT commit `.env` or passwords to GitHub!**

### 5. Deploy & Access

- Once environment variables are set, render.com will auto-deploy.
- Your app will be live at: `https://tcm-app.onrender.com` (or your custom domain).
- Access via: `https://tcm-app.onrender.com/access`
- Log in with admin password set above.

---

## Database: SQLite vs PostgreSQL

### Current Setup: SQLite

Your app uses SQLite (`data/tcm.db`). On render.com:
- ✅ Works initially
- ⚠️ File system is **ephemeral**: if the app restarts, changes may be lost
- ✅ Okay for **read-mostly** apps (initial seed + occasional token creation)

**Recommendation:** If users frequently add/modify data, migrate to **PostgreSQL** (see below).

### Option A: Keep SQLite (Recommended for Initial Test)

Pros:
- No setup needed
- Zero cost
- Easy to backup locally

Cons:
- Data loss risk on restart
- Not ideal for multi-user concurrent writes

**To persist SQLite:** Set up a **Render Disk** (paid add-on) to mount at `/data/` and store `tcm.db`. Or daily backup via cron (more complex).

### Option B: Migrate to PostgreSQL (Recommended for Production)

1. **Create a Render PostgreSQL Database:**
   - In render.com dashboard: **New → PostgreSQL**
   - Note the connection string (e.g., `postgresql://user:pass@...`)

2. **Update your app to use PostgreSQL:**
   - Install `psycopg2-binary`: add to `requirements.txt`
   - Modify `tcm_app/app.py` to detect PostgreSQL vs SQLite:
     ```python
     DB_URL = os.environ.get('DATABASE_URL')
     if DB_URL:
         # Use PostgreSQL
         import psycopg2
         conn = psycopg2.connect(DB_URL)
     else:
         # Use SQLite locally
         import sqlite3
         conn = sqlite3.connect(DB_PATH)
     ```
   - Run migrations to create tables from your current SQLite schema.

3. **Set `DATABASE_URL` environment variable** in render.com dashboard → paste the PostgreSQL connection string.

**This ensures data persists across restarts.**

---

## Monitoring & Troubleshooting

### View Logs
- In render.com dashboard → your service → **Logs** tab
- Watch for errors related to `FLASK_SECRET_KEY`, `ADMIN_PASSWORD`, or database connection.

### Common Issues

| Problem | Solution |
|---------|----------|
| `ModuleNotFoundError: No module named 'tcm_app'` | Ensure `Procfile` points to `wsgi:app` and `wsgi.py` imports `from tcm_app.app import app` |
| `INTERNAL SERVER ERROR` | Check logs; verify env vars are set (`FLASK_SECRET_KEY`, `ADMIN_PASSWORD`) |
| `Cannot access database` | If using SQLite, files may be ephemeral. Migrate to PostgreSQL or set up Render Disk. |
| Service crashes after 30s | Check `Procfile` syntax and `Start Command`; ensure port is not hardcoded |

### Manual Restart
- Dashboard → your service → **Manual Restart** button

---

## Custom Domain

To use your own domain (e.g., `tcm.example.com`):

1. In render.com dashboard → your service → **Settings → Custom Domain**
2. Add your domain
3. Update DNS at your registrar (domainfactory, etc.) to point to render.com's nameservers or CNAME

Render.com automatically manages HTTPS for custom domains.

---

## Backups & Safety

- **SQLite:** Download `data/tcm.db` from your local machine before each deploy. Store backups.
- **PostgreSQL:** Enable automated backups in render.com PostgreSQL settings (free tier = 7-day retention).
- **Secrets:** Never commit `FLASK_SECRET_KEY` or `ADMIN_PASSWORD` to git. Always set via render.com environment variables.

---

## Auto-Deploys

Once connected to GitHub:
- Every `git push` to `main` triggers an auto-deploy on render.com.
- Disable auto-deploy in dashboard → **Auto-Deploy** toggle if you want manual control.

---

## Next Steps

1. Create GitHub repo and push code.
2. Sign up for render.com.
3. Deploy from GitHub.
4. Set environment variables.
5. Test at `https://tcm-app.onrender.com/access`.
6. (Optional) Migrate to PostgreSQL for production readiness.

Questions? Check [render.com docs](https://render.com/docs).
