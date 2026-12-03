# شفاء (Shifa)

نظام مفتوح المصدر لإدارة المستشفيات الأهلية في العراق: المرضى والعيادات والرقود والمختبر والصيدلية، مع المحاسبة والمخازن والرواتب، في برنامج واحد عربي بالكامل يعمل بالدينار والدولار.

Open-source hospital ERP for Iraq, built as a Frappe app on top of
[ERPNext](https://github.com/frappe/erpnext), [HRMS](https://github.com/frappe/hrms)
and [Marley Health](https://github.com/earthians/marley). Targets Frappe/ERPNext **version 16**.

## ما الموجود الآن (المرحلة الأولى)

- تطبيق Frappe اسمه `shifa` يُنصَّب فوق ERPNext و HRMS و Marley Health.
- عند التنصيب: تفعيل الدينار العراقي (العملة الأساسية) والدولار، واللغة العربية، والمنطقة الزمنية Asia/Baghdad، والبلد العراق. وتُعاد هذه الإعدادات بعد معالج الإعداد في ERPNext.
- شاشة **إعدادات شفاء**: يُدخل المحاسب سعر صرف الدولار مرة واحدة يومياً، فيُسجَّل تلقائياً في الاتجاهين ويُستخدم في كل الفواتير والدفعات.
- ترجمة عربية لكل نصوص التطبيق.
- سكربت لبناء صورة Docker واحدة تضم كل التطبيقات، تصلح للتنصيب داخل المستشفى أو على السحابة.

## المرحلة الثانية: العيادات الخارجية

- حقول عراقية في ملف المريض: رقم البطاقة الوطنية (12 رقماً، يقبل الأرقام العربية، ويمنع تكرار المريض)، اسم الأم، المحافظة، القضاء.
- إعداد جاهز بعد معالج الإعداد: مادة «كشفية طبيب» و«رسوم فتح ملف»، ونوعا موعد «كشف جديد» و«مراجعة».
- تعريب شاشات المريض والموعد والكشف والطبيب والعلامات الحيوية (Marley Health غير معرّب أصلاً).
- تقرير **سجل المراجعين اليومي**: مواعيد اليوم حسب الطبيب أو القسم، وعدد من حضر ومن لم يحضر، وإجمالي المقبوض حسب طريقة الدفع لإغلاق صندوق الاستقبال.

## المرحلة الثالثة: المختبر والصيدلية

- تفعيل الوجبات (Batches) وتواريخ الصلاحية في المخازن، وصرف الأقرب انتهاءً أولاً (FEFO).
- تقرير **الأدوية القريبة من انتهاء الصلاحية**: الوجبات المنتهية أو التي تنتهي خلال مدة تختارها، حسب المخزن، مع تمييز العاجل.
- **نتيجة التحليل (شفاء)**: طباعة نتيجة المختبر بالعربي مع الإنجليزية، فيها رقم البطاقة الوطنية وتوقيع فني المختبر، وهي الطباعة الافتراضية للتحاليل.
- تعريب شاشات المختبر والعينات والأدوية والوصفات.

## التنصيب للتطوير (bench)

```bash
bench init --frappe-branch version-16 frappe-bench && cd frappe-bench
bench get-app --branch version-16 erpnext
bench get-app --branch version-16 hrms
bench get-app --branch version-16 https://github.com/earthians/marley
bench get-app https://github.com/BASHAR88-Aa/Shifaerp
bench new-site hospital.local
bench --site hospital.local install-app erpnext hrms healthcare shifa
```

تشغيل الاختبارات:

```bash
bench --site hospital.local set-config allow_tests true
bench --site hospital.local run-tests --app shifa
```

## التنصيب بـ Docker (المستشفى أو السحابة)

```bash
export GITHUB_TOKEN=...        # فقط ما دام المستودع خاصاً
./docker/build.sh shifa:latest
```

ثم شغّل الصورة بملف `pwd.yml` من [frappe_docker](https://github.com/frappe/frappe_docker) بعد استبدال `frappe/erpnext:<version>` بـ `shifa:latest`، وأضف `--install-app hrms --install-app healthcare --install-app shifa` إلى أمر `bench new-site`. التفاصيل في [docs/deployment.md](docs/deployment.md).

## الرخصة

GPL-3.0-or-later، مثل ERPNext و Marley Health. اسم «شفاء» وشعاره ليسا جزءاً من الرخصة.
