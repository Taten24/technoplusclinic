# Technoplus License Server for Render

This is a small Flask API you can deploy to Render to control remote clinic locking and unlocking.

## What it does
- Stores each clinic's remote license status
- Lets the clinic app check whether it is active, suspended, or expired
- Lets you create, update, lock, and unlock clinics remotely

## Files
- `app.py` - main Flask API
- `requirements.txt` - Python packages for Render
- `render.yaml` - optional Render blueprint config
- `.env.example` - environment variables to set in Render

## Local test
```bash
python -m pip install -r requirements.txt
flask --app app seed-demo
python app.py
```

If you prefer to run with Gunicorn locally:
```bash
gunicorn app:app
```

## Deploy to Render
1. Unzip this folder.
2. Upload it to a new GitHub repository.
3. In Render, create a new **Web Service** from that repo.
4. Set:
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app`
5. Add these environment variables in Render:
   - `SECRET_KEY`
   - `REMOTE_ADMIN_KEY`
   - `DATABASE_URL`

## Recommended first environment variables
```text
SECRET_KEY=some-long-random-secret
REMOTE_ADMIN_KEY=your-private-admin-key
DATABASE_URL=sqlite:///license_server.db
```

## Better database later
For testing, SQLite is fine.
For real clients, use a hosted Postgres database and put its value into `DATABASE_URL`.

## Main endpoints
### Health check
`GET /health`

### Clinic license check
`POST /api/license/check`

Headers:
```text
X-License-Key: tech-remote-demo-key
```

JSON body:
```json
{
  "clinic_code": "CLINIC001"
}
```

### Create or update clinic
`POST /api/admin/clinic`

Headers:
```text
X-Admin-Key: your-admin-key
```

Example JSON:
```json
{
  "clinic_code": "CLINIC001",
  "clinic_name": "Demo Clinic",
  "license_key": "tech-remote-demo-key",
  "status": "active",
  "expires_on": "2026-12-31",
  "grace_days": 3,
  "modules": ["patients", "billing", "inventory"]
}
```

### Lock or unlock clinic
`POST /api/admin/lock`

Headers:
```text
X-Admin-Key: your-admin-key
```

Example JSON to suspend:
```json
{
  "clinic_code": "CLINIC001",
  "status": "suspended"
}
```

Example JSON to unlock:
```json
{
  "clinic_code": "CLINIC001",
  "status": "active",
  "expires_on": "2026-12-31"
}
```

## Hooking this into your clinic app
Set your clinic app to call:
```text
https://your-render-service.onrender.com/api/license/check
```

Send:
- clinic code
- `X-License-Key` header

Then use the returned status to allow or block write actions.
