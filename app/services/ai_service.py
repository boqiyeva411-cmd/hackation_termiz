from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from ..config import Config


logger = logging.getLogger(__name__)


# Product names used only as a constrained reference list. The model must not
# invent availability, registration, dose, or label instructions.
UZBEKISTAN_MARKET_PRODUCTS = [
    {
        "name": "Skor Gold",
        "active_ingredient": "difenokonazol",
        "market_context": "O‘zbekiston agrobozorlarida uchrashi mumkin; amaldagi ro‘yxatni tekshirish shart",
    },
    {
        "name": "Ridomil Gold",
        "active_ingredient": "metalaksil-M + mankozeb formulalari",
        "market_context": "O‘zbekiston bozorida uchraydigan fungitsid brendi; amaldagi yorliqni tekshirish shart",
    },
    {
        "name": "Previkur Energy",
        "active_ingredient": "propamokarb + fosetil formulasi",
        "market_context": "mahalliy sotuvchidagi mavjudlik va ro‘yxatdan o‘tganligini tekshirish shart",
    },
    {
        "name": "IFO BORDO",
        "active_ingredient": "mis asosidagi preparat",
        "market_context": "O‘zbekistondagi IFODA mahsuloti sifatida uchraydi; amaldagi yorliqni tekshirish shart",
    },
    {
        "name": "BordoTAN",
        "active_ingredient": "mis asosidagi Bordo preparati",
        "market_context": "O‘zbekiston agrobozor listinglarida uchrashi mumkin; amaldagi yorliqni tekshirish shart",
    },
]


UZBEK_CROP_GUIDE = {
    "pomidor": "Issiq sharoitda ildiz zonasidagi namlikni barqaror saqlang, bargni uzoq vaqt nam qoldirmang va tomchilatib sug‘orishni afzal ko‘ring.",
    "bodring": "Issiqda suv stressi tez kuchayishi mumkin; namlikni barqaror ushlang va barglarni tez-tez ho‘llab turmang.",
    "kartoshka": "Ortiqcha namlik va uzoq nam barglar fitoftora kabi kasalliklar xavfini oshirishi mumkin; dala shamollanishini kuzating.",
    "uzum": "To‘qimalarning uzoq vaqt nam qolishi zamburug‘ xavfini oshirishi mumkin; tokzor shamollanishi va sug‘orishni boshqaring.",
    "olma": "Bog‘da bargning nam qolish muddati va shamollanishini kuzating; sug‘orishni ildiz zonasiga yo‘naltiring.",
    "g‘o‘za": "Issiq davrda sug‘orish oralig‘i va ildiz zonasi namligini bosqichma-bosqich kuzating.",
    "bug‘doy": "Dala namligi, bargdagi dog‘lar va shamollanishni muntazam kuzatish foydali.",
}


DIAGNOSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "disease_name": {
            "type": "string",
            "description": "Kasallik yoki fiziologik muammo nomi. Ko‘rinmasa aniq tashxis qo‘yilmasin.",
        },
        "confidence": {
            "type": "string",
            "enum": ["past", "o‘rta", "yuqori"],
        },
        "visual_findings": {
            "type": "array",
            "items": {"type": "string"},
        },
        "differential_diagnoses": {
            "type": "array",
            "items": {"type": "string"},
        },
        "moisture_risk_level": {
            "type": "string",
            "enum": ["past", "o‘rta", "yuqori"],
        },
        "moisture_risk_label": {"type": "string"},
        "moisture_analysis": {"type": "string"},
        "disease_risk": {"type": "string"},
        "local_treatments": {
            "type": "array",
            "items": {"type": "string"},
        },
        "practical_recommendations": {
            "type": "array",
            "items": {"type": "string"},
        },
        "crop_advice": {"type": "string"},
        "warning": {"type": "string"},
    },
    "required": [
        "disease_name",
        "confidence",
        "visual_findings",
        "differential_diagnoses",
        "moisture_risk_level",
        "moisture_risk_label",
        "moisture_analysis",
        "disease_risk",
        "local_treatments",
        "practical_recommendations",
        "crop_advice",
        "warning",
    ],
}


RECOMMENDATION_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "irrigation_action": {"type": "string"},
        "risk": {"type": "string"},
        "next_steps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "irrigation_action", "risk", "next_steps"],
}


def _product_context_text() -> str:
    return "\n".join(
        f"- {item['name']}: {item['active_ingredient']}. {item['market_context']}."
        for item in UZBEKISTAN_MARKET_PRODUCTS
    )


def _crop_context(crop_name: str) -> str:
    crop = (crop_name or "").strip().lower()
    for key, value in UZBEK_CROP_GUIDE.items():
        if key in crop:
            return value
    return "Ekin uchun yetarli lokal kontekst yo‘q; umumiy va ehtiyotkor agrotexnik tavsiyalar bilan cheklaning."


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _moisture_risk(value: Any) -> dict[str, str]:
    value = _safe_float(value)
    if value < 20:
        return {
            "level": "yuqori",
            "label": "Kuchli suvsizlik xavfi",
            "detail": "Tuproq namligi juda past; suv stressi ehtimoli yuqori.",
        }
    if value < 30:
        return {
            "level": "o‘rta",
            "label": "Suvsizlik xavfi",
            "detail": "Namlik past; suv stressi va o‘sish susayishi ehtimoli mavjud.",
        }
    if value <= 70:
        return {
            "level": "past",
            "label": "Umumiy me’yoriy skrining",
            "detail": "Umumiy skrining bo‘yicha keskin quruq yoki juda nam signal ko‘rinmayapti.",
        }
    if value <= 85:
        return {
            "level": "o‘rta",
            "label": "Ortiqcha namlik xavfi",
            "detail": "Namlik yuqori; ildiz zonasida havo almashinuvi yomonlashishi mumkin.",
        }
    return {
        "level": "yuqori",
        "label": "Juda yuqori namlik xavfi",
        "detail": "Uzoq davom etuvchi yuqori namlik ildiz muammolari va ayrim zamburug‘ xavfini oshirishi mumkin.",
    }


def local_recommendation(data: dict[str, Any], crop_name: str | None = None, weather: dict[str, Any] | None = None) -> dict[str, Any]:
    moisture = _safe_float(data.get("soil_moisture"))
    temperature = data.get("temperature")
    humidity = data.get("humidity")
    crop_name = (crop_name or "ekin ko‘rsatilmagan").strip()

    if moisture < 30:
        irrigation = "Tuproq namligi past. Sug‘orish ehtiyojini ildiz zonasida tekshiring; sug‘orish me’yorini ekin va tuproq turiga moslang."
    elif moisture <= 70:
        irrigation = "Tuproq namligi umumiy skrining bo‘yicha me’yoriy. Hozircha qo‘shimcha sug‘orishni shoshirmang va keyingi o‘lchovlarni kuzating."
    elif moisture <= 85:
        irrigation = "Tuproq namligi yuqori. Hozircha qo‘shimcha sug‘orishni cheklang va drenaj hamda ildiz zonasini tekshiring."
    else:
        irrigation = "Tuproq juda nam. Sug‘orishni vaqtincha to‘xtatish va drenajni tekshirish ustuvor."

    risk = _moisture_risk(moisture)
    summary = f"{crop_name} uchun tuproq namligi {moisture:.1f}%. {risk['detail']}"
    if temperature is not None and _safe_float(temperature) > 32:
        summary += " Datchik harorati yuqori bo‘lgani uchun issiqlik stressini ham kuzating."
    if humidity is not None and _safe_float(humidity) < 40:
        summary += " Havo namligi past, shuning uchun barglarda so‘lish va qurish belgilarini kuzating."

    next_steps = [
        "2–3 soat ichida tuproq namligini qayta o‘lchang.",
        "O‘simlik barglari va ildiz zonasi belgilarini ko‘zdan kechiring.",
        "Sug‘orish qarorini faqat bitta o‘lchovga emas, ketma-ket kuzatuvga asoslang.",
    ]

    if weather and weather.get("temperature_2m") is not None:
        next_steps.append(
            f"Tashqi havo haroratini ({_safe_float(weather['temperature_2m']):.1f}°C) ham sug‘orish vaqtini tanlashda hisobga oling."
        )

    return {
        "summary": summary,
        "irrigation_action": irrigation,
        "risk": risk["label"],
        "next_steps": next_steps,
    }


def _format_recommendation(result: dict[str, Any]) -> str:
    lines = [
        str(result.get("summary", "")).strip(),
        f"Sug‘orish: {str(result.get('irrigation_action', '')).strip()}",
        f"Xavf: {str(result.get('risk', '')).strip()}",
    ]
    steps = _normalise_list(result.get("next_steps"))
    if steps:
        lines.append("Keyingi qadamlar: " + " ".join(f"{i + 1}) {s}" for i, s in enumerate(steps[:4])))
    return "\n".join(line for line in lines if line)


def _parse_json_response(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, dict):
        return parsed
    if parsed is not None:
        try:
            dumped = parsed.model_dump()
            if isinstance(dumped, dict):
                return dumped
        except AttributeError:
            pass

    raw = getattr(response, "text", None) or ""
    cleaned = raw.strip()
    if not cleaned:
        return None

    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        payload = json.loads(cleaned)
        return payload if isinstance(payload, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            payload = json.loads(match.group(0))
            return payload if isinstance(payload, dict) else None
        except json.JSONDecodeError:
            return None


def _build_gen_config(
    *,
    temperature: float,
    max_output_tokens: int,
    schema: dict[str, Any] | None = None,
) -> types.GenerateContentConfig:
    kwargs: dict[str, Any] = {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
        "response_mime_type": "application/json",
    }
    if schema is not None:
        kwargs["response_schema"] = schema

    # Disable thinking tokens if supported by SDK so output tokens are never truncated.
    if hasattr(types, "ThinkingConfig"):
        try:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        except Exception:
            pass

    return types.GenerateContentConfig(**kwargs)


def generate_ai_recommendation(
    data: dict[str, Any],
    api_key: str | None = None,
    weather: dict[str, Any] | None = None,
    crop_name: str | None = None,
) -> tuple[str, str]:
    api_key = (api_key or "").strip() or Config.GEMINI_API_KEY
    crop_name = (crop_name or "").strip() or "Ekin ko‘rsatilmagan"

    if not api_key:
        logger.warning("Gemini API kaliti topilmadi; lokal tavsiya ishlatilmoqda.")
        local = local_recommendation(data, crop_name, weather)
        return _format_recommendation(local), "local"

    risk = _moisture_risk(data.get("soil_moisture"))
    weather = weather or {}
    prompt = f"""
Siz O‘zbekistonda ishlaydigan tajribali agronom-maslahatchisiz. Fermerga qisqa, aniq,
amalda bajariladigan tavsiya bering. Tashxis yoki sababni ma’lumot yetarli bo‘lmasa
aniq fakt sifatida yozmang.

FAOL EKIN: {crop_name}

DATCHIKLAR:
- Tuproq namligi: {data.get('soil_moisture')}%
- Datchik harorati: {data.get('temperature')} °C
- Havo namligi: {data.get('humidity')}%
- Suv sathi: {data.get('water_level')}%
- Holat: {data.get('status')}

TASHQI OB-HAVO:
- Harorat: {weather.get('temperature_2m', 'mavjud emas')} °C
- Holat: {weather.get('description', 'mavjud emas')}
- Quyosh nurlanishi: {weather.get('shortwave_radiation', 'mavjud emas')} W/m²
- Bulutlilik: {weather.get('cloud_cover', 'mavjud emas')}%
- Shamol: {weather.get('wind_speed_10m', 'mavjud emas')} km/soat

NAMLIK SKRININGI:
{risk['label']} — {risk['detail']}

EKIN KONTEKSTI:
{_crop_context(crop_name)}

QOIDALAR:
1. Sug‘orish bo‘yicha qarorni faqat tuproq namligiga emas, ekin, harorat va tashqi ob-havoga bog‘lang.
2. Bitta o‘lchovdan uzoq muddatli xulosa chiqarmang.
3. Raqamlarni o‘ylab topmang.
4. Javob o‘zbek lotin tilida bo‘lsin.
5. Konkret keyingi qadamlarni yozing.

Natijani FAQAT JSON ko‘rinishida qaytaring (markdown ishlatmang):
{{
  "summary": "hozirgi holatning bir jumlalik mazmuni",
  "irrigation_action": "hozir sug‘orish kerakmi, kutish kerakmi yoki tekshirish kerakmi",
  "risk": "asosiy xavf",
  "next_steps": ["aniq qadam 1", "aniq qadam 2", "aniq qadam 3"]
}}
""".strip()

    client = genai.Client(api_key=api_key)
    model_name = getattr(Config, "GEMINI_MODEL", None) or "gemini-3.8-flash"
    response = None

    # 1. Preferred path: schema-constrained JSON
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=_build_gen_config(
                temperature=0.15,
                max_output_tokens=1500,
                schema=RECOMMENDATION_SCHEMA,
            ),
        )
    except Exception as exc:
        logger.warning(
            "Gemini schema tavsiyasi rad etildi (%s: %s); oddiy JSON bilan qayta urinilmoqda.",
            type(exc).__name__,
            exc,
        )

    # 2. Compatibility fallback: plain JSON without response_schema
    if response is None:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=_build_gen_config(
                    temperature=0.15,
                    max_output_tokens=1500,
                    schema=None,
                ),
            )
        except Exception as exc:
            logger.exception("Gemini tavsiya API so‘rovi muvaffaqiyatsiz tugadi: %s", exc)

    payload = _parse_json_response(response)
    if payload and (payload.get("summary") or payload.get("irrigation_action")):
        return _format_recommendation(payload), "gemini"

    if response is not None:
        logger.error("Gemini tavsiya javobi JSON emas: %r", getattr(response, "text", None))

    local = local_recommendation(data, crop_name, weather)
    return _format_recommendation(local), "local"


def _normalise_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if value is None:
        return []
    text = str(value).strip()
    return [text] if text else []


def _filter_local_treatments(items: Any) -> list[str]:
    """Allow only product names from our explicit reference catalog."""
    allowed = {
        item["name"].lower(): item["name"]
        for item in UZBEKISTAN_MARKET_PRODUCTS
    }
    result = []
    for item in _normalise_list(items):
        lower = item.lower()
        matched = next((canonical for key, canonical in allowed.items() if key in lower), None)
        if matched:
            result.append(item)
    return result


def _vision_error_fallback(crop_name: str, soil_moisture_level: Any, reason: str) -> dict[str, Any]:
    risk = _moisture_risk(soil_moisture_level)
    return {
        "analysis_status": "error",
        "error_message": reason,
        "disease_name": "Rasm bo‘yicha tashxis bajarilmadi",
        "confidence": "past",
        "visual_findings": [],
        "differential_diagnoses": [],
        "moisture_risk_level": risk["level"],
        "moisture_risk_label": risk["label"],
        "moisture_analysis": risk["detail"],
        "disease_risk": "Rasm asosidagi tashxis bajarilmadi; kasallik nomi taxmin qilinmaydi.",
        "local_treatments": [],
        "practical_recommendations": [
            "Rasmni yorug‘ va aniq sharoitda qayta yuboring.",
            "Gemini Vision API kaliti va model nomini tekshiring.",
            "Muammo davom etsa, server logidagi Gemini xatosini tekshiring.",
        ],
        "crop_advice": _crop_context(crop_name),
        "warning": reason,
    }


def analyze_plant_image(
    image_path: str | Path,
    crop_name: str,
    soil_moisture_level: Any,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Analyze a local plant image with Gemini multimodal input."""
    api_key = (api_key or "").strip() or Config.GEMINI_API_KEY
    if not api_key:
        return _vision_error_fallback(
            crop_name,
            soil_moisture_level,
            "Gemini API kaliti sozlanmagan.",
        )

    path = Path(image_path)
    if not path.exists() or not path.is_file():
        return _vision_error_fallback(
            crop_name,
            soil_moisture_level,
            "Yuklangan rasm fayli topilmadi.",
        )

    try:
        image_bytes = path.read_bytes()
    except OSError as exc:
        return _vision_error_fallback(
            crop_name,
            soil_moisture_level,
            f"Rasmni o‘qib bo‘lmadi: {exc}.",
        )

    if not image_bytes:
        return _vision_error_fallback(
            crop_name,
            soil_moisture_level,
            "Rasm fayli bo‘sh.",
        )

    suffix = path.suffix.lower()
    mime_type = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(suffix)

    if not mime_type:
        return _vision_error_fallback(
            crop_name,
            soil_moisture_level,
            "Qo‘llab-quvvatlanmaydigan rasm formati.",
        )

    risk = _moisture_risk(soil_moisture_level)
    prompt = f"""
Siz O‘zbekiston sharoitida ishlaydigan tajribali agronom va o‘simlik kasalliklari
bo‘yicha maslahatchisiz. Berilgan o‘simlik rasmini DIQQAT BILAN ko‘ring va faqat
rasmda ko‘rinadigan belgilar asosida xulosa qiling.

EKIN TURI: {crop_name}
ARDUINO TUPROQ NAMligi: {soil_moisture_level}%
NAMLIK SKRININGI: {risk['label']} — {risk['detail']}
EKIN KONTEKSTI: {_crop_context(crop_name)}

SIZ QUYIDAGILARNI QILISHINGIZ SHART:
1. Avval rasmdagi ko‘rinadigan belgilarni yozing: dog‘, nekroz, chirish, rang o‘zgarishi,
   deformatsiya, hasharot izi va hokazo.
2. Keyin eng ehtimoliy kasallik yoki fiziologik muammoni belgilang.
3. Agar ma’lumot yetarli bo‘lmasa, “Aniq tashxis aniqlanmadi” deb yozing.
4. Kasallik bilan fiziologik muammoni ajrating. Masalan, pomidordagi meva uchining qorayishi
   har doim zamburug‘ degani emas; uchki chirish kabi fiziologik sabablar ham ko‘rib chiqilsin.
5. Tuproq namligi kasallik sababining o‘zi sifatida ko‘rsatilmasin; faqat xavf yoki stress omili sifatida baholansin.
6. Avval kimyoviy vosita emas, sababni kamaytirish va agrotexnik choralarni ayting.
7. Mahalliy vositalar faqat quyidagi ro‘yxatdan tanlansin va faqat kasallik bilan mos bo‘lsa:
{_product_context_text()}
8. Agar fiziologik muammo bo‘lsa, fungitsidni majburan tavsiya qilmang.
9. Mahsulotning aniq dozasi, kutish muddati yoki ro‘yxatdan o‘tganligi haqida uydirmang.
10. Javob o‘zbek lotin tilida bo‘lsin.

Natijani FAQAT shu JSON sxemaga mos qaytaring:
{json.dumps(DIAGNOSIS_SCHEMA, ensure_ascii=False)}
""".strip()

    client = genai.Client(api_key=api_key)
    model_name = getattr(Config, "GEMINI_VISION_MODEL", None) or "gemini-3.8-flash"
    image_part = types.Part.from_bytes(
        data=image_bytes,
        mime_type=mime_type,
    )

    response = None
    first_error = None

    # Preferred path: schema-constrained JSON.
    try:
        response = client.models.generate_content(
            model=model_name,
            contents=[image_part, prompt],
            config=_build_gen_config(
                temperature=0.0,
                max_output_tokens=1800,
                schema=DIAGNOSIS_SCHEMA,
            ),
        )
    except Exception as exc:
        first_error = exc
        logger.warning(
            "Gemini Vision structured response failed (%s); retrying text JSON.",
            type(exc).__name__,
        )

    # Compatibility path: plain text JSON without response_schema.
    if response is None:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=[image_part, prompt + "\n\nFaqat JSON qaytaring; markdown ishlatmang."],
                config=_build_gen_config(
                    temperature=0.0,
                    max_output_tokens=1800,
                    schema=None,
                ),
            )
        except Exception as exc:
            logger.exception("Gemini Vision text-JSON retry ham muvaffaqiyatsiz tugadi")
            detail = f"{type(exc).__name__}: {exc}"
            if first_error:
                detail = f"Birinchi urinish: {type(first_error).__name__}: {first_error}; qayta urinish: {detail}"
            return _vision_error_fallback(crop_name, soil_moisture_level, f"Gemini Vision xatosi: {detail}")

    payload = _parse_json_response(response)
    if not payload:
        logger.error("Gemini Vision JSON qaytarmadi. Response=%r", getattr(response, "text", None))
        return _vision_error_fallback(
            crop_name,
            soil_moisture_level,
            "Gemini Vision javobini tuzilgan tashxisga ajratib bo‘lmadi.",
        )

    payload.setdefault("analysis_status", "success")
    payload.setdefault("error_message", "")
    payload.setdefault("disease_name", "Aniq tashxis aniqlanmadi")
    payload.setdefault("confidence", "past")
    payload.setdefault("visual_findings", [])
    payload.setdefault("differential_diagnoses", [])
    payload.setdefault("moisture_risk_level", risk["level"])
    payload.setdefault("moisture_risk_label", risk["label"])
    payload.setdefault("moisture_analysis", risk["detail"])
    payload.setdefault("disease_risk", "")
    payload["local_treatments"] = _filter_local_treatments(payload.get("local_treatments"))
    payload["practical_recommendations"] = _normalise_list(payload.get("practical_recommendations"))
    payload.setdefault("crop_advice", _crop_context(crop_name))
    payload.setdefault(
        "warning",
        "Rasm asosidagi AI tashxisi yo‘nalish beradi; yakuniy agronomik qaror joyida tekshirilsin.",
    )
    return payload


def predict_disease_risk(reading: dict[str, Any] | None = None, weather: dict[str, Any] | None = None) -> dict[str, Any]:
    reading = reading or {}
    weather = weather or {}
    humidity = reading.get("air_humidity", reading.get("humidity", weather.get("relative_humidity_2m")))
    temp = reading.get("air_temp", reading.get("temperature", weather.get("temperature_2m")))
    try:
        humidity = float(humidity)
        temp = float(temp)
    except (TypeError, ValueError):
        return {
            "risk_percent": 0,
            "title": "Ma’lumot yetarli emas",
            "recommendation": "Mikroiqlim ma’lumotlarini tekshiring.",
            "basis": "sensor/weather",
        }
    risk = 82 if humidity > 75 and 18 <= temp <= 25 else (58 if humidity > 70 and 16 <= temp <= 27 else 22)
    return {
        "risk_percent": risk,
        "title": "3-4 kunlik zamburug‘li kasallik xavfi",
        "recommendation": "Shamollatishni yaxshilang, barglarni ho‘llashdan saqlaning va o‘simliklarni belgilari bo‘yicha tekshiring. Bashorat indikativ, tashxis emas.",
        "disease": "Fitoftoroz / un shudring",
        "basis": "mikroiqlim + ob-havo",
    }