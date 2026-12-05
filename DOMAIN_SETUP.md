# إعداد النطاقات — Tradin Finance v2.4

## الحالة التقنية الحالية

- `7arb.vip`: أُنشئت صفحة هبوط ثابتة في `site/`، مع صفحات الشروط والخصوصية وإخلاء المسؤولية.
- `app.7arb.vip`: لا يمكن توصيله مباشرةً بتطبيق Streamlit Community Cloud الحالي. وثائق Streamlit تنص على أن كل تطبيق Community Cloud يعمل على نطاق فرعي من `streamlit.app`، ويمكن تغيير اسم ذلك النطاق الفرعي فقط. يلزم نقل التطبيق إلى استضافة تدعم النطاقات المخصصة أو وضع بنية Proxy مدروسة ومختبرة؛ لا نستخدم Proxy غير مختبر لتطبيق يعتمد WebSocket.
- `status.7arb.vip`: لم يُنشأ endpoint للحالة بعد. لا توجّه DNS إليه قبل نشر خدمة status حقيقية مرتبطة بحالة المصادر.

## نشر صفحة 7arb.vip

1. من GitHub افتح Settings → Pages للمستودع `n313s/tradin-market-intel`.
2. اختر GitHub Actions كمصدر النشر.
3. سيقوم workflow `.github/workflows/deploy-site.yml بنشر مجلد `site/` تلقائياً بعد تفعيل Pages.
4. في Custom domain أدخل `7arb.vip` واحفظ الإعداد. أضف TXT للتحقق من ملكية النطاق أولاً إذا طلب GitHub ذلك.
5. لدى مزود DNS أضف سجلات A التالية للاسم `@`:
   - `185.199.108.153`
   - `185.199.109.153`
   - `185.199.110.153`
   - `185.199.111.153`
6. بعد انتشار DNS، فعّل Enforce HTTPS من GitHub Pages. قد يستغرق إصدار الشهادة وانتشار DNS وقتاً.

## نطاق التطبيق

Community Cloud لا يدعم ربط `app.7arb.vip` مباشرةً كتخصيص لنطاق التطبيق؛ تخصيص App URL فيه يختار اسماً ضمن `*.streamlit.app`. لا تضف CNAME تخمينياً إلى سجل DNS. للوصول إلى النطاق المطلوب يجب أولاً اختيار مضيف يدعم custom domains، ثم اختبار WebSocket وملفات الجلسة وSupabase Auth وقيود البيانات قبل نقل التطبيق.

## مراجع الإعداد

- Streamlit: App URL and custom subdomain: https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings
- Streamlit: Community Cloud deployment URL: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- GitHub Pages custom domains: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site

لا تعتبر أي نطاق منشوراً قبل نجاح اختبار HTTPS من المتصفح.
