# O‘simlik tashxisi

AgroAIoT `/diagnose` orqali o‘simlik rasmini Gemini multimodal modeliga yuboradi va Arduino tuproq namligini tahlilga qo‘shadi.

## Oqim

1. Foydalanuvchi ekin nomi, ixtiyoriy ekish sanasi va rasmni yuboradi.
2. Rasm UUID bilan `static/uploads/diagnoses/` ichida saqlanadi.
3. Joriy tuproq namligi `get_current_reading()` orqali olinadi.
4. `analyze_plant_image()` rasm + ekin + namlikni Gemini Vision modeliga yuboradi.
5. Natija `PlantDiagnosis` jadvaliga saqlanadi.
6. `/diagnoses` sahifasi tarixni ko‘rsatadi.

## Sozlash

`.env` faylida:

```env
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
GEMINI_VISION_MODEL=gemini-2.5-flash
```

`GEMINI_VISION_MODEL` multimodal input qabul qiladigan modelga o‘rnatilishi kerak.

## Xavfsizlik

- 8 MB request limiti mavjud.
- Faqat PNG/JPG/JPEG/WEBP kengaytmalari qabul qilinadi.
- Fayl kengaytmasidan tashqari JPEG/PNG/WEBP signature tekshiriladi.
- Asl fayl nomi diskka yozilmaydi; UUID bilan yangi nom beriladi.
- API kalit kodga yozilmaydi.
- Kimyoviy vositalar bo‘yicha AI chiqishi faqat ma’lumot va yo‘nalish sifatida ko‘rsatiladi; ekin yorlig‘i, mahalliy ruxsat, doza va kutish muddatini tekshirish shart.
