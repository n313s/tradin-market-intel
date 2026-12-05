# إعداد النطاقات — Tradin Finance v2.4

## الحالة التقنية

- تم حفظ 7arb.vip كـ Custom Domain في GitHub Pages.
- توجد نسخة كاملة من صفحة الهبوط وصفحات الشروط والخصوصية وإخلاء المسؤولية في كل من docs/ وsite/، بحيث يبقى المحتوى متاحاً سواء كان مصدر النشر main/docs أو main/site.
- آخر إعداد مؤكد من واجهة GitHub كان Deploy from a branch على main/docs. توجد محاولة لتغيير المجلد إلى /site؛ لا يُعد ذلك مؤكداً حتى تظهر قيمة المجلد في إعدادات Pages بعد الحفظ.
- فحص المتصفح للنطاق أظهر Upstream Error وERR_EMPTY_RESPONSE؛ لا يوجد حتى الآن تأكيد بصري بأن محتوى Tradin أصبح منشوراً على النطاق.
- app.7arb.vip: لا يمكن توصيله مباشرةً بتطبيق Streamlit Community Cloud؛ كل تطبيق Community Cloud يستخدم نطاقاً فرعياً من streamlit.app. يلزم مضيف يدعم custom domains.
- status.7arb.vip: لا يوجد endpoint مستقل للحالة حتى الآن.

## DNS المطلوب للنطاق الجذري 7arb.vip

لا تستخدم CNAME على apex/root domain. لدى مزود DNS أضف سجلات A للاسم @ إلى:
- 185.199.108.153
- 185.199.109.153
- 185.199.110.153
- 185.199.111.153

احذف سجلات A أو AAAA أو CNAME القديمة المتعارضة، ولا تستخدم wildcard. احتفظ بملف CNAME الذي يحتوي 7arb.vip في مجلد النشر. بعد انتشار DNS والتحقق من النطاق، فعّل Enforce HTTPS من GitHub Pages.

تغيير DNS يجب أن يتم لدى مزود النطاق، ولا يوجد اتصال حالياً بحساب مسجل النطاق لتنفيذه. لا تعتبر الموقع منشوراً نهائياً حتى تفتح https://7arb.vip وصفحات /terms و/privacy و/disclaimer دون أخطاء.

## نطاق التطبيق

Community Cloud لا يدعم app.7arb.vip كتخصيص مباشر. عنوان التطبيق يبقى على *.streamlit.app إلى أن يُنقل إلى مضيف يدعم custom domains. لا تستخدم reverse proxy غير مختبر لأن التطبيق يعتمد WebSocket وجلسات Streamlit وSupabase Auth.

## المراجع

- Streamlit App URL: https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app/app-settings
- Streamlit Community Cloud deployment: https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy
- GitHub Pages custom domains: https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site