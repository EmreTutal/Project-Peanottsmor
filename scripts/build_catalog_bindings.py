"""Emit the three catalog files that bind registered series to stored columns.

Run: `python scripts/build_catalog_bindings.py`

Three files are produced, and the split follows ownership rather than
convenience:

* `data/catalog/datasets.csv` -- the shape of each reviewed file: where it is,
  how it spells its period, whether it is a series or a province panel. Ours,
  because it describes our storage layout and not the data team's review.
* `data/catalog/series_registry_full_v1.csv` -- registrations for the
  `agent_questions_full_v1` package. `data/handoff/day1/series_registry.csv`
  stays untouched; it is the data team's artefact and its 13 rows are reviewed.
  The rows here are derived from that package's own `source_manifest.json`, so
  they load with `trust=verified` rather than `authoritative`:
  the identity was established by reading a manifest, not by a reviewer signing
  off each series.
* `data/catalog/series_bindings.csv` -- series id to (dataset, column).

The curation table below is the only place judgement enters. Everything else is
mechanical, so a disagreement about a status or a unit has exactly one line to
argue about.
"""

from __future__ import annotations

import csv
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CATALOG = REPO / "data" / "catalog"
FULL = "data/handoff/agent_questions_full_v1"
DAY1 = "data/handoff/day1"
#: The reference medallion slice (`scripts/build_medallion_evds_rate.py`):
#: Bronze TP.KTF12 → weekly Silver → `calendar_month_mean@1` Gold.
GOLD_HOUSING_RATE = (
    "data/curated/evds/housing_loan_rate_monthly/20260915T130224Z_1d809b37/observations.csv"
)
#: The same rule applied to TP.KTF11 (`scripts/build_medallion_evds_vehicle_rate.py`).
#: BDDK Aylık Bülten "Mevduat Vade İtibarıyla" items 520 (TP) and 524 (YP), domestic
#: residents, 2021-01..2025-12, monthly balances in million TL; maturity groups are sums
#: of the source's own columns (gold_manifest.json beside the file).
GOLD_DEPOSITS_MATURITY = "data/curated/bddk/deposits_maturity_monthly/20260923T204942Z_deposits/observations.csv"
GOLD_VEHICLE_RATE = "data/curated/evds/vehicle_loan_rate_monthly/20260923T181524Z_18c4ce71/observations.csv"

# dataset_id, relative_path, kind, period_encoding, period_columns, grain,
# entity_column, aggregate_entities
DATASETS: tuple[tuple[str, ...], ...] = (
    ("day1.p0_monthly", f"{DAY1}/p0_monthly_dataset.csv", "series", "iso_date", "month_start", "monthly", "", ""),
    ("day1.bddk_weekly", f"{DAY1}/bddk_credit_stocks_weekly.csv", "series", "iso_date", "observation_date", "weekly", "", ""),
    ("full_v1.bddk_monthly", f"{FULL}/bddk_monthly.csv", "series", "iso_date", "month_start", "monthly", "", ""),
    ("full_v1.bddk_weekly", f"{FULL}/bddk_weekly.csv", "series", "iso_date", "observation_date", "weekly", "", ""),
    ("full_v1.evds_monthly", f"{FULL}/evds_monthly.csv", "series", "iso_month", "month", "monthly", "", ""),
    ("full_v1.evds_usd_weekly", f"{FULL}/evds_usd_weekly.csv", "series", "iso_date", "observation_date", "weekly", "", ""),
    ("full_v1.tcmb_policy_rate_monthly", f"{FULL}/tcmb_policy_rate_monthly.csv", "series", "iso_date", "month_start", "monthly", "", ""),
    ("full_v1.evds_bist_gold_monthly", f"{FULL}/evds_bist_gold_monthly_latest.csv", "series", "iso_month", "month", "monthly", "", ""),
    ("full_v1.finturk_credits", f"{FULL}/finturk_credits.csv", "panel", "year_month_pair", "yil|ay", "quarterly", "sehir", "YURT DIŞI"),
    ("full_v1.finturk_deposits", f"{FULL}/finturk_deposits.csv", "panel", "year_month_pair", "yil|ay", "quarterly", "sehir", "YURT DIŞI"),
    ("full_v1.finturk_gold", f"{FULL}/finturk_gold.csv", "panel", "year_month_pair", "yil|ay", "quarterly", "sehir", "YURT DIŞI"),
    ("full_v1.finturk_sectoral_credits", f"{FULL}/finturk_sectoral_credits.csv", "panel", "year_month_pair", "yil|ay", "quarterly", "sehir", "YURT DIŞI"),
    ("full_v1.finturk_population_branches", f"{FULL}/finturk_population_branches.csv", "panel", "year_month_pair", "yil|ay", "quarterly", "sehir", ""),
    ("gold.evds_housing_loan_rate", GOLD_HOUSING_RATE, "series", "iso_month", "month", "monthly", "", ""),
    ("gold.evds_vehicle_loan_rate", GOLD_VEHICLE_RATE, "series", "iso_month", "month", "monthly", "", ""),
    ("gold.bddk_deposits_maturity", GOLD_DEPOSITS_MATURITY, "series", "iso_month", "month", "monthly", "", ""),
)

_BDDK_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/GelismisRaporGetir"
_BDDK_WEEK_URL = "https://www.bddk.org.tr/BultenHaftalik"
_FINTURK_URL = "https://www.bddk.org.tr/BultenFinturk/tr/Home/VeriGetir"
_EVDS_URL = "https://evds2.tcmb.gov.tr/"
_TCMB_URL = "https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/Temel+Faaliyetler/Para+Politikasi"

# series_id, source, code, name_tr, dataset_id, column, measure_type, unit,
# aggregation_rule, status, url, notes
CURATION: tuple[tuple[str, ...], ...] = (
    # --- BDDK Aylik Bulten: month-end stocks, whole million TRY ---
    ("bddk.consumer_loans.month_end", "bddk", "1533", "Tuketici kredileri toplam (ay sonu, kredi kartlari haric)", "full_v1.bddk_monthly", "consumer_loans_total_month_end_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Aylik Bulten ay sonu kontrol serisi. Konut + tasit + ihtiyac kimligi 66 ayin tamaminda mutlak 1 milyon TL yuvarlama toleransi icinde dogrulandi; bireysel kredi kartlari dahil degildir."),
    ("bddk.housing_loans.month_end", "bddk", "BultenAylik/konut", "Konut kredileri (ay sonu, Aylik Bulten)", "full_v1.bddk_monthly", "housing_loans_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Aylik Bulten ay sonu degeri. bddk.housing_loans.total ile ayni sey degil: o Haftalik Bulten'in ay icindeki son Cuma gozlemi. Iki seri 66 ayin hicbirinde esit degil (ort 315 milyon TL, max 5067)."),
    ("bddk.total_credit.month_end", "bddk", "BultenAylik/toplam_kredi", "Toplam krediler (ay sonu)", "full_v1.bddk_monthly", "total_credit_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.total_deposits.month_end", "bddk", "BultenAylik/toplam_mevduat", "Toplam mevduat (ay sonu)", "full_v1.bddk_monthly", "total_deposits_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.fx_deposits.month_end", "bddk", "BultenAylik/yp_mevduat", "Yabanci para mevduat (ay sonu)", "full_v1.bddk_monthly", "fx_deposits_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.vehicle_loans.month_end", "bddk", "BultenAylik/tasit", "Tasit kredileri (ay sonu)", "full_v1.bddk_monthly", "vehicle_loans_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "evds.vehicle_loans.total 2024-06 oncesini kapsamiyordu; bu seri 2021-01'den itibaren tam."),
    ("bddk.personal_loans.month_end", "bddk", "BultenAylik/ihtiyac", "Ihtiyac kredileri (ay sonu)", "full_v1.bddk_monthly", "personal_loans_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.individual_credit_cards.month_end", "bddk", "BultenAylik/bireysel_kart", "Bireysel kredi kartlari (ay sonu)", "full_v1.bddk_monthly", "individual_credit_cards_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Tuketici kredisi DEGILDIR. Konut+tasit+ihtiyac toplamina eklenirse bakiye %64 sisiyor."),
    ("bddk.sme_loans.month_end", "bddk", "BultenAylik/kobi", "KOBI kredileri (ay sonu)", "full_v1.bddk_monthly", "sme_loans_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.nonperforming_loans.month_end", "bddk", "BultenAylik/takipteki", "Takipteki alacaklar (ay sonu)", "full_v1.bddk_monthly", "nonperforming_loans_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.securities.month_end", "bddk", "BultenAylik/menkul", "Menkul degerler (ay sonu)", "full_v1.bddk_monthly", "securities_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    ("bddk.total_assets.month_end", "bddk", "BultenAylik/aktif", "Toplam aktifler (ay sonu)", "full_v1.bddk_monthly", "total_assets_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL, ""),
    # --- BDDK Haftalik Bulten ---
    ("bddk.total_credit.weekly", "bddk", "BultenHaftalik/toplam_kredi", "Toplam krediler (haftalik)", "full_v1.bddk_weekly", "total_credit_try_million", "stock", "TRY_million", "last_observation", "ready", _BDDK_WEEK_URL, ""),
    ("bddk.total_deposits.weekly", "bddk", "BultenHaftalik/toplam_mevduat", "Toplam mevduat (haftalik)", "full_v1.bddk_weekly", "total_deposits_try_million", "stock", "TRY_million", "last_observation", "ready", _BDDK_WEEK_URL, ""),
    ("bddk.net_fx_position.weekly", "bddk", "BultenHaftalik/yp_net_pozisyon", "Yabanci para net genel pozisyon (haftalik)", "full_v1.bddk_weekly", "net_fx_general_position_try_million", "stock", "TRY_million", "last_observation", "ready", _BDDK_WEEK_URL,
     "Isaretli pozisyon: negatif deger acik pozisyon demektir, buyukluk olarak toplanamaz."),
    # --- EVDS, new columns only; the five day1 series stay bound to day1 ---
    ("evds.commercial_loan_rate", "evds", "TP.KTF17", "Ticari kredi faiz orani", "full_v1.evds_monthly", "commercial_loan_rate_percent", "rate", "percent", "mean", "ready", _EVDS_URL, ""),
    ("bddk.tp_deposits_domestic.month_end", "bddk", "BultenAylik/vade/520/toplam", "TP mevduat / katilim fonlari - yurt ici yerlesik (ay sonu)", "gold.bddk_deposits_maturity", "tp_deposits_domestic_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Mevduat Vade Itibariyla tablosu, kalem 520, TL, sektor toplami."),
    ("bddk.tp_deposits_upto_3m.month_end", "bddk", "BultenAylik/vade/520/vadesiz+1ay+1-3ay", "TP mevduat - acilis vadesi 3 aya kadar (vadesiz, 1 aya kadar, 1-3 ay)", "gold.bddk_deposits_maturity", "tp_deposits_upto_3m_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Kaynagin Vadesiz + 1 Aya Kadar + 1-3 Ay Arasi sutunlarinin toplami."),
    ("bddk.tp_deposits_over_3m.month_end", "bddk", "BultenAylik/vade/520/3-6ay+6-12ay+1yil", "TP mevduat - acilis vadesi 3 aydan uzun (3-6 ay, 6-12 ay, 1 yil uzeri)", "gold.bddk_deposits_maturity", "tp_deposits_over_3m_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Kaynagin 3-6 Ay Arasi + 6-12 Ay Arasi + 1 Yil Uzeri sutunlarinin toplami."),
    ("bddk.fx_deposits_domestic.month_end", "bddk", "BultenAylik/vade/524/toplam", "Doviz tevdiat hesabi / katilim fonlari - yurt ici yerlesik (ay sonu)", "gold.bddk_deposits_maturity", "fx_deposits_domestic_try_million", "stock", "TRY_million", "as_is", "ready", _BDDK_URL,
     "Mevduat Vade Itibariyla tablosu, kalem 524, TL karsiligi, sektor toplami."),
    ("evds.vehicle_loan_rate", "evds", "TP.KTF11", "Tasit kredisi faizi (TL akim)", "gold.evds_vehicle_loan_rate", "vehicle_loan_rate_percent", "rate", "percent", "mean", "ready", _EVDS_URL,
     "Haftalik TP.KTF11'in takvim ayi ortalamasi (calendar_month_mean@1), evds.housing_loan_rate ile ayni kural."),
    ("evds.usd_try.buying", "evds", "TP.DK.USD.A", "USD/TL doviz alis (aylik)", "full_v1.evds_monthly", "usd_try_buying", "rate", "TRY_per_USD", "as_is", "ready", _EVDS_URL, ""),
    ("evds.usd_try.buying.weekly", "evds", "TP.DK.USD.A", "USD/TL doviz alis (hafta sonu)", "full_v1.evds_usd_weekly", "usd_try_buying_week_end", "rate", "TRY_per_USD", "last_observation", "ready", _EVDS_URL,
     "EVDS Bitis donusumu, BDDK Cuma gozlem tarihlerine hizali; ayrisan 14 tatil haftasi evds_usd_weekly_alignment_exceptions.csv'de."),
    ("evds.gram_gold.try", "evds", "TP.FG.J01", "Gram altin fiyati (TL)", "full_v1.evds_monthly", "gram_gold_try", "rate", "TRY_per_gram", "as_is", "ready", _EVDS_URL,
     "2026-06 kaynakta bos; ileri doldurma yapilmadi, NULL olarak kalir."),
    ("evds.bist_gold_close.try_per_gram", "evds", "TP.ALTINPIYASA.KAP05", "BIST altin kapanis (TL/gram)", "full_v1.evds_bist_gold_monthly", "bist_gold_close_try_per_gram", "rate", "TRY_per_gram", "mean", "comparison_only", _EVDS_URL,
     "Yalnizca 2026-07 ve 2026-08 var; PDF karsilastirma penceresi icin cekildi, zaman serisi analizine yetmez."),
    # --- TCMB policy rate ---
    ("tcmb.policy_rate.one_week_repo", "tcmb", "1HaftaRepo", "TCMB 1 hafta repo politika faizi (ay sonu gecerli)", "full_v1.tcmb_policy_rate_monthly", "one_week_repo_rate_percent", "rate", "percent", "as_is", "ready", _TCMB_URL,
     "Resmi karar tablosundan ay sonuna tasindi. Agirlikli ortalama fonlama maliyeti DEGILDIR; evds.policy_rate.reference hala needs_definition_check."),
    # --- FinTurk panels: province x quarter, thousand TRY ---
    ("finturk.credits.total_cash", "bddk", "FinTurk/1", "Il bazinda toplam nakdi krediler", "full_v1.finturk_credits", "toplam_nakdi_krediler", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL,
     "BIN TL. BDDK aylik serileri MILYON TL; birlestirmeden once olcek cevrilmeli."),
    ("finturk.credits.cash", "bddk", "FinTurk/1", "Il bazinda nakdi krediler", "full_v1.finturk_credits", "nakdi_krediler", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.credits.npl", "bddk", "FinTurk/1", "Il bazinda takipteki alacaklar", "full_v1.finturk_credits", "takipteki_alacaklar", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.credits.non_cash", "bddk", "FinTurk/1", "Il bazinda gayrinakdi krediler", "full_v1.finturk_credits", "gayrinakdi_krediler", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.deposits.total", "bddk", "FinTurk/2", "Il bazinda toplam mevduat", "full_v1.finturk_deposits", "toplam_mevduat", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.deposits.savings", "bddk", "FinTurk/2", "Il bazinda tasarruf mevduati", "full_v1.finturk_deposits", "tasarruf_mevduati", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.deposits.savings_try", "bddk", "FinTurk/2", "Il bazinda tasarruf mevduati (TL)", "full_v1.finturk_deposits", "tasarruf_mevduati_tl", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.deposits.savings_fx", "bddk", "FinTurk/2", "Il bazinda tasarruf mevduati (DTH)", "full_v1.finturk_deposits", "tasarruf_mevduati_dth", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.gold.deposits_total", "bddk", "FinTurk/4", "Il bazinda toplam altin mevduati", "full_v1.finturk_gold", "toplam_altin_mevduati", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.gold.loans", "bddk", "FinTurk/4", "Il bazinda altin kredileri", "full_v1.finturk_gold", "altin_kredileri", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.branches.domestic_count", "bddk", "FinTurk/6", "Il bazinda yurtici sube sayisi", "full_v1.finturk_population_branches", "yurtici_sube_sayisi", "stock", "count", "as_is", "ready", _FINTURK_URL,
     "Bu dosyada YURT DISI satiri yok (81 il); kredi/mevduat panelleri 82 satirlidir. Birlestirme ic birlestirme olmalidir."),
    ("finturk.branches.population_per_branch", "bddk", "FinTurk/6", "Il bazinda subeye dusen nufus", "full_v1.finturk_population_branches", "subeye_dusen_nufus", "ratio", "count", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.per_capita.cash_credit", "bddk", "FinTurk/6", "Il bazinda kisi basi nakdi kredi", "full_v1.finturk_population_branches", "kisi_basi_nakdi_kredi", "ratio", "TRY", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.per_capita.total_deposits", "bddk", "FinTurk/6", "Il bazinda kisi basi toplam mevduat", "full_v1.finturk_population_branches", "kisi_basi_toplam_mevduat", "ratio", "TRY", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.sectoral.tourism", "bddk", "FinTurk/7", "Il bazinda turizm kredileri", "full_v1.finturk_sectoral_credits", "turizm", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.sectoral.agriculture", "bddk", "FinTurk/7", "Il bazinda ziraat ve balikcilik kredileri", "full_v1.finturk_sectoral_credits", "ziraat_ve_balikcilik", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.sectoral.construction", "bddk", "FinTurk/7", "Il bazinda insaat kredileri", "full_v1.finturk_sectoral_credits", "insaat", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.sectoral.energy", "bddk", "FinTurk/7", "Il bazinda enerji kredileri", "full_v1.finturk_sectoral_credits", "enerji", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
    ("finturk.sectoral.textile", "bddk", "FinTurk/7", "Il bazinda tekstil kredileri", "full_v1.finturk_sectoral_credits", "tekstil_ve_tekstil_urunleri", "stock", "TRY_thousand", "as_is", "ready", _FINTURK_URL, ""),
)

# Series already registered in the day1 registry keep that registration and are
# only given a binding. Re-registering them here would create a second row for
# one id and make "which registration is binding?" a live question.
DAY1_BINDINGS: tuple[tuple[str, str, str], ...] = (
    ("bddk.housing_loans.total", "day1.p0_monthly", "housing_loans_total_try_million"),
    ("bddk.consumer_loans.total", "day1.p0_monthly", "consumer_loans_total_try_million"),
    ("evds.cpi", "day1.p0_monthly", "cpi_2025_100"),
    ("evds.housing_price_index", "day1.p0_monthly", "housing_price_index"),
    ("evds.housing_sales.total", "day1.p0_monthly", "housing_sales_total_count"),
    ("evds.housing_sales.mortgaged", "day1.p0_monthly", "housing_sales_mortgaged_count"),
)

# Day-1-registered series whose values are read from a medallion Gold snapshot
# instead of the day-1 package. The registration (unit, rule, coverage) stays
# day 1's; only where the numbers come from moves. The Gold equals the day-1
# column month for month (`tests/test_medallion_evds_rate.py`).
GOLD_BINDINGS: tuple[tuple[str, str, str], ...] = (
    ("evds.housing_loan_rate", "gold.evds_housing_loan_rate", "housing_loan_rate_percent"),
)

# Where a converted series can be recomputed from, at the frequency it was
# converted *from*. A series whose `aggregation_rule` is not `as_is` reached its
# monthly value by a rule someone chose, and nothing so far could check that the
# chosen rule is the rule that ran.
#
# Only two entries, and that is the honest size of it. The rule is provable only
# when the finer-grained source is in this repository: both BDDK series were
# aggregated last-observation from the weekly bulletin, which day1 packaged.
# `evds.housing_loan_rate` is a `mean` of weekly rates whose weekly source was
# never packaged, so its rule stays NOT_TESTABLE rather than quietly assumed.
RECOMPUTE_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("bddk.housing_loans.total", "day1.bddk_weekly", "housing_loans_total_try_million"),
    ("bddk.consumer_loans.total", "day1.bddk_weekly", "consumer_loans_total_try_million"),
)

_GENERATED = "# Generated by scripts/build_catalog_bindings.py -- edit that file, not this one.\n"


def _grain_of(dataset_id: str) -> str:
    for row in DATASETS:
        if row[0] == dataset_id:
            return row[5]
    raise SystemExit(f"Bilinmeyen dataset: {dataset_id}")


def _dataset_row(dataset_id: str) -> tuple[str, ...]:
    for row in DATASETS:
        if row[0] == dataset_id:
            return row
    raise SystemExit(f"Bilinmeyen dataset: {dataset_id}")


def _periods_of(row: dict[str, str], encoding: str, columns: list[str]) -> str:
    """Canonical `YYYY-MM` (or `YYYY-MM-DD`) key for one stored row."""

    if encoding == "year_month_pair":
        return f"{int(row[columns[0]]):04d}-{int(row[columns[1]]):02d}"
    value = (row[columns[0]] or "").strip()
    return value[:7] if encoding == "iso_date" and len(value) > 7 else value


def _coverage(dataset_id: str, column: str) -> tuple[str, str]:
    """Months this column actually carries a value for.

    Computed from the bytes rather than declared, so a column that stops early
    registers the shorter coverage. `evds.gram_gold.try` is the live case: the
    2026-06 cell is empty at source and was deliberately not forward-filled, so
    its coverage must end at 2026-05 or `resolve_series` would happily bind a
    period the series cannot answer.
    """

    _did, relative, _kind, encoding, period_columns, *_ = _dataset_row(dataset_id)
    columns = period_columns.split("|")
    with (REPO / relative).open("r", encoding="utf-8-sig", newline="") as handle:
        periods = sorted(
            _periods_of(row, encoding, columns)
            for row in csv.DictReader(handle)
            if (row.get(column) or "").strip() != ""
        )
    if not periods:
        raise SystemExit(f"{dataset_id}.{column}: hicbir satirda deger yok")
    return periods[0], periods[-1]


def _write(path: Path, note: str, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(_GENERATED)
        handle.write(note)
        handle.write("#\n")
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    print(f"  {path.relative_to(REPO).as_posix()}: {len(rows)} satir")


def main() -> None:
    CATALOG.mkdir(parents=True, exist_ok=True)
    for row in DATASETS:
        if not (REPO / row[1]).is_file():
            raise SystemExit(f"Kayitli dosya yok: {row[1]}")

    _write(
        CATALOG / "datasets.csv",
        "# Shape of each reviewed file. No content hash here on purpose: integrity is\n"
        "# checked against the package's own checksums file, and the snapshot id is\n"
        "# computed from the bytes actually read, so there is one source of truth.\n",
        ["dataset_id", "relative_path", "kind", "period_encoding", "period_columns",
         "period_grain", "entity_column", "aggregate_entities"],
        [list(row) for row in DATASETS],
    )

    _write(
        CATALOG / "series_registry_full_v1.csv",
        "# Registrations for data/handoff/agent_questions_full_v1, derived from that\n"
        "# package's source_manifest.json and README.md. The day1 registry is the data\n"
        "# team's and is never written here.\n",
        ["series_id", "source", "official_series_code", "series_name", "target_frequency",
         "unit", "stock_or_flow", "cumulation", "reset_frequency",
         "requires_prior_period", "aggregation_rule", "status", "start_date", "end_date",
         "trust", "source_url", "notes"],
        [
            [sid, src, code, name, _grain_of(dsid), unit, mtype,
             "none", "none", "false", agg, status,
             *_coverage(dsid, col), "verified", url, notes]
            for sid, src, code, name, dsid, col, mtype, unit, agg, status, url, notes in CURATION
        ],
    )

    recompute = {sid: (dsid, col) for sid, dsid, col in RECOMPUTE_SOURCES}
    known_datasets = {row[0] for row in DATASETS}
    for sid, (dsid, _col) in recompute.items():
        if dsid not in known_datasets:
            raise SystemExit(f"{sid}: yeniden hesap veri kumesi kayitli degil: {dsid}")

    def _binding(sid: str, dsid: str, col: str, note: str) -> list[str]:
        finer_dataset, finer_column = recompute.get(sid, ("", ""))
        return [sid, dsid, col, finer_dataset, finer_column, note]

    bindings = [_binding(row[0], row[4], row[5], "") for row in CURATION]
    bindings += [
        _binding(sid, dsid, col, "day1 kaydina bagli")
        for sid, dsid, col in DAY1_BINDINGS
    ]
    bindings += [
        _binding(sid, dsid, col, "medallion gold (calendar_month_mean@1)")
        for sid, dsid, col in GOLD_BINDINGS
    ]
    _write(
        CATALOG / "series_bindings.csv",
        "# series_id -> (dataset, column). The only place this link is written down.\n"
        "# recompute_* names the finer-grained pair the aggregation rule can be\n"
        "# replayed from, and is empty when that source is not in this repository.\n",
        ["series_id", "dataset_id", "column", "recompute_dataset_id",
         "recompute_column", "notes"],
        sorted(bindings),
    )


if __name__ == "__main__":
    main()
