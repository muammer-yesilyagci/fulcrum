<p align="center">
  <img src="docs/logo.svg" width="72" alt="Fulcrum logosu">
</p>

<h1 align="center">Fulcrum</h1>

<p align="center"><b>Kendi sunucunuzda çalışan LLM'ler için işletim paneli</b><br>
Ollama · LiteLLM · Open WebUI · SGLang / vLLM</p>

<p align="center"><a href="README.md">English</a></p>

![Canlı durum](docs/screenshots/live.png)

Ofise bir GPU sunucusu koydunuz, Ollama'ya bir model yüklediniz, kişisel API anahtarları için
önüne LiteLLM, herkes için Open WebUI kurdunuz. Sonra sorular başlar: *Şu an neden yavaş?
Kim kullanıyor? Biri düşünme döngüsüne mi girdi? İki slot daha sığar mı? Kimin kotası doldu?
Bu kullanım bulut API'de kaça mal olurdu?*

Fulcrum bunları tek sayfada cevaplar ve IT'nin SSH'a girmeden müdahale etmesini sağlar.

## Özellikler

- **Canlı durum** – GPU yükü, bellek, sıcaklık ve güç; Ollama'daki her slot (girdi okuyor /
  yazıyor / boşta / takılmış olabilir); sıra; saniyedeki token; son bir saatin grafiği; şu an
  kimlerin aktif olduğu; son istekler, her hatanın nedeni ve hangi bilgisayardan geldiği.
- **Birden fazla model** – LiteLLM'de tanımlı her model kendiliğinden bulunur. Başka
  makinelerdeki modeller Prometheus `/metrics` adresinden (SGLang, vLLM), `--metrics` olmadan
  çalışan llama.cpp sunucularında ise `/slots` adresinden okunur ve aynı canlı
  sayfayı alır: çalışan / bekleyen istekler, KV önbellek doluluğu, okuma ve yazma hızı, ilk
  cevap süresi, 24 saatlik erişilebilirlik. Anahtar isteyen sunucularda LiteLLM'in kullandığı
  anahtar kullanılır.
- **Uzak model yönetimi** – Servisler sayfasından başka makinede çalışan bir model eklenir, mevcut
  model yeni sunucuya / modele yönlendirilir, API anahtarı yenilenir ya da model kaldırılır. Fulcrum
  önce bağlanıp model listesini, bağlamı, slot sayısını ve özellikleri okur; uygulayınca
  `config.yaml`, `.env` ve compose dosyasını yedekler, LiteLLM'i yeniden başlatır, modeli LiteLLM
  üzerinden dener (sohbet, araç çağrısı, Anthropic `/v1/messages`) ve cevap gelmezse yedeğe döner.
  Adı değişen modelde herkesin erişimi korunur; anahtarlar yalnızca `.env` dosyasına yazılır.
- **Kullanım** – dönem, gün, saat, kişi ve model bazında istek, token, hata ve limit
  takılmaları; kota doluluğu.
- **Kullanıcılar** – davet (LiteLLM davet linki), anahtar oluşturma / engelleme / silme,
  aynı anda istek ve dakikada istek sınırı, aylık token kotası (veya sınırsız), kişi bazında
  model izni, Open WebUI kayıt onayı ve *dikkat gerektirenler* listesi (%80'i geçen kotalar,
  30 gündür kullanılmayan anahtarlar, süresi dolan davetler).
- **Servisler** – konteyner durumu, yeniden başlatma, canlı kayıtlar, sunucunun CPU / RAM /
  disk durumu ve model çalıştıran diğer makineler.
- **Model** – slot × bağlam hesaplayıcı; GPU belleğini uygulamadan önce tahmin eder.
  Uygulayınca Ollama ayarı değişir, model yeniden yüklenir, CPU'ya taşarsa eski ayara döner.
- **Test** – hız testi (cevap yazma, 20K / 60K girdi okuma, eş zamanlı yük) ve her model için
  deneme alanı.
- **Rapor** – yönetim için haftalık / aylık özet: kullanıcılar, kullanım şekli, en aktif
  kişiler ve aynı trafiğin bulut API'de tutacağı ücret (güncel OpenRouter fiyatları). PDF
  olarak yazdırılabilir.
- **Bekçi** – sunucu veya Ollama yeniden başlayınca modeli tekrar yükler, takılmış görünen
  slotları işaretler, GPU ısınınca uyarır.
- **Arayüz** – Türkçe ve İngilizce, açık ve koyu tema, her metrikte bilgi balonu, kendini
  güncel tutan ve TV'de açık kalabilen canlı sayfa.

| | |
|---|---|
| ![Kullanım](docs/screenshots/usage.png) | ![Kullanıcılar](docs/screenshots/users.png) |
| ![Model](docs/screenshots/model.png) | ![Rapor](docs/screenshots/report.png) |

<details><summary>Koyu tema</summary>

![Koyu tema](docs/screenshots/live-dark.png)

</details>

## Kurulum

Gerekenler: Docker ve NVIDIA container toolkit kurulu bir Linux GPU sunucusu; tek bir
`docker-compose.yml` içinde Ollama + LiteLLM (Postgres veritabanıyla) + isteğe bağlı
Open WebUI. Eksiksiz bir örnek [`examples/`](examples) klasöründe.

```bash
cd /srv/ai
git clone https://github.com/muammer-yesilyagci/fulcrum
cp fulcrum/.env.example .env            # ya da mevcut .env dosyanıza ekleyin
# fulcrum/examples/docker-compose.yml içindeki `fulcrum` servisini kendi compose dosyanıza ekleyin
docker compose up -d --build fulcrum
```

Giriş şifresinin özetini oluşturup `.env` içine `PANEL_PASSWORD_HASH` olarak yazın:

```bash
docker compose run --rm fulcrum python -c "import getpass; from app.logic import hash_password; print(hash_password(getpass.getpass()))"
docker compose up -d fulcrum
```

Ardından `http://sunucunuz:8090` adresini açın.

Bütün ayarlar ortam değişkenidir; [`.env.example`](.env.example) hepsini açıklar. En çok
değiştirilecekler: `OLLAMA_MODEL` / `PUBLIC_MODEL` (modeliniz), `LITELLM_PUBLIC_URL` (davet
linkleri için), `OPENROUTER_MODEL(S)` (rapor fiyatları), `GPU_MEM_GB` ve Model sayfası için
`VRAM_*` kalibrasyonu.

### LiteLLM tarafı için ipuçları

- Modellere **1M token = $1** sembolik fiyat verin (`input_cost_per_token: 0.000001`).
  Böylece LiteLLM bütçeleri aylık token kotası gibi çalışır ve Fulcrum onları öyle gösterir.
- Web sohbet kullanımını kişi bazında görmek için Open WebUI'de
  `ENABLE_FORWARD_USER_INFO_HEADERS=true`, LiteLLM'de
  `user_header_name: X-OpenWebUI-User-Email` ayarlayın.

## Güvenlik

- Fulcrum Docker soketine erişir; bu, sunucuda **root yetkisine eşdeğerdir**. Yalnızca
  güvenilir ağda ve yöneticiler için çalıştırın.
- Şifreli giriş (scrypt), imzalı oturum çerezi, art arda hatalı denemede bekleme, durum
  değiştiren her istekte CSRF başlığı; her işlem denetim kaydına yazılır.
- Düz HTTP sunar. Güvenilir ağın dışına çıkacaksa önüne TLS'li bir ters vekil (Caddy,
  nginx) koyun.
- Uzak modellerin API anahtarları yalnızca belleğe okunur; hiçbir yerde gösterilmez veya
  kaydedilmez. Panele girilen anahtar yalnızca `.env` dosyasına yazılır (`config.yaml` içinde
  `os.environ/DEGISKEN` olarak); panel en fazla son dört karakterini gösterir.
- Uzak model yönetimi `config.yaml`, `.env` ve compose dosyasını yerinde düzenler (yalnızca kendi
  satırlarını; yorumlar kalır) ve bir önceki hâlini her birinin yanında `*.fulcrum-bak` olarak saklar.

## Geliştirme

```bash
pip install -r requirements.txt pytest
python -m pytest -q tests
```

Saf mantık (ayrıştırma, tahminler, hızlar, fiyatlar) `app/logic.py` içindedir ve testlerle
kapsanır. Arayüz `app/static/` altında düz HTML/CSS/JS'tir; çeviriler `app/static/i18n.js`
içinde, Türkçe metin anahtar olarak kullanılır.

## Lisans

[MIT](LICENSE)
