# إعداد النطاقات — Tradin Finance v2.4

## حالة الإعداد

- 7arb.vip: أُنشئت صفحة الهبوط وصفحات الشروط والخصوصية وإخلاء المسؤولية في site/. تم حفظ 7arb.vip كـ Custom Domain في GitHub Pages.
- مصدر نشر GitHub Pages كان main /docs في أول حفظ؛ جارٍ تصحيحه إلى main /site لأن هذا هو مجلد الموقع الصحيح. لا تعتبر الصفحة منشورة نهائياً حتى يظهر إعداد النشر الصحيح ويُنجح اختبار HTTPS.
- فحص المتصفح للنطاق أظهر Upstream Error وERR_EMPTY_RESPONSE؛ أي أن محتوى الموقع لم يكن متاحاً وقت الفحص.
- app.7arb.vip: لا يمكن توصيله مباشرةً بتطبيق Streamlit Community Cloud. وثائق Streamlit توضح أن تطبيقات Community Cloud تستخدم نطاقاً فرعياً من streamlit.app ويمكن تغيير اسم هذا النطاق فقط. يلزم مضيف يدعم النطاق المخصص قبل استخدام app.7arb.vip.
- status.7arb.vip: لا يوجد endpoint للحالة حتى الآن. لا تنشئ سجل DNS له قبل نشر خدمة status حقيقية.

## إعداد GitHub Pages

1. من GitHub افتح Settings → Pages للمستودع n313s/tradin-market-intel.
2. اختر Deploy from a branch.
3. اختر الفرع main والمجلد /site ثم Save.
4. تأكد أن Custom domain هو 7arb.vip. ملف site/CNAME يحتوي الاسم نفسه.
5. لا تضع CNAME على النطاق الجذري 7arb.vip. لدى مزود DNS أضف سجلات A للاسم @ إلى عناوين GitHub Pages التالية:
   - 185.199.108.153
   - 185.199.109.153
   - 185.199.110.153
   - 185.199.111.153
6. احذف سجلات A أو AAAA أو CNAME القديمة المتعارضة مع هذه الوجهة. لا تضف wildcard.
7. بعد انتشار DNS والتحقق من النطاق، فعّل Enforce HTTPS من GitHub Pages.

تغيير DNS يجب أن يتم لدى مزود النطاق، ولا أملك حالياً اتصالاً بحساب تسجيل النطاق لتنفيذه نيابةً عنك. لا أستطيع إعلان نجاح النشر قبل فتح https://7arb.vip و/terms و/privacy و/disclaimer دون أخطاء.

## نطاق التطبيق

Community Cloud لا يدعم app.7arb.vip كتخصيص مباشر. عنوان التطبيق الحالي يبقى على *.streamlit.app إلى أن يُنقل إلى مضيف يدعم custom domains. لا تستخدم CNAME تخمينياً أو reverse proxy غير مختبر؛ التطبيق يعتمد WebSocket وجلسات Streamlit وSupabase Auth.

## مراجع الإعداد

- Streamlit App URL: https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings
- Streamlit Community Cloud deployment: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- GitHub Pages custom domains: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site

لا تعتبر أي نطاق منشوراً قبل نجاح اختبار HTTPS من المتصفح.