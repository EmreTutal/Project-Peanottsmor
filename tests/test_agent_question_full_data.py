import csv
import hashlib
import importlib.util
import json
import threading
from pathlib import Path
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data" / "handoff" / "agent_questions_full_v1"


def read_csv(name: str) -> list[dict[str, str]]:
    with (PACKAGE / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_all_21_questions_have_data_or_intended_guardrail() -> None:
    coverage = json.loads((PACKAGE / "question_coverage.json").read_text(encoding="utf-8"))
    assert coverage["summary"] == {
        "question_count": 21,
        "data_ready": 19,
        "guardrail_ready": 2,
        "missing": 0,
    }
    assert [item["id"] for item in coverage["questions"]] == [f"Q{i:02d}" for i in range(1, 22)]
    assert {item["data_status"] for item in coverage["questions"]} == {"data_ready", "guardrail_ready"}
    assert {item["id"] for item in coverage["questions"] if item["data_status"] == "guardrail_ready"} == {"Q17", "Q20"}
    for question in coverage["questions"]:
        for relative in question["files"]:
            assert (PACKAGE / relative).resolve().exists(), (question["id"], relative)


def test_monthly_and_weekly_core_coverage() -> None:
    monthly = read_csv("bddk_monthly.csv")
    evds = read_csv("evds_monthly.csv")
    policy = read_csv("tcmb_policy_rate_monthly.csv")
    weekly = read_csv("bddk_weekly.csv")
    usd = read_csv("evds_usd_weekly.csv")
    assert len(monthly) == len(evds) == len(policy) == 66
    assert monthly[0]["month_start"] == "2021-01-01"
    assert monthly[-1]["month_start"] == "2026-06-01"
    assert [row["month_start"][:7] for row in monthly] == [row["month"] for row in evds]
    assert len(weekly) == len(usd) == 286
    assert [row["observation_date"] for row in weekly] == [row["observation_date"] for row in usd]
    for row in monthly:
        assert all(value != "" for value in row.values())
    for row in weekly:
        assert all(value != "" for value in row.values())
    assert evds[-1]["gram_gold_try"] == ""
    assert all(row["one_week_repo_rate_percent"] for row in policy)
    assert {
        "consumer_loans_total_month_end_try_million",
        "total_credit_try_million",
        "total_deposits_try_million",
        "fx_deposits_try_million",
        "housing_loans_try_million",
        "vehicle_loans_try_million",
        "personal_loans_try_million",
        "individual_credit_cards_try_million",
        "sme_loans_try_million",
        "nonperforming_loans_try_million",
        "securities_try_million",
        "total_assets_try_million",
    }.issubset(monthly[0])

    for row in monthly:
        direct = float(row["consumer_loans_total_month_end_try_million"])
        components = sum(
            float(row[column])
            for column in (
                "housing_loans_try_million",
                "vehicle_loans_try_million",
                "personal_loans_try_million",
            )
        )
        assert abs(components - direct) <= 1.0


def test_finturk_has_all_22_quarters() -> None:
    expected = {
        "finturk_credits.csv": 1804,
        "finturk_deposits.csv": 1804,
        "finturk_sectoral_credits.csv": 1804,
        "finturk_population_branches.csv": 1782,
        "finturk_gold.csv": 1804,
    }
    for name, count in expected.items():
        rows = read_csv(name)
        assert len(rows) == count
        assert len({(row["yil"], row["ay"]) for row in rows}) == 22
    assert {"toplam_nakdi_krediler"}.issubset(read_csv("finturk_credits.csv")[0])
    assert {"toplam_mevduat"}.issubset(read_csv("finturk_deposits.csv")[0])
    assert {"turizm", "ziraat_ve_balikcilik"}.issubset(read_csv("finturk_sectoral_credits.csv")[0])
    assert {"kisi_basi_nakdi_kredi", "kisi_basi_toplam_mevduat"}.issubset(read_csv("finturk_population_branches.csv")[0])
    assert {"toplam_altin_mevduati"}.issubset(read_csv("finturk_gold.csv")[0])


def test_external_fixtures_are_concrete() -> None:
    cases = json.loads((ROOT / "tests" / "fixtures" / "agent_questions_v1.json").read_text(encoding="utf-8"))["cases"]
    questions = {case["id"]: case["question_tr"] for case in cases}
    assert "{{" not in questions["Q17"]
    assert "GelismisExceleAktar" in questions["Q17"]
    assert "{{" not in questions["Q19"]
    assert (
        "https://raw.githubusercontent.com/EmreTutal/peanottsmor-q19-fixture/main/q19_total_credit.png"
        in questions["Q19"]
    )
    image = ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png"
    assert image.exists() and image.stat().st_size > 10_000


def test_local_http_server_serves_q19_fixture() -> None:
    module_path = ROOT / "scripts" / "serve_agent_question_fixtures.py"
    spec = importlib.util.spec_from_file_location("serve_agent_question_fixtures", module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    server = module.build_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urlopen(f"http://127.0.0.1:{port}/q19_total_credit.png", timeout=5) as response:
            payload = response.read()
            assert response.status == 200
            assert response.headers.get_content_type() == "image/png"
            assert payload == (ROOT / "tests" / "fixtures" / "web" / "q19_total_credit.png").read_bytes()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_q18_latest_period_has_matching_evds_gold_window() -> None:
    monthly = read_csv("bist_gold_transactions_2026_monthly.csv")
    gold = read_csv("evds_bist_gold_monthly_latest.csv")
    assert [row["month"] for row in monthly][-2:] == ["2026-07", "2026-08"]
    assert [row["month"] for row in gold] == ["2026-07", "2026-08"]
    assert int(monthly[-1]["total_amount_kg"]) == 18_696
    assert float(gold[-1]["bist_gold_close_try_per_gram"]) == 7_150.0


def test_checksums_cover_every_csv() -> None:
    entries = {}
    for line in (PACKAGE / "checksums.sha256").read_text(encoding="utf-8").splitlines():
        digest, relative = line.split("  ", 1)
        entries[relative] = digest
    csv_paths = sorted(PACKAGE.glob("*.csv"))
    assert set(entries) == {path.relative_to(ROOT).as_posix() for path in csv_paths}
    for path in csv_paths:
        assert entries[path.relative_to(ROOT).as_posix()] == hashlib.sha256(path.read_bytes()).hexdigest()
