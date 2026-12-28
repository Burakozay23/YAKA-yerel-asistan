<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/yaka-logo-beyaz.png">
  <img src="mobile/assets/yaka-logo.png" alt="YAKA - Yerel Akıllı Komut Asistanı" width="360">
</picture>

**Bilgisayarını telefondan Türkçe komutlarla yönet. Yapay zekâ tamamen senin bilgisayarında çalışır.**

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Expo](https://img.shields.io/badge/Expo-SDK%2054-000020?logo=expo&logoColor=white)
![Ollama](https://img.shields.io/badge/Ollama-yerel%20LLM-black?logo=ollama&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-2.x-6E56CF)
![License](https://img.shields.io/badge/lisans-MIT-green)

</div>

YAKA (Yerel Akıllı Komut Asistanı) ile telefondan *"Şarkıyı geç"*, *"Counter-Strike 2'yi başlat"*, *"Bilgisayarı kilitle"* ya da *"20 dakika sonra çamaşırı hatırlat"* dersin (yazarak ya da konuşarak); bilgisayar yapar.

- Komutu yerel bir LLM (Ollama) anlar ve tanımlı araçlardan doğru olanı seçer (**tool calling**).
- Riskli işlemler telefondan onaylanmadan yapılmaz.
- Bulut yok, ücretli API yok. Sistem yalnızca yerel ağda çalışır.

## Özellikler

- **Medya ve ses:** oynat/duraklat, sonraki şarkı, ses düzeyi, sessize alma
- **Steam:** yüklü oyunları bulur ve uzaktan başlatır
- **Uygulamalar:** aç, kapat, zorla kapat, açık olanları listele
- **Ekran ve güç:** kilitle, bilgisayara mesaj göster, uyku, zamanlanmış kapatma
- **Web ve pano:** site aç, YouTube veya Google'da ara, telefondan panoya metin gönder
- **Sesli komut:** mikrofona dokunup konuşursun; ses bilgisayarda Whisper ile yazıya çevrilir, kontrol edip gönderirsin
- **Hızlı tuşlar:** sık kullanılan komutlar tek dokunuşla; en çok kullandıkların öne gelir
- **Notlar (MCP):** not, görev ve hatırlatıcı; hatırlatıcının zamanı gelince bilgisayarda bildirim çıkar
- **Araç seçici:** her mesajda modele sadece ilgili araçları gösterir, 8 GB VRAM'de hızlı kalır
- **Genişletilebilir:** uygulama, araç ve MCP sunucusu eklemek için YAML dosyasını düzenlemen yeterli

## Nasıl çalışır

```mermaid
flowchart LR
    P["📱 Telefon (Expo)"] -- "yerel ağ" --> API["FastAPI"]
    API --> A["Ajan"] <--> O["Ollama"]
    A --> G["Doğrulama → İzin"]
    G -- "riskli" --> ONAY["📱 Onay"]
    G --> T["Araçlar / MCP"]
```

## Gereksinimler

- Windows 10/11, NVIDIA ekran kartı (8 GB VRAM önerilir)
- Python 3.12, Node.js LTS, Git, [Ollama](https://ollama.com/download)
- Android telefonda [Expo Go](https://expo.dev/go) (SDK 54)

## Kurulum

**1. Modelleri indir**
```powershell
ollama pull qwen3:8b
ollama pull qwen3-embedding:0.6b
```

**2. Projeyi indir ve ayar dosyalarını oluştur**
```powershell
git clone https://github.com/Burakozay23/YAKA-yerel-asistan.git
cd YAKA-yerel-asistan
Get-ChildItem config\*.example.yaml | ForEach-Object { Copy-Item $_ ($_.FullName -replace '\.example','') }
Copy-Item backend\.env.example backend\.env
```

**3. Backend**
```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m scripts.set_password    # telefonda gireceğin şifre
python -m scripts.stt_hazirla     # sesli komut modelini indir (bir kere, ~1,6 GB)
python -m app
```

**4. Ağ ayarı** (Yönetici PowerShell, bir kere yapılır)

Telefon ve bilgisayar aynı Wi-Fi'da ya da telefonun hotspot'unda olmalı. Ağ profilini **Özel** yap: Ayarlar → Ağ ve İnternet → Wi-Fi → Özellikler. Sonra:
```powershell
New-NetFirewallRule -DisplayName "YAKA (8000)" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private -RemoteAddress LocalSubnet
New-NetFirewallRule -DisplayName "Expo Metro (8081)" -Direction Inbound -Protocol TCP -LocalPort 8081 -Action Allow -Profile Private -RemoteAddress LocalSubnet
```

**5. Mobil uygulama** (yeni bir pencerede)
```powershell
cd mobile
npm install
npx expo start
```
QR kodu Expo Go ile okut. Uygulama bilgisayarı kendisi bulur; sen sadece şifreni girersin.

## Yapılandırma

Ayar dosyalarının hepsi `config/` klasöründe. Değişiklikten sonra backend'i yeniden başlat.

| Dosya | İçerik |
|---|---|
| `applications.yaml` | Onaysız açılabilen uygulamalar |
| `tools.yaml` | Araçları açma/kapama, risk ve onay ayarları |
| `permissions.yaml` | Dosya araçlarının erişebileceği klasörler |
| `mcp_servers.yaml` | MCP sunucuları |
| `quick_actions.yaml` | Telefondaki hızlı tuşlar |
| `backend/.env` | Port, model, oturum süresi, sesli komut modeli (`STT_*`) |

- Kişisel kopyalar `.gitignore`'da, yani GitHub'a gitmez.
- Yollarda kullanıcı adı yerine `{home}` veya `%LOCALAPPDATA%` yazabilirsin.
- Dosya araçları varsayılan olarak kapalı; `tools.yaml` üzerinden açılır.

## Güvenlik

- Sunucu internete açılmaz. Firewall kuralı yalnızca Özel ağa ve aynı alt ağa izin verir. Ollama sadece `127.0.0.1` üzerinden erişilebilir.
- Şifre Argon2 ile hash'lenir. Giriş denemeleri sınırlıdır. Telefon token saklamaz, şifre her açılışta sorulur.
- Sesli komutun sesi bilgisayara gider, orada çevrilir; diske ve loglara yazılmaz. Metin otomatik gönderilmez.
- Model yalnızca tanımlı araçları çağırabilir; komut satırına erişimi yoktur.
- Riskli işlemler (zorla kapatma, uyku, kapatma, silme) telefondan onay ister. Onay tam parametrelere bağlıdır ve 120 saniye geçerlidir.

## Testler ve değerlendirme

```powershell
cd backend
python -m pytest                                  # birim ve entegrasyon testleri
python -m evaluation.run_eval --models qwen3:8b   # tool seçimi doğruluğu (73 Türkçe senaryo)
```

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| Telefon sunucuya ulaşamıyor | Aynı ağda mısınız? Ağ profili Özel mi? Firewall kuralı eklendi mi? Telefon tarayıcısında `http://<IP>:8000/api/health` açılıyor mu? |
| Ev Wi-Fi'ında bağlanmıyor | Modemde misafir ağı veya istemci yalıtımı açık olabilir; hotspot ile dene. |
| "Project is incompatible with this version of Expo Go" | [expo.dev/go](https://expo.dev/go) adresinden SDK 54 sürümünü kur. |
| "Model çalışmıyor" | Ollama'yı aç; `ollama list` ile modelin indiğini kontrol et. |
| Cevaplar yavaş | `ollama ps` çıktısında `100% GPU` görünmeli. Laptopu şarja tak. |
| `Activate.ps1` çalışmıyor | Komutu `.\.venv\Scripts\Activate.ps1` şeklinde yaz; izin hatasıysa `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser` |
| "Fatal error in launcher" | Proje klasörü taşınmış; sanal ortam taşınamaz. `.venv` klasörünü silip yeniden oluştur. Projeyi OneDrive ve Türkçe karakterli klasörlerin dışında tutmak önerilir. |
| Şifreyi unuttum | `python -m scripts.set_password` |
| Yeni logo veya ekranlar görünmüyor | Expo önbelleğini temizleyerek başlat: `npx expo start -c` |
| "Sesli komut hazır değil" | `python -m scripts.stt_hazirla` ile modeli indir, backend'i yeniden başlat. Durumu telefonda Ayarlar ekranında görürsün. Mikrofon tuşu hiç yoksa `.env`'de `STT_ENABLED=true` olmalı. |
| Sesli komut yavaş ya da hatalı | Bir kayıtla modelleri karşılaştır: `python -m scripts.stt_hazirla --dosya kayit.m4a --karsilastir small medium large-v3-turbo`, beğendiğini `.env`'de `STT_MODEL` yap. |

Loglar: `backend/logs/app.log`

## Lisans

[MIT](LICENSE)
