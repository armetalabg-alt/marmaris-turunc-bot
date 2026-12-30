# Marmaris & Turunç 7/24 Takip Botu

iPhone'da kilit ekranına anlık bildirim düşüren, tamamen ücretsiz ve bulutta (GitHub Actions) çalışan **Marmaris & Turunç** takip botu.

## Neleri Takip Eder?
- **🟠 Turunç'a özel haberler** (yüksek öncelik)
- **⚡ Kesinti / uyarılar** (elektrik, su, MUSKİ, ADM Elektrik, fırtına, yangın, meteoroloji)
- **🏛 Marmaris Belediyesi** haber ve duyuruları
- **🎉 Etkinlikler** (festival, konser, tiyatro, yılbaşı, spor)
- **🌦 Turunç Hava Durumu** (Open-Meteo): Her sabah 08.00–09.00 arası günlük özet + kuvvetli yağış/fırtına/rüzgar uyarısı
- **🔗 Hızlı Erişim Linkleri**: Belediye, Nöbetçi Eczane, MUTTAŞ 10-15 Turunç Saatleri, MGM

## iPhone'dan 2 Dakikada Kurulum (Tek Seferlik)

### 1. Telegram Botunu Oluşturun
1. Telegram'da **`@BotFather`** aratıp sohbeti açın.
2. `/newbot` yazın.
3. Botunuza bir isim (örn. `Marmaris Turunç Takip`) ve `bot` ile biten bir kullanıcı adı (örn. `turunc_takip_bot`) verin.
4. Size verilen **HTTP API Token** değerini kopyalayın. *(Bunu kimseyle paylaşmayın.)*
5. Yeni botunuzun kullanıcı adına tıklayıp **`Start`** (`/start`) butonuna basın ve içine rastgele `"merhaba"` yazın.

### 2. Chat ID'nizi Öğrenin
Telegram'da **`@userinfobot`** aratıp `/start` yazın; size sayısal **Id** numaranızı (örn. `123456789`) verecek.

*(Alternatif: Tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` açıp `"chat":{"id":...}` değerini görebilirsiniz.)*

### 3. GitHub Secrets Ekleyin
Bu repoda:
**Settings → Secrets and variables → Actions → New repository secret**
Aşağıdaki **2 secret'ı** ekleyin:
- Name: `TELEGRAM_BOT_TOKEN` → Secret: BotFather'dan aldığınız token
- Name: `TELEGRAM_CHAT_ID` → Secret: sayısal Chat ID'niz

### 4. İlk Testi Çalıştırın
**Actions → Marmaris & Turunç 7/24 Takip → Run workflow** butonuna basın. Birkaç saniye içinde iPhone'unuza hoş geldin mesajı, Turunç hava durumu ve son haberler gelecek!

Bundan sonra bot **her saat başını 17 geçe** otomatik çalışır; yalnızca yeni haber/duyuru veya hava uyarısı çıktığında bildirim atar. Her sabah 08.00–09.00 arası da günlük özet gönderir.
