**[Download looksgood.exe for Windows x64](https://github.com/mohammadabulebda00/looksgood/releases/download/v0.3.0/looksgood.exe)** · [SHA-256](https://github.com/mohammadabulebda00/looksgood/releases/download/v0.3.0/SHA256SUMS.txt)

Close any running copy, then replace the old EXE. No Python installation is needed. This build is unsigned.

## What's new

Custom request headers now stay on the original site. Link checks include phone, tablet and desktop layouts. Use `--history` to track visual changes and `--pdf` for a printable report.

Install Chrome or Edge before opening the app. If you previously used a sensitive header on pages with external links, consider rotating that credential. Keep reports private when checking protected pages.

## ما الجديد

أصبحت الترويسات المخصّصة محصورة في الموقع الأصلي. يشمل فحص الروابط الآن تخطيطات الهاتف والجهاز اللوحي والحاسوب. استخدم `--history` لمقارنة اللقطات و`--pdf` لحفظ تقرير للطباعة.

يحتاج التطبيق إلى Chrome أو Edge. إذا سبق أن استخدمت رمز دخول مع صفحات تحتوي روابط خارجية، ففكّر في استبداله احترازيًا.

**التثبيت** أغلق النسخة السابقة ثم استبدل الملف التنفيذي. لا تحتاج إلى تثبيت Python. الملف غير موقّع رقميًا.

## Verification

Tested on Windows using the packaged executable. Local browser UI, phone and desktop screenshots, broken link detection, PDF and JSON export.

Compare this PowerShell result with `SHA256SUMS.txt` before running the file.

```powershell
Get-FileHash .\looksgood.exe -Algorithm SHA256
```

[Source changes](https://github.com/mohammadabulebda00/looksgood/compare/v0.2.0...v0.3.0)

[Code signing policy](https://github.com/mohammadabulebda00/looksgood/blob/main/CODE_SIGNING.md) · [Privacy policy](https://github.com/mohammadabulebda00/looksgood/blob/main/PRIVACY.md)
