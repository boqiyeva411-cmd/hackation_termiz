# AgroAIoT Authentication Architecture

## Components

```text
Browser
  │
  ├── Signup / Login
  │
  ▼
Flask Routes
  │
  ├── Flask-Login session
  ├── CSRF validation
  └── TOTP challenge when enabled
  │
  ▼
SQLAlchemy User
  │
  ├── password_hash
  ├── role
  ├── profile data
  └── encrypted Gemini override
```

## Authorization

Workspace routes use `@login_required`.

Public signup is intentionally limited to the `farmer` role. The optional environment bootstrap creates one `admin` account for prototype administration.

A future admin panel can reuse the same `User.role` field and add a dedicated role decorator without changing the authentication model.

## Passwords

Plain-text passwords are never stored. Passwords are hashed through Werkzeug's password hashing utilities.

## CSRF

All state-changing HTTP requests must include the session CSRF token. JavaScript POST requests send the same token through the `X-CSRFToken` header.

## TOTP

2FA uses time-based one-time passwords. The secret is generated server-side and verified with `pyotp`.

The prototype does not store recovery codes. Production deployments should add recovery codes, device management, rate limiting, and account recovery procedures.

## API keys

A user-specific Gemini API key is encrypted before persistence. The encryption key is derived from `FLASK_SECRET_KEY`, so changing the production secret invalidates existing encrypted user API-key values.

For production, store secrets in a dedicated secret manager when possible.
