# AgroAIoT

**AI + IoT Smart Farming Monitoring Platform**

AgroAIoT is a Flask prototype for collecting soil/environment readings, storing them in SQLite, visualizing them in a SaaS-style dashboard, and generating farmer-friendly recommendations with the Gemini API.

## MVP + account system

- Flask web application
- SQLite database
- SQLAlchemy `User` model
- Flask-Login session authentication
- Farmer/Admin roles
- Signup, login, logout and login-protected workspace
- Optional TOTP two-factor authentication
- CSRF protection for state-changing requests
- Glassmorphism authentication UI
- SaaS dashboard shell with Lucide SVG icons
- Responsive off-canvas mobile sidebar + user profile dropdown
- Profile/avatar/email/phone management
- Password change
- 2FA setup and verification
- IoT serial port per-user setting
- Optional per-user Gemini API key override (encrypted at rest)
- Notification frequency preferences
- Demo sensor mode
- Soil moisture dashboard
- Chart.js analytics with gradient fills and smooth curves
- 10-second monitoring polling
- Live threshold Toast notifications
- Alerts and recommendation history
- Gemini API integration with local fallback
- Arduino UNO soil moisture prototype

## Project structure

```text
AgroAIoT/
├── app.py
├── app/
│   ├── __init__.py
│   ├── config.py
│   ├── database.py
│   ├── routes.py
│   └── services/
├── hardware/
├── templates/
├── static/
│   ├── css/
│   ├── js/
│   └── uploads/
├── data/
├── database/
└── docs/
```

## Requirements

- Python 3.10+
- Arduino IDE for hardware prototype
- Optional Gemini API key

## Install

```bash
git clone <your-repository-url>
cd AgroAIoT

python3 -m venv venv
```

Linux/macOS:

```bash
source venv/bin/activate
```

Windows:

```powershell
venv\Scripts\activate
```

Install packages:

```bash
pip install -r requirements.txt
```

Create runtime configuration:

```bash
cp .env.example .env
```

On Windows, copy `.env.example` to `.env` manually.

## Configure `.env`

```env
FLASK_SECRET_KEY=replace-with-a-long-random-secret
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
DEMO_MODE=True
SERIAL_PORT=
SERIAL_BAUD=9600

# Optional first-admin bootstrap
ADMIN_EMAIL=
ADMIN_PASSWORD=
```

Never commit a real `.env` file or real API keys.

### First admin

Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` before the first application start. AgroAIoT will create that account with the `admin` role when the address does not already exist.

Public signup always creates a `farmer` account. This prevents privilege escalation through the signup form.

## Run

```bash
python3 app.py
```

Open:

```text
http://127.0.0.1:5000
```

## Authentication

### Public

- `/`
- `/login`
- `/signup`
- `/verify-2fa`

### Authenticated workspace

- `/dashboard`
- `/sensors`
- `/analytics`
- `/alerts`
- `/recommendations`
- `/settings`
- `/api/sensors`
- `/api/monitoring`
- `/api/readings`
- `/api/ai`

Flask-Login protects the workspace with `@login_required`.

## Settings

The Settings page has three tabs:

### Shaxsiy Ma’lumotlar

- Profile avatar upload
- Full name
- Email
- Phone
- Read-only role display

### Xavfsizlik

- Current password
- New password
- Password confirmation
- TOTP two-factor authentication

### Tizim va AI Sozlamalari

- IoT serial port
- Per-user Gemini API key override
- Notification frequency

User Gemini API keys are encrypted before being stored in SQLite. The project never renders the full key into HTML.

## 2FA flow

1. Open **Settings → Xavfsizlik**.
2. Enter the current password.
3. Enable the 2FA switch.
4. Save once to generate a TOTP secret.
5. Add the secret to Google Authenticator, Microsoft Authenticator, or another TOTP application.
6. Enter the generated 6-digit code and save again.
7. On the next login, password authentication is followed by a TOTP challenge.

## Demo mode

With:

```env
DEMO_MODE=True
```

AgroAIoT generates demo sensor values and stores them in SQLite.

The dashboard then polls:

```text
GET /api/monitoring
```

every 10 seconds and updates:

- soil moisture
- temperature
- humidity
- water level
- field condition ring
- Chart.js history

Threshold transitions trigger live Toast notifications.

## Serial integration

Hardware files:

```text
hardware/arduino/soil_moisture/soil_moisture.ino
hardware/arduino/alert_system/alert_system.ino
```

Expected serial tokens follow the existing prototype path, for example:

```text
SOIL:42.5 TEMP:28.3 HUM:61 WATER:76
```

A user-specific port in Settings takes precedence over the system `.env` serial port when `DEMO_MODE=False`.

Calibrate the sensor before relying on threshold-based readings:

```text
docs/calibration.md
```

## AI

When a user API key is configured, it takes precedence over the system Gemini key. Otherwise AgroAIoT falls back to the system-level `GEMINI_API_KEY`.

If no valid API key is available, the local rule-based recommendation remains active.

The application does not expose API keys in the frontend.

## Security notes

- Passwords are stored with Werkzeug password hashing.
- Flask-Login manages authenticated sessions.
- CSRF tokens are required for POST/PUT/PATCH/DELETE requests.
- New public accounts are always `farmer`.
- User Gemini API overrides are encrypted using a key derived from `FLASK_SECRET_KEY`.
- Avatar uploads are limited to common image extensions and the Flask request body is size-limited.
- Production deployments should use a strong secret key, HTTPS, a production WSGI server, and a managed database when traffic grows.

## Roadmap

1. Calibrate soil moisture sensor
2. Add DHT11/DHT22
3. Add ESP32 Wi-Fi transport
4. Connect a field gateway
5. Add a real-field dataset
6. Replace/augment rule thresholds with ML models
7. Add water tank monitoring and automated irrigation prototype
8. Add computer vision for plant health

## Farmer login

Use **Sign up** to create a normal user account. New self-registered accounts always use the `farmer` role. After signup, the app signs the user in automatically and redirects to `/dashboard`.

## Geolokatsiya va ob-havo

`/login` va `/signup` shakllari brauzer Geolocation API orqali latitude/longitude olishga harakat qiladi. Ruxsat berilmasa yoki API mavjud bo‘lmasa, tizim `DEFAULT_*` sozlamalaridagi Toshkent fallback koordinatalaridan foydalanadi. Kirgandan keyin tizim `/api/location` orqali aniqlangan koordinatalarni profilga yangilaydi.

Dashboard Open-Meteo current weather ma’lumotlarini foydalanuvchining koordinatalari asosida ko‘rsatadi: tashqi havo harorati, ob-havo holati, bulutlilik, shamol va quyosh nurlanishi. Ob-havo so‘rovlariga 10 daqiqalik server-side cache qo‘llanadi, dashboard datchik pollingi esa 10 soniya davom etadi.

`.env` uchun geolokatsiya fallback sozlamalari:

```env
DEFAULT_LATITUDE=41.2995
DEFAULT_LONGITUDE=69.2401
DEFAULT_LOCATION_NAME=Toshkent
WEATHER_API_URL=https://api.open-meteo.com/v1/forecast
```

## O‘simlik kasalliklarini Vision AI orqali tahlil qilish

`/diagnose` sahifasi foydalanuvchidan ekin turi va o‘simlik rasmini qabul qiladi. Flask rasmni `static/uploads/diagnoses/` ichida UUID nomi bilan saqlaydi, shu paytdagi Arduino tuproq namligini oladi va `GEMINI_VISION_MODEL` orqali Gemini Vision tahlilini bajaradi. Tahlil `PlantDiagnosis` jadvaliga saqlanadi va `/diagnoses` orqali ko‘riladi.

Gemini API uchun `.env`:

```env
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
GEMINI_VISION_MODEL=gemini-2.5-flash
```

Vision natijasi kasallik/muammo, ishonchlilik, namlik xavfi, mahalliy vosita misollari, amaliy qadamlar va ogohlantirishdan iborat. Kimyoviy vosita bo‘yicha tavsiyalar mahsulot yorlig‘i, ekin bo‘yicha ruxsat va amaldagi O‘zbekiston talablarini mahalliy mutaxassis bilan tekshirish sharti bilan beriladi.

### Mahalliy vositalar bo‘yicha eslatma

Vision promptida O‘zbekistonda bozor/import manbalarida kuzatilgan `Skor Gold`, `Ridomil Gold MZ / Ridamill Gold` va `Previkur Energy` nomlari faqat mos kelganda variant sifatida beriladi. Platforma mavjudlik yoki huquqiy ro‘yxatdan o‘tganlikni kafolatlamaydi; yorliq, ekin, doza va kutish muddatini amaldagi mahalliy talablarga ko‘ra tekshirish shart.

## Vision va AI diagnostika (yangilangan)

`/diagnose` faol ekin, rasm va Arduino tuproq namligini birgalikda ishlatadi. Gemini Vision javobi structured JSON sifatida olinadi; javob sxemasi mos kelmasa, moslashuvchan text-JSON qayta urinish bajariladi. Vision xatolari endi `API kaliti kerak` deb yashirilmaydi: aniq xato turi server logiga yoziladi va foydalanuvchiga tushunarli xabar qaytariladi.

Dashboard AI tavsiyasi faol ekin + tuproq namligi + datchik harorati + havo namligi + suv sathi + tashqi ob-havo kontekstidan foydalanadi. `Faol ekin` foydalanuvchi profiliga tegishli `Crop` yozuvida saqlanadi.

## SQLite barqarorligi

SQLite `WAL`, `busy_timeout`, 30 soniyalik connection timeout va qisqa write retry mexanizmi bilan sozlangan. Dashboard polling (`/api/monitoring`) sensor reading'ni har chaqiruvda bazaga yozmaydi; persist qilish uchun `ingest_current_reading()` ishlatiladi.

## Gemini SDK

Loyiha `google-genai>=2.27,<3` bilan ishlaydi. API kalit `.env` yoki foydalanuvchining shifrlangan Settings kalitidan olinadi.
