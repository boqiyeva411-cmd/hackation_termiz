# AgroAIoT Architecture

```text
Soil Moisture Sensor
        ↓
    Arduino UNO
        ↓
   Serial / Demo Mode
        ↓
     Flask app
        ↓
     SQLite DB
        ↓
    Gemini API
        ↓
AI Recommendation
        ↓
  Web Dashboard
```

The current prototype intentionally keeps the architecture moderate in complexity. ESP32/Wi-Fi, DHT sensors, water level sensing and LoRa can be added later without changing the public dashboard concept.

## Geolocation va ob-havo

Foydalanuvchi `signup` yoki `login` vaqtida brauzerning Geolocation API orqali latitude/longitude yuboradi. Koordinatalar `users.latitude`, `users.longitude` va `users.location_label` maydonlarida saqlanadi. Ruxsat berilmasa `DEFAULT_LATITUDE`, `DEFAULT_LONGITUDE` va `DEFAULT_LOCATION_NAME` ishlatiladi.

Dashboard tashqi muhit ma’lumotlarini Open-Meteo `current` API orqali oladi. So‘rovda 2 metr harorat, nisbiy namlik, WMO ob-havo kodi, bulutlilik, quyosh nurlanishi, shamol va yog‘ingarchilik ishlatiladi. Ob-havo so‘rovlari 10 daqiqalik server-side cache bilan cheklangan, shuning uchun 10 soniyalik dashboard polling tashqi API’ni ortiqcha band qilmaydi.
