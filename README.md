# MarketPulse

MarketPulse is a supermarket sales analytics application with:

- A React + TypeScript frontend deployable to Vercel
- Tailwind CSS styling and Recharts visualizations
- A FastAPI backend deployable to Render
- MongoDB Atlas for authentication, sales, reports and revoked JWTs
- JWT authentication and role-based CSV import

## Local development

1. Create `.env` from `.env.example` and set MongoDB, JWT, and frontend-origin values.
2. Install Python dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Start the FastAPI backend:

   ```powershell
   python -m uvicorn backend.api:app --host 127.0.0.1 --port 8000
   ```

4. Install and start the React frontend:

   ```powershell
   cd frontend
   npm install
   Copy-Item .env.example .env
   npm run dev
   ```

The frontend opens at `http://localhost:5173` and calls the API at `http://127.0.0.1:8000`.

The frontend has a local-development API fallback, but Vercel production builds require `VITE_API_URL`. Set it to the public Render API URL.

## Features

- JWT login, staff registration, profile and secure password changes
- Admin-only CSV preview and duplicate-safe MongoDB import
- Filtered dashboard KPIs and Recharts visualizations
- Searchable, sortable, paginated sales table with sale details
- Monthly, annual, category, branch and payment analysis
- CSV and PDF report exports
- MongoDB report history
- Responsive desktop and mobile navigation

## Vercel frontend

1. Import the repository into Vercel.
2. Set the project root directory to `frontend`.
3. Set `VITE_API_URL` to the public Render API URL, for example `https://marketpulse-api.onrender.com`.
4. Deploy. `frontend/vercel.json` handles SPA routes.

## Render backend

1. Create a new Blueprint or Web Service from the repository.
2. Use `render.yaml`, or configure:
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn backend.api:app --host 0.0.0.0 --port $PORT`
3. Set `MONGODB_URI`, `JWT_SECRET_KEY`, and `MARKETPULSE_FRONTEND_ORIGINS` in Render.
4. Set `MARKETPULSE_FRONTEND_ORIGINS` to the exact Vercel origin, such as `https://marketpulse.vercel.app`.

The backend uses CORS allowlisting for the configured Vercel origin and local Vite development origins.

The backend exposes `GET /health` for Render health checks.

## Authentication

The React login page calls:

- `POST /auth/login`
- `POST /auth/register`
- `GET /auth/me`
- `POST /auth/logout`

JWT access tokens remain in browser local storage. Logout revokes the token server-side.

## Data API

Authenticated users can fetch sales with `GET /sales`. Only an admin account can import CSV data through `POST /sales/import`. Reports are available through `POST /reports` and `GET /reports`.

The dashboard uses `GET /dashboard/overview`, and sales analysis uses `GET /analysis`. Upload validation uses `POST /sales/import/preview`.

## Security

- MongoDB URI and JWT secret are backend environment variables only.
- Passwords are bcrypt-hashed.
- JWT sessions are signed and revoked on logout.
- CORS origins are allowlisted.
- The Vercel frontend never receives MongoDB credentials.
