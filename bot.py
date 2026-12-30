#!/usr/bin/env python3
"""
Marmaris & Turunç 7/24 Takip Botu (Telegram + GitHub Actions)

Sıfır dış bağımlılık (yalnızca Python standart kütüphanesi).
Takip edilen kaynaklar:
- Open-Meteo (Turunç anlık ve 3 günlük hava durumu + yağış/fırtına uyarıları)
- Google News RSS (Turunç & Marmaris / belediye / etkinlik / kesinti / son dakika)
- Marmaris Yeni Sayfa RSS
- Muğla Postası RSS (Marmaris/Turunç filtreli)
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Istanbul")
STATE_PATH = Path(__file__).parent / "state.json"

# Turunç (Marmaris / Muğla) koordinatları
TURUNC_LAT = 36.7745
TURUNC_LON = 28.2456

USER_AGENT = (
    "Mozilla/5.0 (compatible; MarmarisTuruncBot/1.0; "
    "+https://github.com/armetalabg-alt/marmaris-turunc-bot)"
)
SSL_CTX = ssl.create_default_context()

MAX_SEEN_IDS = 450
MAX_TELEGRAM_LEN = 3900
MAX_ITEMS_PER_RUN = 12
DIGEST_HOURS = (8, 9)  # 08:00–09:59 (Europe/Istanbul) penceresinde günde 1 kez

QUICK_LINKS = (
    '🔗 <b>Hızlı Erişim:</b> '
    '<a href="https://www.marmaris.bel.tr/">Belediye</a> • '
    '<a href="https://www.muglaeczaciodasi.org.tr/nobetci-eczaneler">Nöbetçi Eczane</a> • '
    '<a href="https://ulasim.muttas.com.tr/hat/10-15-marmaris-turunc-56">MUTTAŞ 10-15</a> • '
    '<a href="https://www.mgm.gov.tr/tahmin/il-ve-ilceler.aspx?il=Mu%C4%9Fla&amp;ilce=Marmaris">MGM</a>'
)

WMO_DESC = {
    0: "☀️ Açık",
    1: "🌤 Az bulutlu",
    2: "⛅ Parçalı bulutlu",
    3: "☁️ Çok bulutlu",
    45: "🌫 Sisli",
    48: "🌫 Kırağılı sis",
    51: "🌦 Hafif çisenti",
    53: "🌦 Çisenti",
    55: "🌧 Yoğun çisenti",
    56: "🌧 Soğuk çisenti",
    57: "🌧 Yoğun soğuk çisenti",
    61: "🌦 Hafif yağmur",
    63: "🌧 Yağmurlu",
    65: "🌧 Şiddetli yağmur",
    66: "🌧 Dondurucu yağmur",
    67: "🌧 Şiddetli dondurucu yağmur",
    71: "🌨 Hafif kar",
    73: "🌨 Karlı",
    75: "🌨 Yoğun kar",
    80: "🌦 Hafif sağanak",
    81: "🌧 Sağanak yağış",
    82: "⛈ Şiddetli sağanak",
    95: "⛈ Gök gürültülü sağanak",
    96: "⛈ Dolu ihtimalli fırtına",
    99: "⛈ Şiddetli fırtına/dolu",
}

TURKISH_MONTHS = {
    1: "Oca", 2: "Şub", 3: "Mar", 4: "Nis", 5: "May", 6: "Haz",
    7: "Tem", 8: "Ağu", 9: "Eyl", 10: "Eki", 11: "Kas", 12: "Ara",
}

TURKISH_DAYS = {
    0: "Pzt", 1: "Sal", 2: "Çar", 3: "Per", 4: "Cum", 5: "Cmt", 6: "Paz",
}

# Kelime sınırı kontrollü regex desenleri (yanlış eşleşmeleri önler: örn. "yükseliyor" != "sel")
LOCATION_RE = re.compile(
    r"(?:^|[^a-zçğıöşü])("
    r"marmaris\w*|turunç\w*|turunc\w*|içmeler\w*|bozburun\w*|selimiye\w*|"
    r"hisarönü\w*|söğüt\w*|bayır\w*|adaköy\w*|beldibi\w*|armutalan\w*|"
    r"kızılbük\w*|adaağzı\w*|amos\w*|kumlubük\w*"
    r")(?=$|[^a-zçğıöşü])"
)
TURUNC_RE = re.compile(
    r"(?:^|[^a-zçğıöşü])(turunç\w*|turunc\w*|amos|kumlubük\w*|kadırga\w*|kadirga\w*)(?=$|[^a-zçğıöşü])"
)
ALERT_RE = re.compile(
    r"(?:^|[^a-zçğıöşü])("
    r"kesinti\w*|elektrik\w*|adm elektrik|muski\w*|su kesinti\w*|su arıza\w*|su ariza\w*|"
    r"arıza\w*|fırtına\w*|sel|seli|seller\w*|deprem\w*|yangın\w*|meteoroloji\w*|uyarı\w*|uyari\w*"
    r")(?=$|[^a-zçğıöşü])"
)
MUNICIPALITY_RE = re.compile(
    r"(?:^|[^a-zçğıöşü])("
    r"belediye\w*|acar ünlü|meclis\w*|imar\w*|zabıta\w*|muttaş\w*|duyuru\w*|anket\w*|denetim\w*"
    r")(?=$|[^a-zçğıöşü])"
)
EVENT_RE = re.compile(
    r"(?:^|[^a-zçğıöşü])("
    r"etkinlik\w*|festival\w*|konser\w*|tiyatro\w*|sergi\w*|turnuva\w*|"
    r"yılbaşı\w*|yeni yıl|kültür\w*|atölye\w*|sabah sporu"
    r")(?=$|[^a-zçğıöşü])"
)
SPORTS_NOISE_RE = re.compile(
    r"(?:^|[^a-zçğıöşü])(sultanları ve efeleri|fırtına gibi)(?=$|[^a-zçğıöşü])"
)


def tr_lower(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def clean_text(text: str) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_source_suffix(title: str, source_name: str) -> str:
    if source_name:
        suffix = f" - {source_name}"
        if title.endswith(suffix):
            return title[: -len(suffix)].strip()
    return re.sub(r"\s+-\s+[^-]{2,45}$", "", title).strip()


def normalize_for_hash(text: str) -> str:
    t = tr_lower(clean_text(text))
    t = re.sub(r"\s+-\s+[^-]{2,45}$", "", t)
    t = re.sub(r"[^a-zçğıöşü0-9]+", " ", t).strip()
    return t


def make_item_id(title: str) -> str:
    norm = normalize_for_hash(title)
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


def parse_pub_ts(pub_raw: str) -> float:
    if not pub_raw:
        return 0.0
    try:
        return parsedate_to_datetime(pub_raw).timestamp()
    except Exception:
        return 0.0


def fetch_url(url: str, timeout: int = 15, retries: int = 2) -> bytes:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(2.5 * (attempt + 1))
                continue
            raise
        except Exception as e:
            last_err = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    assert last_err is not None
    raise last_err


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("initialized", False)
                data.setdefault("seen_ids", [])
                data.setdefault("last_digest_date", "")
                data.setdefault("sent_weather_alerts", [])
                return data
        except Exception as e:
            print(f"[WARN] state.json okunamadı, sıfırlanıyor: {e}")
    return {
        "initialized": False,
        "seen_ids": [],
        "last_digest_date": "",
        "sent_weather_alerts": [],
    }


def save_state(state: dict) -> None:
    state["seen_ids"] = state["seen_ids"][-MAX_SEEN_IDS:]
    state["sent_weather_alerts"] = state["sent_weather_alerts"][-60:]
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def fetch_weather() -> dict | None:
    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={TURUNC_LAT}&longitude={TURUNC_LON}"
        f"&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,wind_gusts_10m"
        f"&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,wind_speed_10m_max,wind_gusts_10m_max"
        f"&timezone=Europe%2FIstanbul&forecast_days=4"
    )
    try:
        raw = fetch_url(url)
        return json.loads(raw.decode("utf-8"))
    except Exception as e:
        print(f"[WARN] Open-Meteo alınamadı: {e}")
        return None


def fmt_date_tr(iso_date: str) -> str:
    d = datetime.strptime(iso_date, "%Y-%m-%d")
    return f"{d.day} {TURKISH_MONTHS[d.month]} {TURKISH_DAYS[d.weekday()]}"


def format_weather_digest(weather: dict) -> str:
    cur = weather.get("current", {})
    daily = weather.get("daily", {})

    cur_code = int(cur.get("weather_code", 0))
    cur_desc = WMO_DESC.get(cur_code, "Bilinmiyor")
    cur_temp = cur.get("temperature_2m", "?")
    cur_feel = cur.get("apparent_temperature", "?")
    cur_wind = cur.get("wind_speed_10m", "?")

    lines = [
        "<b>🌦 Turunç Hava Durumu</b>",
        f"Şu an: {cur_desc} • <b>{cur_temp}°C</b> (hissedilen {cur_feel}°C) • Rüzgar {cur_wind} km/sa",
        "",
    ]

    dates = daily.get("time", [])
    for i, iso in enumerate(dates[:4]):
        label = "Bugün" if i == 0 else ("Yarın" if i == 1 else fmt_date_tr(iso))
        code = int(daily["weather_code"][i])
        desc = WMO_DESC.get(code, "")
        tmin = round(float(daily["temperature_2m_min"][i]))
        tmax = round(float(daily["temperature_2m_max"][i]))
        pop = int(daily["precipitation_probability_max"][i] or 0)
        rain = float(daily["precipitation_sum"][i] or 0.0)
        gust = round(float(daily["wind_gusts_10m_max"][i] or 0.0))
        extra = []
        if pop >= 20 or rain >= 0.5:
            extra.append(f"%{pop} yağış ({rain:.1f} mm)")
        if gust >= 35:
            extra.append(f"hamle {gust} km/sa")
        extra_str = f" — {', '.join(extra)}" if extra else ""
        lines.append(f"• <b>{label}:</b> {desc}, {tmin}° / {tmax}°C{extra_str}")

    return "\n".join(lines)


def detect_weather_alerts(weather: dict, sent_alerts: list[str]) -> list[tuple[str, str]]:
    """Bugün ve yarın için yağış/fırtına/kuvvetli rüzgar uyarılarını yakalar."""
    alerts: list[tuple[str, str]] = []
    daily = weather.get("daily", {})
    dates = daily.get("time", [])

    for i in range(min(2, len(dates))):
        iso = dates[i]
        label = "Bugün" if i == 0 else "Yarın"
        code = int(daily["weather_code"][i])
        pop = int(daily["precipitation_probability_max"][i] or 0)
        rain = float(daily["precipitation_sum"][i] or 0.0)
        gust = round(float(daily["wind_gusts_10m_max"][i] or 0.0))
        desc = WMO_DESC.get(code, "")

        if code in (95, 96, 99):
            key = f"storm:{iso}"
            if key not in sent_alerts:
                alerts.append((
                    key,
                    f"⚠️ <b>Turunç Fırtına Uyarısı ({label} - {fmt_date_tr(iso)})</b>\n"
                    f"{desc} bekleniyor. Yağış ihtimali: %{pop} ({rain:.1f} mm), "
                    f"rüzgar hamlesi: {gust} km/sa.",
                ))
        elif pop >= 70 and rain >= 5.0:
            key = f"rain:{iso}"
            if key not in sent_alerts:
                alerts.append((
                    key,
                    f"🌧 <b>Turunç Kuvvetli Yağış Uyarısı ({label} - {fmt_date_tr(iso)})</b>\n"
                    f"{desc} bekleniyor. Yağış ihtimali: %{pop}, toplam tahmin: {rain:.1f} mm.",
                ))

        if gust >= 45:
            key = f"wind:{iso}"
            if key not in sent_alerts:
                alerts.append((
                    key,
                    f"💨 <b>Turunç Kuvvetli Rüzgar Uyarısı ({label} - {fmt_date_tr(iso)})</b>\n"
                    f"Rüzgar hamlesinin {gust} km/sa'ya ulaşması bekleniyor.",
                ))

    return alerts


def parse_rss_items(xml_bytes: bytes, source_label: str, is_google_news: bool = False) -> list[dict]:
    items: list[dict] = []
    root = ET.fromstring(xml_bytes)
    for elem in root.findall(".//item"):
        raw_title = clean_text(elem.findtext("title") or "")
        link = clean_text(elem.findtext("link") or "")
        raw_desc = clean_text(elem.findtext("description") or "")
        pub_raw = clean_text(elem.findtext("pubDate") or "")
        if not raw_title or not link:
            continue

        src_elem = elem.find("source")
        src_name = clean_text(src_elem.text) if (src_elem is not None and src_elem.text) else source_label
        title = strip_source_suffix(raw_title, src_name) if is_google_news else raw_title
        # Google News açıklaması başlık + yayıncı adı içerdiği için filtrede sadece başlığı kullan
        desc = "" if is_google_news else raw_desc[:240]

        title_low = tr_lower(title)
        if not LOCATION_RE.search(title_low) and not (desc and LOCATION_RE.search(tr_lower(desc))):
            continue

        items.append({
            "id": make_item_id(title),
            "title": title,
            "link": link,
            "source": src_name,
            "pub": pub_raw,
            "pub_ts": parse_pub_ts(pub_raw),
            "desc": desc,
        })
    return items


def categorize_item(item: dict) -> tuple[int, str]:
    """(öncelik_skoru, etiket) döner. Düşük skor = yüksek öncelik."""
    title_low = tr_lower(item["title"])
    if TURUNC_RE.search(title_low):
        return (0, "🟠 Turunç")
    if ALERT_RE.search(title_low) and not SPORTS_NOISE_RE.search(title_low):
        return (1, "⚡ Uyarı/Altyapı")
    if MUNICIPALITY_RE.search(title_low):
        return (2, "🏛 Belediye")
    if EVENT_RE.search(title_low):
        return (3, "🎉 Etkinlik")
    return (4, "📰 Marmaris")


def fetch_all_news() -> list[dict]:
    gn_turunc = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote("Marmaris Turunç when:3d")
        + "&hl=tr&gl=TR&ceid=TR:tr"
    )
    gn_marmaris = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(
            'Marmaris ("Marmaris Belediyesi" OR "son dakika" OR etkinlik OR festival '
            'OR konser OR elektrik OR kesinti OR fırtına) when:2d'
        )
        + "&hl=tr&gl=TR&ceid=TR:tr"
    )

    feeds = [
        ("Marmaris Yeni Sayfa", "https://www.marmarisyenisayfa.com/rss", False, 0.0),
        ("Muğla Postası", "https://www.muglapostasi.com.tr/rss", False, 0.5),
        ("Google News (Turunç)", gn_turunc, True, 1.0),
        ("Google News (Marmaris)", gn_marmaris, True, 3.0),
    ]

    dedup: dict[str, dict] = {}
    for label, url, is_gn, delay in feeds:
        if delay > 0:
            time.sleep(delay)
        try:
            raw = fetch_url(url)
            parsed = parse_rss_items(raw, label, is_google_news=is_gn)
            print(f"[INFO] {label}: {len(parsed)} ilgili haber")
            for item in parsed:
                # Google News yerine mümkünse doğrudan gazete linkini tercih et
                if item["id"] not in dedup or "news.google.com" in dedup[item["id"]]["link"]:
                    dedup[item["id"]] = item
        except Exception as e:
            print(f"[WARN] {label} alınamadı: {e}")

    items = list(dedup.values())
    items.sort(key=lambda x: (categorize_item(x)[0], -x["pub_ts"]))
    return items


def format_news_line(item: dict) -> str:
    _, tag = categorize_item(item)
    title_safe = html.escape(item["title"])
    source_safe = html.escape(item["source"])
    link_safe = html.escape(item["link"], quote=True)
    return f'{tag} • <a href="{link_safe}">{title_safe}</a>\n<i>Kaynak: {source_safe}</i>'


def chunk_and_send(token: str, chat_id: str, header: str, lines: list[str], footer: str = "", dry_run: bool = False) -> None:
    chunks: list[str] = []
    cur = header
    for line in lines:
        addition = ("\n\n" if cur else "") + line
        if len(cur) + len(addition) + len(footer) + 4 > MAX_TELEGRAM_LEN:
            chunks.append(cur)
            cur = line
        else:
            cur += addition
    if footer:
        if len(cur) + len(footer) + 4 > MAX_TELEGRAM_LEN:
            chunks.append(cur)
            cur = footer
        else:
            cur += "\n\n" + footer
    if cur:
        chunks.append(cur)

    for idx, text in enumerate(chunks, 1):
        if dry_run:
            print(f"\n--- [DRY-RUN TELEGRAM MESAJ #{idx}] ---\n{text}\n---")
        else:
            send_telegram(token, chat_id, text)
            if idx < len(chunks):
                time.sleep(0.8)


def send_telegram(token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15, context=SSL_CTX) as resp:
        result = json.loads(resp.read().decode("utf-8"))
        if not result.get("ok"):
            raise RuntimeError(f"Telegram API hatası: {result}")


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    force_digest = "--digest" in sys.argv
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()

    if not dry_run and (not token or not chat_id):
        print(
            "::warning::TELEGRAM_BOT_TOKEN veya TELEGRAM_CHAT_ID henüz tanımlı değil. "
            "README.md içindeki adımlarla GitHub Secrets eklediğinizde bot otomatik çalışmaya başlayacak."
        )
        return 0

    now = datetime.now(TZ)
    today_iso = now.strftime("%Y-%m-%d")
    state = load_state()
    seen_set = set(state["seen_ids"])

    weather = fetch_weather()
    news_items = fetch_all_news()

    # İlk çalıştırma: eski haber yığınını spam yapmak yerine hoş geldin + son 6 haber + hava durumu gönder
    if not state["initialized"]:
        top_items = news_items[:6]
        lines = [format_news_line(it) for it in top_items]
        header_parts = ["✅ <b>Marmaris & Turunç Takip Botu Aktif!</b>"]
        if weather:
            header_parts.append(format_weather_digest(weather))
        header_parts.append("<b>Son Öne Çıkanlar:</b>")
        header = "\n\n".join(header_parts)

        chunk_and_send(token, chat_id, header, lines, QUICK_LINKS, dry_run=dry_run)

        if not dry_run:
            state["initialized"] = True
            state["seen_ids"].extend(it["id"] for it in news_items)
            state["last_digest_date"] = today_iso
            save_state(state)
        print(f"[INFO] İlk kurulum tamamlandı ({len(news_items)} haber işlendi).")
        return 0

    # 1) Günlük sabah özeti (08:00–09:59 arasında günde 1 kez)
    if (now.hour in DIGEST_HOURS and state["last_digest_date"] != today_iso) or force_digest:
        header = f"☀️ <b>Günaydın! Turunç & Marmaris Günlük Özeti</b>\n<i>{now.strftime('%d.%m.%Y %H:%M')}</i>"
        parts: list[str] = []
        if weather:
            parts.append(format_weather_digest(weather))
        digest_news = [format_news_line(it) for it in news_items[:5]]
        if digest_news:
            parts.append("<b>Öne Çıkan Gelişmeler:</b>\n\n" + "\n\n".join(digest_news))
        chunk_and_send(token, chat_id, header, parts, QUICK_LINKS, dry_run=dry_run)
        if not dry_run:
            state["last_digest_date"] = today_iso

    # 2) Hava uyarısı (kuvvetli yağış, fırtına, rüzgar)
    if weather:
        alerts = detect_weather_alerts(weather, state["sent_weather_alerts"])
        for alert_key, alert_msg in alerts:
            if dry_run:
                print(f"\n--- [DRY-RUN HAVA UYARISI] ---\n{alert_msg}\n---")
            else:
                send_telegram(token, chat_id, alert_msg)
                state["sent_weather_alerts"].append(alert_key)
                time.sleep(0.5)

    # 3) Yeni haber / belediye duyurusu / etkinlik bildirimleri
    new_items = [it for it in news_items if it["id"] not in seen_set]
    if new_items:
        to_send = new_items[:MAX_ITEMS_PER_RUN]
        lines = [format_news_line(it) for it in to_send]
        header = f"🔔 <b>Marmaris & Turunç — {len(to_send)} Yeni Gelişme</b>"
        footer = ""
        if len(new_items) > MAX_ITEMS_PER_RUN:
            footer = f"<i>(+{len(new_items) - MAX_ITEMS_PER_RUN} yeni haber daha birikti, bir sonraki kontrolde filtrelenecek.)</i>"
        chunk_and_send(token, chat_id, header, lines, footer, dry_run=dry_run)
        if not dry_run:
            state["seen_ids"].extend(it["id"] for it in new_items)
        print(f"[INFO] {len(to_send)} yeni haber gönderildi (toplam yeni: {len(new_items)}).")
    else:
        print("[INFO] Yeni haber yok.")

    if not dry_run:
        save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
