<p align="center"><img src="flipzy_logo.png" height="72" alt="Flipzy"></p>

# Flipzy

แปลงไฟล์บน Windows แบบลากแล้วปล่อย: ลากไฟล์ แตะปุ่ม Shift แล้ววงล้อจะขึ้นมา ปล่อยไฟล์ลงช่องที่ต้องการเพื่อแปลงนามสกุล ใช้เครื่องมือรูปภาพ หรือจัดการไฟล์ ทุกอย่างทำในเครื่องคุณเอง ไม่ส่งไฟล์ขึ้นเน็ต

## ดาวน์โหลดและติดตั้ง

1. ดาวน์โหลด **[Flipzy-Setup.exe](dist/Flipzy-Setup.exe)** (กดปุ่มดาวน์โหลด ⤓ มุมขวาบนของหน้าไฟล์)
2. ดับเบิลคลิกไฟล์ แล้วกด **ติดตั้ง** (ไม่ต้องใช้สิทธิ์ผู้ดูแลระบบ)
3. ถ้า Windows SmartScreen เตือน ให้กด **More info → Run anyway** (ไฟล์ไม่มีลายเซ็นดิจิทัล)

### สิ่งที่เครื่องต้องมี

- Windows 10/11
- [Python 3](https://www.python.org/downloads/windows/) (ติ๊ก "Add python.exe to PATH" ตอนติดตั้ง)
- อินเทอร์เน็ตตอนติดตั้งครั้งแรก เพื่อลงไลบรารีที่ต้องใช้
- แนะนำ [ffmpeg](https://www.gyan.dev/ffmpeg/builds/) สำหรับแปลงเสียง/วิดีโอ: `winget install Gyan.FFmpeg`

## ถอนการติดตั้ง

ได้ 3 ทาง: ปุ่มถอนการติดตั้งในหน้าตั้งค่าของ Flipzy, Windows Settings → Installed apps → Flipzy หรือ Start Menu → "ถอนการติดตั้ง Flipzy"

## สร้างไฟล์ติดตั้งเอง

```powershell
python build-installer.py
```

ใช้ตัวคอมไพล์ C# ที่มากับ Windows (.NET Framework 4) ได้ไฟล์ที่ `dist/Flipzy-Setup.exe`
