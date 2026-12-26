# MarketPulse Project Report

## Abstract

MarketPulse is a Streamlit supermarket sales dashboard with local CSV analysis
and an optional MongoDB Atlas/FastAPI/JWT backend. It preserves shared
analytics, filters, report downloads and the six-page navigation.

## System architecture

```text
Streamlit frontend
    -> MarketPulse API client
    -> FastAPI JWT backend
    -> MongoDB Atlas
```

Local mode reads a source CSV or an in-memory uploaded CSV. MongoDB mode
requires the API server and does not fall back to local CSV on a database error.

## Technologies

- Python
- Streamlit
- FastAPI
- Uvicorn
- MongoDB Atlas
- PyMongo
- bcrypt
- PyJWT
- Pandas
- NumPy
- Plotly
- Matplotlib
- Seaborn

## Database design

MongoDB collections:

- `users`
- `sales`
- `reports`
- `revoked_tokens`

The sales collection stores dashboard-compatible fields plus a unique
`source_row_key`. Reports store owner, filter scope, aggregate payload and
creation time.

## Authentication

Public registration creates Staff users. Passwords are bcrypt-hashed. Login
returns a signed JWT. The backend validates JWT expiration and role on every
protected endpoint. Logout revokes the token by storing a token hash in MongoDB.

## Permissions

Staff can:

- Read sales
- Save and read owned reports
- Download reports

Admin can additionally:

- Import CSV sales

These permissions are enforced in FastAPI. Frontend role checks are only UX.

## Analytics

The existing shared analytics remain unchanged:

- Total Sales
- Total Transactions
- Average Sale
- Annual Sales
- Monthly and daily trends
- Category and branch performance
- Payment analysis

## Testing status

Local unit/API tests cover:

- Registration and login
- Password hashing
- JWT expiration
- Logout revocation
- Staff/Admin import permissions
- CSV validation
- Duplicate prevention
- Sales persistence
- Report save/history
- Dashboard calculations
- Six-page UI routes

Live MongoDB Atlas tests are opt-in and skipped without real staging settings.

## Limitations

- Live Atlas verification is pending.
- No email provider is configured for password reset.
- The source CSV is synthetic demonstration data.
- The dataset does not include product names, SKUs or costs.
