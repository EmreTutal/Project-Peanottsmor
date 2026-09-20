# Gözden geçirilmiş finansal veri paketi

Bu dizin lakehouse kataloğunun bağladığı BDDK, EVDS, TCMB, BIST ve FinTürk
tablolarını içerir. Dizin adı tarihsel veri toplama çalışmasından kalmıştır;
runtime herhangi bir soru listesi veya soru kimliği okumaz.

| Dosya | Frekans / kapsam | İçerik |
|---|---|---|
| `bddk_monthly.csv` | aylık, 2021-01–2026-06 | kredi, mevduat ve bilanço stokları |
| `bddk_weekly.csv` | haftalık, 2021-01–2026-06 | kredi, mevduat ve net YP pozisyonu |
| `evds_monthly.csv` | aylık, 66 satır | faiz, TÜFE, KFE, konut satışları, kur ve altın |
| `evds_usd_weekly.csv` | haftalık, 286 satır | BDDK tarihleriyle hizalanmış USD alış kuru |
| `finturk_*.csv` | üç aylık, 2021Q1–2026Q2 | il bazında kredi, mevduat, sektör, nüfus/şube ve altın |
| `tcmb_policy_rate_*.csv` | olay ve aylık | resmî 1 hafta repo kararları |
| `bist_gold_transactions_*.csv` | aylık | miktar, işlem sayısı ve para birimi ayrılmış hacimler |

BDDK tutarları milyon TL, FinTürk tutarları bin TL'dir. Eksik değerler ileri
doldurulmaz. Haftalık ve aylık serilerin frekansı katalogda açıkça kayıtlıdır;
ajan birleştirme yaparken bu kuralları korur.

`checksums.sha256` CSV dosyalarının bütünlüğünü, `source_manifest.json` kaynak
ve satır kapsamını kaydeder. BDDK ve FinTürk tabloları
`scripts/build_agent_question_full_data.py` ile yeniden üretilebilir.
