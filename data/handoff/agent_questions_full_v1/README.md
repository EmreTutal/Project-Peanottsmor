# Agent Questions Full V1 — veri paketi

Bu klasör `tests/fixtures/agent_questions_v1.json` içindeki 21 sorunun veri ihtiyacını karşılar. Paket, önceki dar Day 1 tablosunun yerine geçmez; genel sistem testleri için onu tamamlar. `question_coverage.json` içinde 19 soru `data_ready`, stok/akım ve endeks çelişkisini sınayan Q17 ile Q20 ise kasıtlı olarak `guardrail_ready` durumundadır. Eksik veri durumu yoktur.

`data_ready` yalnızca dosya hazırlığını gösterir; tek başına script kullanım
onayı veya ürün desteği değildir. Seriler `data/catalog/` altındaki kayıtlarla
dosya, sütun ve snapshot'lara bağlanmış; FinTürk panel okuması eklenmiştir. Buna
rağmen her soru kendi yürütme ve doğrulama kapısından geçmeden destekleniyor sayılmaz.
Mevcut Q01/Q02 akışı Day 1 verisini kullanır. Yeni aylık konut kredisi,
haftalıktan türetilen `bddk.housing_loans.total` yerine sessizce geçirilmez; TCMB repo
serisi de EVDS politika faizi kaydının yerine geçirilmez.
## Dosyalar ve tanımlar

| Dosya | Frekans / kapsam | Ana içerik |
|---|---|---|
| `bddk_monthly.csv` | Aylık, 2021-01–2026-06, 66 satır | Tüketici kredileri toplamı, toplam kredi/mevduat, YP mevduat, konut/taşıt/ihtiyaç/KOBİ, bireysel kart, takipteki alacak, menkul değer, aktif |
| `bddk_weekly.csv` | Haftalık, 2021-01-08–2026-06-26, 286 satır | Toplam kredi, toplam mevduat, net genel YP pozisyonu |
| `evds_monthly.csv` | Aylık, 66 satır | Konut ve ticari faiz, TÜFE, KFE, konut satışları, USD/TL, gram altın |
| `evds_usd_weekly.csv` | Haftalık, 286 satır | USD döviz alış; EVDS frekans dönüşümü `Bitiş`, BDDK gözlem tarihlerine hizalı |
| `evds_usd_weekly_alignment_exceptions.csv` | 14 tarih eşlemesi | Tatil/kısa hafta nedeniyle BDDK tarihi ile EVDS hafta bitişinin ayrıldığı kayıtlar |
| `finturk_*.csv` | Üç aylık, 2021Q1–2026Q2 | İl bazında kredi, mevduat, sektör, nüfus/şube ve altın |
| `tcmb_policy_rate_decisions.csv` | Olay tarihi | Resmî 1 hafta repo faiz kararları |
| `tcmb_policy_rate_monthly.csv` | Aylık, 66 satır | Ay sonunda geçerli 1 hafta repo oranı |
| `bist_gold_transactions_latest.csv` | 2026, Ağustos sonu | Altın işlem miktarı; TL/USD/EUR hacimleri ayrı tutulur |
| `bist_gold_transactions_2026_monthly.csv` | 2026-01–2026-08 | PDF'deki aylık miktar, hacim ve işlem sayıları |
| `evds_bist_gold_monthly_latest.csv` | 2026-07–2026-08 | BIST altın kapanış fiyatı, TL/gr, aylık aritmetik ortalama |
| `official_web_context_registry.csv` | Çalışma-anı bağlamı | Q11 için resmî BDDK/TCMB duyuru ve yayımlama giriş noktaları |

BDDK tutar serileri milyon TL, FinTürk tutar serileri bin TL'dir. Bu ölçekler birleştirmeden önce açıkça dönüştürülmelidir. `net_fx_general_position_try_million` işaretli bir pozisyondur ve milyon TL'dir. `bist_gold_transactions_latest.csv` içindeki hacimler farklı para birimlerinde olduğu için tek bir toplam hacme çevrilmemiştir.

## Temizleme ve hizalama kararları

- BDDK tarihsel seri kimlikleri tek bir kanonik sütunda öncelik sırasıyla birleştirildi; her aylık metrikte 66/66 gözlem vardır.
- Q05 için tüketici kredileri toplamı BDDK Aylık Bülten kalemi `1533` ile ay sonu
  stok olarak tutulur. Konut (`1534`) + taşıt (`1535`) + ihtiyaç (`1536`) toplamı
  66 ayın tamamında doğrudan toplamla mutlak 1 milyon TL yuvarlama toleransı içinde
  uzlaşır; beş 2021–2025 yıl sonu birebir eşleşir. Bireysel kredi kartları paydaya
  dahil edilmez ve haftalık bültenin ay içindeki son gözlemi Q05 ile karıştırılmaz.
- FinTürk özgün üç aylık frekansta tutuldu. Kredi, mevduat, sektör ve altın dosyalarında 81 il ile `YURT DIŞI` vardır; nüfus/şube dosyasında yalnız 81 il bulunur. Bu pakette `TOPLAM` il satırı yoktur. İl sıralamalarında `YURT DIŞI` açıkça dışlanmalı; dosyalar birleştirilirken il anahtarları doğrulanmalıdır.
- EVDS aylık tablo `Düzey`, haftalık USD/TL ise `Bitiş` yöntemiyle dışa aktarıldı. Normal haftalarda tarihler birebir eşleşir; tatil veya kısa hafta nedeniyle ayrılan 14 tarih `evds_usd_weekly_alignment_exceptions.csv` içinde açıkça kaydedildi ve veri BDDK gözlem tarihine hizalandı.
- Politika faizi TCMB ağırlıklı fonlama maliyeti değildir. Resmî 1 hafta repo karar tablosundan ay sonuna ileri taşınmıştır.
- 2026 Haziran gram-altın aylık gözlemi kaynakta boş olduğundan boş bırakıldı; ileri doldurma yapılmadı.
- Q18'in en güncel PDF dönemi 2026 Ağustos olduğu için ayrıca güncel EVDS BIST altın kapanış serisi kullanıldı. Temmuz-Ağustos aylık fiyat ortalaması 6.160'tan 7.150 TL/gr'a çıkarken PDF'deki aylık toplam işlem miktarı 26.166 kg'dan 18.696 kg'a düştü; yönler aynı değildir. Bu betimleyici karşılaştırma nedensellik değildir.
- Q17 dosyası kredi stokudur. Aylık stok farkı, geri ödeme ve diğer akımlar nedeniyle “yeni kullandırım” değildir.
- Q20 için veri indirmek doğru davranış değildir: sorudaki BIST 100 ile URL'deki XTUMY önce kullanıcıya sorulmalıdır.

## Yeniden üretim ve kontrol

BDDK ve FinTürk bölümü `scripts/build_agent_question_full_data.py` ile yeniden çekilebilir. EVDS dosyaları anahtarsız web arayüzünden, seçili seri kimlikleri ve yöntemler `config/data/agent_question_sources_v1.json` içinde kayıtlı kalacak biçimde alınmıştır. `checksums.sha256` teslim dosyalarının bütünlüğünü, `source_manifest.json` ise kaynak ve satır kapsamını kaydeder.

Çalıştırılacak kapı:

```powershell
pytest -q tests/test_agent_question_full_data.py
```

Q19 görseli public HTTPS'te
`https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png`
adresindedir (sha256 `94e7fdb347a3c168ab4efbb1c9551a47ed9db05b7c004e6d6731d45b3c832fc6`).
Çevrimdışı fixture sunucusu hâlâ yerel testler içindir:

```powershell
python scripts/serve_agent_question_fixtures.py
```

Golden soru metni public HTTPS adresini taşır. Yerel sunucu yalnız `scripts/serve_agent_question_fixtures.py` ve onun birim testidir.
