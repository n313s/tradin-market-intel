# إعداد النطاقات — Tradin Finance v2.4

## حالة GitHub Pages

- تم حفظ النطاق المخصص `7arb.vip` في إعدادات GitHub Pages.
- مصدر النشر مضبوط على **GitHub Actions**.
- أُعيد إنشاء workflow `.github/workflows/deploy-site.yml` ويقوم برفع مجلد `site/` مباشرةً، مع تشغيل يدوي عبر `workflow_dispatch` وتشغيل تلقائي عند تحديث ملفات الموقع.
- نجح تشغيل النشر اليدوي رقم 6، كما نجح بناء ملفات الموقع ورفع artifact.
- رغم نجاح workflow، فحص المتصفح الأخير أعاد `ERR_EMPTY_RESPONSE` على الصفحة الرئيسية وصفحات `/terms` و`/privacy` و`/disclaimer`. لذلك لم يُثبت أن النطاق أصبح متاحاً للزوار بعد.
- لم يتم التحقق من إصدار شهادة HTTPS بعد؛ يلزم نجاح DNS check في GitHub Pages.

## سجلات DNS المطلوبة لـ 7arb.vip

النطاق الجذري `7arb.vip` هو apex domain. لدى مزود DNS أضف سجلات A التالية للاسم `@`:

| النوع | الاسم | القيمة |
|---|---|---|
| A | @ | 185.199.108.153 |
| A | @ | 185.199.109.153 |
| A | @ | 185.199.110.153 |
| A | @ | 185.199.111.153 |

يمكن إضافة سجلات AAAA الرسمية لـ GitHub Pages لدعم IPv6:

- `2606:50c0:8000::153`
- `2606:50c0:8001::153`
- `2606:50c0:8002::153`
- `2606:50c0:8003::153`

احذف سجلات A أو AAAA أو CNAME المتعارضة التي تشير إلى استضافة قديمة أو صفحة parking، ولا تستخدم wildcard. لا تضف CNAME إلى النطاق الجذري إذا كان مزود DNS لا يدعم ALIAS/ANAME؛ استخدم سجلات A أعلاه. بعد تصحيح السجلات، انتظر الانتشار ثم افتح Settings → Pages حتى ينجح DNS check، وبعدها فعّل Enforce HTTPS. قد يستغرق انتشار DNS حتى 24 ساعة حسب TTL ومزود DNS.

**لم تُعدّل سجلات DNS** لأن اتصال حساب مزود النطاق غير متاح في هذه الجلسة. هذه خطوة مالك النطاق.

## نطاق التطبيق app.7arb.vip

تطبيق Streamlit Community Cloud لا يقبل ربط نطاق مخصص مباشرةً؛ كل تطبيق فيه يعمل على نطاق فرعي من `streamlit.app` ويمكن اختيار اسم ذلك النطاق الفرعي فقط. لذلك لا يمكن اعتماد `app.7arb.vip` مع الاستضافة الحالية. يلزم نقل التطبيق إلى مضيف يدعم custom domains، ثم اختبار WebSocket والجلسات وSupabase Auth قبل تحويل DNS.

## نطاق الحالة status.7arb.vip

لم يُنشأ endpoint مستقل للحالة بعد. لا تضف DNS لهذا النطاق قبل نشر خدمة status حقيقية مرتبطة بفحوص مصادر البيانات.

## المراجع

- GitHub Pages custom domains: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site
- GitHub Pages HTTPS troubleshooting: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/troubleshooting-custom-domains-and-github-pages
- Streamlit App URL: https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings
- Streamlit Community Cloud deployment: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
