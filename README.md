# 🎁 TikTok Support Alerts

مشروع تنبيهات داعمين لـ TikTok LIVE.
أي هدية توصل → تطلع صورة الداعم بحركات متوهجة (برق + توهج + حلقات دوارة).

## التشغيل على Render

1. أنشئ مستودعاً جديداً باسم `tiktok-support-alerts`.
2. ارفع كل الملفات أعلاه.
3. Render → **New → Web Service** → اختر المستودع.
4. الإعدادات (تلقائية لو استخدمت render.yaml):
   - Build: `pip install -r requirements.txt`
   - Start: `python server.py`
5. Environment Variables:
   - `TIKTOK_USERNAME` = اسم حسابك (بدون @)
   - `SIGN_API_KEY` = مفتاح EulerStream (مجاني من eulerstream.com)
   - `MIN_DIAMONDS` = 1 (أو 500 لو بدك فقط الهدايا الكبيرة)
6. Deploy.

## الروابط

- **الصفحة الرئيسية (تحكم + معاينة):** `https://اسم-مشروعك.onrender.com/`
- **وضع OBS (شفاف، بدون أزرار):** `https://اسم-مشروعك.onrender.com/overlay`

## الاستخدام في OBS / TikTok LIVE Studio

1. أضف **Browser Source**.
2. الرابط: `https://اسم-مشروعك.onrender.com/overlay`
3. المقاس: `1080 × 1920` (بث عمودي)
4. الخلفية شفافة بين التنبيهات → تشوف الكاميرا/اللعبة.

## للتجربة

- من الصفحة الرئيسية: زر **🧪 تجربة تنبيه**.
- أو رابط: `https://اسم-مشروعك.onrender.com/?test=1`
- أو API: `https://اسم-مشروعك.onrender.com/api/test?user=أحمد&gift=Galaxy&diamonds=500`

## ملاحظات

- الحد الأدنى لعدد الدايموندات لظهور التنبيه: `MIN_DIAMONDS` (افتراضي 1 = أي هدية).
- إذا ما في صورة داعم، يظهر حرف من اسمه على خلفية متدرجة.
- صوت التنبيه مُصنَّع بالكود (بدون ملفات صوتية).
