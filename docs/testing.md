# AgroAIoT Verification Checklist

## Automated static checks

Run from the project root:

```bash
python -m compileall -q app app.py
node --check static/js/main.js
node --check static/js/dashboard.js
node --check static/js/charts.js
```

The Jinja templates should load without syntax errors when the Flask environment is installed.

## Manual authentication test

1. Start the app.
2. Open `/signup`.
3. Create a farmer account.
4. Confirm the browser lands on `/dashboard`.
5. Open `/settings#profile` and change name, email, phone and avatar.
6. Open `/settings#security` and change the password.
7. Enable 2FA and verify a six-digit TOTP code.
8. Log out and log in again.
9. Confirm the second-factor challenge appears.
10. Disable 2FA and confirm password-only login works.

## Authorization test

While logged out, direct visits to:

```text
/dashboard
/sensors
/analytics
/settings
/alerts
/recommendations
/api/sensors
/api/monitoring
/api/readings
/api/ai
```

should redirect to the login page or reject the unauthenticated request as appropriate.

## Dashboard polling test

With `DEMO_MODE=True`, keep `/dashboard` open. Every 10 seconds:

- metric values should refresh;
- the moisture chart should update;
- the condition ring should update;
- threshold transitions should generate a toast notification.

## Security checks

- Never commit `.env`.
- Use a strong production `FLASK_SECRET_KEY`.
- Do not expose Gemini API keys in HTML or JavaScript.
- Use HTTPS in production.
- Add rate limiting before exposing authentication endpoints publicly.
