# Önerilen ekip görevleri

Durum tarihi: 13 Eylül 2026. Aşağıdaki sahiplikler öneridir; ekip kısa bir mesajla onaylamalı veya yeniden atamalıdır. Her görev ölçülebilir bir teslim ve ikinci göz gerektirir.

## Kadir — veri paketi tüketimi ve bağımsız kontrol

Öncelik: bugün.

- `data/handoff/day1/p0_monthly_dataset.csv` dosyasını kullanacağı dal/modüle bağla.
- `python scripts/validate_day1_handoff.py` kontrolünü çalıştır ve 66 ay, tarih aralığı, eksiksizlik ve hash sonucunu doğrula.
- Sütun adları, birimler ve BDDK aylıklaştırma kuralını `data/handoff/day1/README.md` ile karşılaştır.
- En az ilk, orta ve son ayı kaynak/kalite kayıtlarıyla bağımsız gözden geçir; bulguyu PR notuna yaz.

Bitti koşulu: doğrulama geçer, kullanılan dataset yolu tekilleşir ve Kadir'in modülü aynı dosya/hash'i referans eder.

## Emre — repo ve entegrasyon gözden geçirmesi

Öncelik: handoff PR'ı açıldıktan sonra.

- Veri handoff istisnasının repo politikasına uygunluğunu gözden geçir.
- Handoff dalını ana dal ile çakışma, isimlendirme ve CI açısından kontrol et.
- Merge ve sonraki branch/PR kuralını ekip adına netleştir.

Bitti koşulu: PR üzerinde merge/istek-değişiklik kararı ve entegrasyon sorumlusu görünürdür.

## Benchmark steward — bağımsız mühürleme

Sahip: kullanıcı ve agent geliştirmesini yapmayan bir ekip üyesi seçilmeli.

- Altı aday veri setinin lisans, erişim, bağımsız kaynak ve hash kayıtlarını tut.
- Track A'nın sekiz başarılı ve üç kontrollü-failure vakasının altın cevaplarını geliştirme sahibinden ayrı sakla.
- 18 Eylül 18.00 TSİ dondurmasında manifest, prompt, tool registry ve model konfigürasyon hash'lerini yayımla.

Bitti koşulu: mühürlü manifest geliştirme sahibinin final cevapları önceden görmediğini gösterecek şekilde kayıtlıdır.

## Kloudeks/model erişimi ve organizatör iletişimi

Sahip: ekipçe atanmalı.

- Kullanılabilir tam model kimlikleri, tool/JSON desteği, context sınırı, kota, eşzamanlılık ve gecikme bilgisini öğren.
- Resmî teslim saatini ve zorunlu yükleme materyallerini organizatörden yazılı doğrula.
- Sonuçları `docs/` altında kısa bir erişim/teslim notuna işle.

Bitti koşulu: model bake-off gerçek seçeneklerle koşabilir ve 20 Eylül'de varsayılan saat riski kalmaz.

## Veri ve bilimsel tasarım sahibi — Can

- Gün 2 açık kararlarını `grill-me` ile tamamla ve tasarım sürümünü açıkça kilitle.
- Gate 0–7 çıktılarının aynı input hash'i ve karar kimliklerini taşımasını sağla.
- Kausal dil sınırını koru; eksik confounder'ları ve ek veri ihtiyacını görünür bırak.

Bitti koşulu: kilitli plan, feature mart, model/diagnostic/robustness tabloları ve claim audit birbirine referans verir.

## Takımın bugün birbirine bildirmesi gerekenler

- Kadir'e ana dataset yolunu iletin.
- Benchmark steward'ı isimle atayın.
- Kloudeks/model erişimi ve organizatör sorusu için bir sahip seçin.
- Bu handoff PR'ını en az iki kişi gözden geçirsin.
