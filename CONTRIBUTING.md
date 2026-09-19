# Katkı kuralları

`main` entegrasyon dalıdır. Kod, veri, sözleşme ve doküman değişiklikleri kısa
ömürlü `feat/`, `fix/`, `data/` veya `docs/` dallarında hazırlanır ve pull request
ile birleştirilir. Paylaşılan dallara force-push yapılmaz.

## Çalışmaya başlarken

- Güncel `main` üzerinden dal açın; PR'dan önce `main` ile farkı ve çatışmaları çözün.
- Aynı dosyada çalışan biri varsa sahipliği netleştirin. Başkasının aktif
  değişikliğini stage etmeyin, biçimlendirmeyin veya commit'e katmayın.
- Modüller arası veri biçimi için [`docs/SOZLESMELER.md`](docs/SOZLESMELER.md)
  içindeki mevcut tipi kullanın. Serbest dict veya yeni JSON zarfı icat etmeyin.
- Gizli anahtarları yalnız ortam değişkeninde tutun. `.env`, ham indirmeler,
  resume token, Authorization header ve signed URL Git'e girmez.

## Pull request bitti koşulu

PR açıklaması somut problemi, yeni davranışı ve çalıştırılan kontrolleri yazar.
Değişikliğin türüne göre şu kanıtlar bulunmalıdır:

- Kod: ilgili dar testler ve etkilediği uçtan uca yol.
- Sözleşme veya registry: Pydantic doğrulama testleri, bilinmeyen/eski biçim ret
  testi ve `tests/test_mvp_recipes.py` deterministik export kontrolü.
- Veri: kaynak manifest'i, içerik SHA-256'sı, kapsam/tekillik/birim kontrolleri ve
  credential içermeyen küçük kabul raporu. Büyük raw dosya commitlenmez.
- Analitik sonuç: üretim kodunu çağırmayan bağımsız özellik verifier'ı ve her
  yayımlanan sayıya bağlanan evidence.
- UI/orkestrasyon: en az bir gerçek girişle ana kullanıcı akışı; resume değiştiyse
  process restart sonrası aynı session/run devam testi.

Repo için temel çevrimdışı kontrol:

```powershell
python -m pip install -e ".[dev,web,orchestration,ui]"
python scripts/validate_day1_handoff.py
python -m pytest -q -p no:cacheprovider
```

Proje kuralları ve mimari: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Açık işler:
[`docs/OPEN_WORK.md`](docs/OPEN_WORK.md). Başkasının sahip olduğu bir dosyaya dokunursanız bunu
commit mesajında belirtin.

MIA ve kurum kaynaklarına giden canlı testler normal test süitine dahil değildir.
PR açıklaması bunların çalıştırılıp çalıştırılmadığını, tarihini ve redakte edilmiş
kabul kaydını ayrıca belirtir; başarısız ya da çalıştırılmamış canlı kontrol
“geçti” diye yazılmaz.

## İnceleme ve birleştirme

- En az bir ekip arkadaşı PR'ı onaylar. Sözleşme, seri tanımı, birim, frekans,
  aggregation veya gold cevap değişiyorsa inceleyen kişi değişikliği yazandan
  farklı olmalıdır.
- Veri/semantik inceleyen kişi kaynak kodunu, dönem kapsamını, stok/akım
  anlamını, birimi ve dönüşüm kuralını kontrol eder.
- Sözleşme inceleyen kişi producer ve consumer'ların aynı PR'da taşındığını,
  exact sürüm kullanımını ve geriye kalan sessiz fallback olmadığını kontrol eder.
- Test verisini üreten kişi aynı sonucu tek başına “gold” ilan etmez. Golden sayı
  veya expected trace ikinci bir kişi tarafından kaynak/evidence üzerinden
  doğrulanır.
- Zorunlu kontrol başarısızsa veya dış kabul yanıtı bekleniyorsa PR bu durumu
  açık blocker olarak taşır; kapsam iddiası daraltılmadan birleştirilmez.

Birleştirmeden sonra dal silinebilir; yayımlanmış artifact sürümleri, kabul
kayıtları ve geçmiş veri snapshot'ları yerinde değiştirilmez.
