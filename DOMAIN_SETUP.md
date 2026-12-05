# إعداد النطاقات — Tradin Finance v2.4

## حالة GitHub Pages

- تم تفعيل GitHub Pages على الفرع main ومجلد النشر /docs.
- تم حفظ النطاق المخصص 7arb.vip في إعدادات Pages.
- مجلد /site غير متاح في قائمة مجلدات النشر لدى GitHub Pages في هذا المستودع؛ لذلك نُسخت صفحة الهبوط والصفحات القانونية إلى /docs، وهو مجلد النشر المعتمد.
- GitHub يعرض DNS check unsuccessful، لذلك HTTPS enforcement غير متاح حتى تصحيح DNS.
- فحص المتصفح للنطاق وصفحات /terms و/privacy و/disclaimer أعاد ERR_EMPTY_RESPONSE؛ لم يتم تأكيد عرض الموقع على النطاق بعد.

## سجلات DNS المطلوبة

النطاق الجذري 7arb.vip يحتاج سجلات A، وليس CNAME على apex. لدى مزود DNS أضف السجلات التالية للاسم @:
- 185.199.108.153
- 185.199.109.153
- 185.199.110.153
- 185.199.111.153

احذف أو صحح سجلات A/AAAA/CNAME القديمة المتعارضة. لا تستخدم wildcard. احتفظ بسجل CNAME الخاص بـ GitHub Pages الذي يحتوي 7arb.vip في مجلد /docs. بعد انتشار DNS، افتح Settings → Pages وانتظر نجاح DNS check ثم فعّل Enforce HTTPS.

لا يوجد اتصال بحساب مزود النطاق أو لوحة DNS، لذلك لم أستطع إضافة السجلات نيابةً عنك. هذه هي الخطوة الخارجية الوحيدة المطلوبة لنشر 7arb.vip فعلياً. قد يستغرق انتشار DNS حتى 24 ساعة وفق مزود النطاق وTTL.

## نطاق التطبيق

app.7arb.vip لا يمكن ربطه مباشرةً بتطبيق Streamlit Community Cloud؛ كل تطبيق Community Cloud يستخدم نطاقاً فرعياً من streamlit.app. يلزم نقل التطبيق إلى مضيف يدعم custom domains قبل اعتماد هذا العنوان. لا تستخدم reverse proxy غير مختبر لأن التطبيق يعتمد WebSocket وجلسات Streamlit وSupabase Auth.

status.7arb.vip لم يُنشأ له endpoint مستقل بعد؛ لا توجّه DNS إليه قبل نشر خدمة حالة حقيقية.

## المراجع

- Streamlit App URL: https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings
- Streamlit Community Cloud deployment: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- GitHub Pages custom domains: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-your-custom-domain-for-your-github-pages-site