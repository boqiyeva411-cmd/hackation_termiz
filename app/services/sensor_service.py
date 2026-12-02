import random
import time

try:
    import serial
except ImportError:  # pragma: no cover
    serial = None

from ..config import Config
from ..database import create_alert, insert_reading, latest_reading


_runtime_demo_reading = None


def status_from_moisture(value):
    value = float(value)
    if value < 30:
        return "DRY"
    if value <= 70:
        return "NORMAL"
    return "WET"


def build_demo_reading():
    """Generate a transient demo reading without writing to SQLite."""
    global _runtime_demo_reading

    if _runtime_demo_reading is None:
        previous = latest_reading()
        base = float(previous["soil_moisture"]) if previous else 62.0
        _runtime_demo_reading = {
            "soil_moisture": base,
            "temperature": 28.0,
            "humidity": 60.0,
            "water_level": 75.0,
            "soil_temperature": 24.0,
            "light": 450.0,
        }

    moisture = max(
        15.0,
        min(85.0, round(_runtime_demo_reading["soil_moisture"] + random.uniform(-3.5, 3.5), 1)),
    )
    temperature = round(random.uniform(25, 32), 1)
    humidity = round(random.uniform(45, 75), 1)
    water_level = round(random.uniform(60, 90), 1)
    soil_temperature = round(random.uniform(20, 28), 1)
    light = round(random.uniform(250, 900), 0)
    soil_temperature = round(random.uniform(20, 28), 1)
    light = round(random.uniform(250, 900), 0)

    _runtime_demo_reading = {
        "soil_moisture": moisture,
        "temperature": temperature,
        "humidity": humidity,
        "water_level": water_level,
        "soil_temperature": soil_temperature,
            "soil_temp": soil_temperature, "air_temp": temperature, "air_humidity": humidity,
        "light": light,
    }

    return {
        "sensor_id": "SM-001",
        "soil_moisture": moisture,
        "temperature": temperature,
        "humidity": humidity,
        "water_level": water_level,
        "soil_temperature": soil_temperature,
            "soil_temp": soil_temperature, "air_temp": temperature, "air_humidity": humidity,
        "light": light,
        "status": status_from_moisture(moisture),
        "mode": "demo",
    }


def read_serial_reading(port=None):
    """Read a line such as: SOIL:42.5 TEMP:29.4 HUM:58 WATER:77."""
    port = (port or Config.SERIAL_PORT or "").strip()
    if not serial or not port:
        return None

    try:
        with serial.Serial(port, Config.SERIAL_BAUD, timeout=1) as ser:
            line = ser.readline().decode("utf-8", errors="ignore").strip()

        if not line:
            return None

        values = {}
        for item in line.split():
            if ":" not in item:
                continue
            key, value = item.split(":", 1)
            values[key.upper()] = value

        if "SOIL" not in values:
            return None

        soil = float(values["SOIL"])
        return {
            "sensor_id": "SM-001",
            "soil_moisture": soil,
            "temperature": float(values["TEMP"]) if "TEMP" in values else None,
            "humidity": float(values["HUM"]) if "HUM" in values else None,
            "water_level": float(values["WATER"]) if "WATER" in values else None,
            "soil_temperature": float(values["SOILTEMP"]) if "SOILTEMP" in values else None,
            "light": float(values["LIGHT"]) if "LIGHT" in values else None,
            "status": status_from_moisture(soil),
            "mode": "serial",
        }
    except (OSError, ValueError, AttributeError, UnicodeDecodeError):
        return None


def _process_alerts(reading, previous):
    previous_status = None
    if previous:
        try:
            previous_status = status_from_moisture(previous["soil_moisture"])
        except (KeyError, TypeError, ValueError):
            previous_status = None

    current_status = reading["status"]
    if current_status == previous_status:
        return

    if current_status == "DRY":
        create_alert(
            "Critical",
            f"Tuproq namligi juda past: {reading['soil_moisture']}%. Sug‘orish holatini tekshiring.",
        )
    elif current_status == "WET":
        create_alert(
            "Warning",
            f"Tuproq namligi yuqori: {reading['soil_moisture']}%. Ortiqcha sug‘orishni tekshiring.",
        )
    elif previous_status in {"DRY", "WET"}:
        create_alert(
            "Info",
            f"Tuproq namligi me’yoriy diapazonga qaytdi: {reading['soil_moisture']}%.",
        )


def get_current_reading(serial_port=None, persist=False):
    """Return a current reading.

    persist=False is used by dashboard/API polling and never writes a reading.
    persist=True is used by ingestion code to persist and alert.
    """
    previous = latest_reading()

    reading = None
    if not Config.DEMO_MODE:
        reading = read_serial_reading(serial_port)

    if reading is None:
        reading = build_demo_reading()

    if persist:
        insert_reading(reading)
        _process_alerts(reading, previous)

    return reading


def ingest_current_reading(serial_port=None):
    """Explicitly read and persist one sensor sample."""
    return get_current_reading(serial_port=serial_port, persist=True)


def get_latest_stored_reading():
    return latest_reading()


def seed_demo_history(count=24):
    if latest_reading() is not None:
        return

    value = 62.0
    for _ in range(count):
        value = max(20, min(80, value + random.uniform(-4, 4)))
        reading = {
            "sensor_id": "SM-001",
            "soil_moisture": round(value, 1),
            "temperature": round(26 + random.uniform(-1.5, 3.5), 1),
            "humidity": round(58 + random.uniform(-8, 10), 1),
            "water_level": round(76 + random.uniform(-10, 10), 1),
            "status": status_from_moisture(value),
            "mode": "demo",
        }
        insert_reading(reading)
        time.sleep(0.01)


def irrigation_npk_recommendation(reading, crop="pomidor"):
    moisture=float(reading.get("soil_moisture",50)); temp=float(reading.get("soil_temp",reading.get("soil_temperature",22)) or 22)
    irrigation_l_m2=0 if moisture>=65 else round(max(1, (65-moisture)*0.12),1)
    npk={"N":round(0.8 if temp<18 else 1.0,1),"P":0.5,"K":0.8}
    return {"irrigation_l_m2":irrigation_l_m2,"npk_g_m2":npk,"note":"Me’yorlar taxminiy: ekin turi, tuproq tahlili va vegetatsiya bosqichiga qarab agronom tomonidan moslashtiriladi."}
