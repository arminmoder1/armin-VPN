# armin-vpn

<p align="center">
  <img src="assets/armin_vpn.png" alt="armin-vpn" width="96" />
</p>

**armin-vpn** یک فیلترشکن رایگان، سبک و متن‌باز (Open-Source) برای **ویندوز، لینوکس و اندروید** است که با رابط کاربری دارک مدرن و دوزبانه (**فارسی / انگلیسی**) کار می‌کند.

---

## ویژگی‌ها (Features)

- **سه پلتفرم (Windows • Linux • Android)**:
  - **ویندوز**: فایل نصبی استاندارد (`armin-vpn-windows-x64-setup.exe`) + نسخه پرتابل + حالت **System Proxy** و **Full TUN (`sing-box`)**.
  - **لینوکس**: پشتیبانی از پروکسی سیستم در GNOME (`gsettings`) و KDE (`kwriteconfig5`) + حالت **Full TUN (`sing-box`)**.
  - **اندروید**: اپلیکیشن نیتیو (`armin-vpn-android.apk`) با `VpnService`، پینگ سرورها و اکانت تصادفی خودکار.
- **اکانت تصادفی خودکار (بدون اطلاعات ثابت در سورس‌کد)**:
  - در اولین اجرا یا هنگام اتمام اشتراک، به‌صورت خودکار یک اکانت تصادفی (`<random>@gmail.com` / `<random>`) می‌سازد.
- **رابط کاربری مدرن و دوزبانه (FA / EN)**:
  - تغییر آنی زبان فارسی/انگلیسی، دکمه **Fastest**، تست پینگ همه سرورها و **System Tray**.

---

## اجرا از سورس

### Windows
```bat
download_singbox.bat
run.bat
```
> برای حالت **Full TUN** در ویندوز، برنامه را با **Run as Administrator** اجرا کنید.

### Linux
```bash
bash download_singbox.sh
pip install -r requirements.txt
python3 app.py
```
> برای حالت **Full TUN** در لینوکس، برنامه را با `sudo python3 app.py` اجرا کنید.

### Android
پروژه اندروید در پوشه `android/` قرار دارد و با Android Studio یا `gradle assembleDebug` قابل بیلد است.

---

## بیلد و ریلیز خودکار گیت‌هاب (GitHub Actions)

با پوش کردن کد روی گیت‌هاب یا زدن تگ نسخه:
```bash
git tag v2.0.0
git push --tags
```
ورک‌فلو [release.yml](.github/workflows/release.yml) به‌صورت خودکار ۴ فایل زیر را می‌سازد و در **Releases** منتشر می‌کند:
1. `armin-vpn-windows-x64-setup.exe` (نصاب ویندوز با Inno Setup)
2. `armin-vpn-windows-x64.exe` (نسخه پرتابل ویندوز)
3. `armin-vpn-linux-x64.tar.gz` (نسخه لینوکس)
4. `armin-vpn-android.apk` (نسخه اندروید)

---

## اجرای تست‌ها
```bash
python -m unittest discover -s tests -v
```

## مجوز (License)
منتشر شده تحت مجوز [MIT](LICENSE).
