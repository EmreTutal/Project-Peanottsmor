# TASK-007 — Ortak proje iskeleti ve çalıştırma yolunu hazırla

- Sorumlu: —
- Gözden geçiren: —
- Başlama bağımlılığı: Ortak açılış.
- Mimari bağlantısı: A01, A04, A06, A10. Bunlar ilk 48 saat denemesi için geçici çalışma tercihleridir.
- Canlı durum: [48 saat panosu](README.md). Bu föy kalıcı görev tanımıdır; durum burada tekrarlanmaz.

## Amaç

Herkesin aynı projede hızlı ve tekrarlanabilir geliştirmeye başlamasını sağlamak.

## Adımlar

1. Tek Python proje iskeletinde ingestion, analytics, agent, url ve ui modül sınırlarını oluştur.
2. Ortak bağımlılık dosyası, anahtarsız .env.example, veri/secret dosyalarını dışlayan .gitignore ve kısa çalıştırma notu ekle.
3. İlk 48 saat için tek süreçte modüler uygulama yolunu seç; UI yalnız uygulama işlevlerini çağırsın.
4. Ortak Project-Peanottsmor reposunu kullan; kurulum ve modül paylaşımını aynı repo üzerinden yürüt.

## Teslim ve bitti koşulu

Herkesin açabildiği proje iskeleti ve tek kurulum/çalıştırma tarifi.

- [ ] Arayüz/URL görevinin sorumlusu tarife göre projeyi açabiliyor.
- [ ] Her modülün sahibi belli; anahtar ve raw dosya git'e girmiyor.
- [ ] TASK-004 şeması için ortak dosya konumu ayrılmış.

## Devir ve engel

**Devir:** Proje iskeleti hazır olur olmaz klasör yapısını ve modül sahipliklerini herkese ver.

**Engel halinde:** Ortam kurulumu ilerlemeyi engellerse en az bir ortak çalışan makineyi referans al, engeli kaydet.

**Kapsam dışında:** CI/CD platformu, deployment ve ayrıntılı repo yönetişimi.
