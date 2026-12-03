# التنصيب والتشغيل

> للتشغيل الفعلي بالمستشفى بالطريقة الجاهزة شوف [hospital-setup.md](hospital-setup.md). هذا الملف للبناء اليدوي والسحابة.

شفاء يعمل بطريقتين من نفس الكود: داخل المستشفى على سيرفر محلي، أو على السحابة. في الحالتين نستخدم صورة Docker واحدة.

> للتجربة السريعة على حاسبة وحدة شوف [try-it.md](try-it.md). GitHub يبني الصورة الجاهزة `ghcr.io/bashar88-aa/shifaerp:latest` تلقائياً مع كل تحديث على main.

## 1. بناء الصورة

```bash
export GITHUB_TOKEN=...      # فقط ما دام مستودع Shifaerp خاصاً
./docker/build.sh shifa:latest
```

السكربت يستخدم ملف `images/layered/Containerfile` من [frappe_docker](https://github.com/frappe/frappe_docker)، ويضم التطبيقات المذكورة في `docker/apps.json`: ERPNext و HRMS و Marley Health و شفاء، كلها على الإصدار 16.

## 2. التشغيل

1. انسخ `pwd.yml` من frappe_docker.
2. استبدل كل `frappe/erpnext:<version>` بـ `shifa:latest`.
3. في خدمة `create-site` غيّر أمر `bench new-site` ليصبح:

```bash
bench new-site --mariadb-user-host-login-scope='%' --admin-password=<كلمة سر قوية> \
  --db-root-username=root --db-root-password=<كلمة سر قاعدة البيانات> \
  --install-app erpnext --install-app hrms --install-app healthcare --install-app shifa \
  --set-default frontend
```

4. `docker compose -f pwd.yml up -d` ثم افتح المتصفح على المنفذ 8080.

## 3. داخل المستشفى (بدون إنترنت)

- السيرفر يعمل على شبكة المستشفى الداخلية فقط، ولا يحتاج إنترنت بعد التنصيب.
- النسخ الاحتياطي: `bench --site <site> backup --with-files` يومياً عبر cron، وتُنسخ الملفات إلى قرص خارجي، وإلى السحابة عند توفر الإنترنت.

## 4. السحابة

- سيرفر واحد يخدم عدة مستشفيات صغيرة، كل مستشفى بموقع (site) وقاعدة بيانات منفصلة: `bench new-site hospital-name.example.com ...`.

## 5. بعد التنصيب

افتح **إعدادات شفاء** وأدخل سعر صرف الدولار لليوم. يُسجَّل السعر تلقائياً في الاتجاهين ويُستخدم في الفواتير والدفعات.
