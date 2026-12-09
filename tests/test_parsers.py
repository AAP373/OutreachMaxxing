"""Parser and mapping tests built from real values found in the source files."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pi.companies import norm_key  # noqa: E402
from pi.parse import branch_families, parse_comp, parse_offers, parse_season, role_family  # noqa: E402


def test_ctc_single_values():
    assert parse_comp("27.5 LPA", "ctc")["point"] == 27.5
    assert parse_comp(5679750.0, "ctc")["point"] == 56.7975          # MIT export: rupees in "CTC (LPA)"
    assert parse_comp("₹1.17 Cr", "ctc")["point"] == 117.0
    assert parse_comp("43.3 LPA (highest overall that year)", "ctc")["point"] == 43.3


def test_ctc_zero_is_not_a_salary():
    r = parse_comp(0.0, "ctc", zero_means_undisclosed=True)
    assert r["point"] is None and r["status"] == "zero_undisclosed"
    r = parse_comp(0.0, "ctc", zero_means_undisclosed=False)
    assert r["point"] is None and r["status"] == "unparsed"


def test_ranges_keep_bounds():
    r = parse_comp("960000-1020000", "ctc")
    assert (r["low"], r["high"], r["point"], r["status"]) == (9.6, 10.2, 9.9, "range")
    r = parse_comp("8L-10L", "ctc")
    assert (r["low"], r["high"]) == (8.0, 10.0)
    r = parse_comp("6.5/8LPA", "ctc")
    assert (r["low"], r["high"], r["status"]) == (6.5, 8.0, "range")


def test_composite_and_prior_year_and_currency():
    r = parse_comp("11 LPA + 3 L Retention Bonus", "ctc")
    assert r["status"] == "composite" and r["point"] == 11.0 and r["components"][0]["label"] == "retention"
    r = parse_comp("Not Announced (Last Year 800000-1000000)", "ctc")
    assert r["point"] is None and (r["prior_low"], r["prior_high"]) == (8.0, 10.0)
    r = parse_comp("5K AED/Month", "stipend")
    assert r["currency"] == "AED" and r["point"] is None and r["low"] == 5000
    assert parse_comp("14+2.5+6.5 esops", "ctc")["status"] == "unparsed"
    assert parse_comp("Depends on his competencies", "ctc")["point"] is None


def test_ug_value_of_alternatives():
    r = parse_comp("6,56,000 (B.E.) / 7,36,000 (M.E./M.Sc./MBA)", "ctc")
    assert r["status"] == "ug_of_alternatives" and r["point"] == 6.56


def test_stipend_units():
    assert parse_comp("₹25K/month", "stipend")["point"] == 25000
    assert parse_comp("1.1LPM", "stipend")["point"] == 110000
    assert parse_comp("38000-42000", "stipend")["point"] == 40000
    assert parse_comp("50", "stipend")["point"] is None      # too small to be rupees/month: not guessed


def test_offers():
    assert parse_offers("Both: 3; Internship: 2")["n"] == 5
    assert parse_offers("Process Pending") is None
    assert parse_offers("Offers Revoked (Originally Five Hired)") is None
    assert parse_offers("21 (More may Follow)")["lower_bound"] is True


def test_seasons():
    assert parse_season("2024-25") == 2025
    assert parse_season("2023-24 (Class 2024)") == 2024
    assert parse_season("2025, 2026") == 2026
    assert parse_season(None) is None


def test_branch_mapping():
    assert branch_families("*")[0] == ["ALL"]
    assert branch_families("Electrical and Electronics Engineering, Electronics and Instrumentation Engineering")[0] == ["ELECTRICAL", "ELECTRONICS"]
    assert branch_families("Computer and Communication Engineering")[0] == ["CS_IT"]
    fams, unm = branch_families("EEC, MEC, ET, COE", "Thapar")
    # EEC (Electrical and Computer) and MEC (Mechatronics) confirmed 9 Dec 2026; ET = Engineering Trainee, not a branch
    assert fams == ["CS_IT", "ELECTRICAL", "MECHANICAL_ALLIED"] and unm == []
    assert branch_families("CE, E&TC", "PICT")[0] == ["CS_IT", "ELECTRONICS"]


def test_role_families():
    assert role_family("Graduate Engineer Trainee") is None          # ambiguous: stays unknown
    assert role_family("Analyst") is None
    assert role_family("SDE Intern") == "Software / SDE"
    assert role_family("Summer Analyst") == "Quant / Trading / Finance"
    assert role_family("Design Verification Intern/Engineer") == "Hardware / VLSI / Embedded"
    assert role_family("Infrastructure and Engineering Development Program Intern") is None


def test_company_keys():
    assert norm_key("JPMorgan Chase & Co.") == norm_key("JPMorganChase")
    assert norm_key("Flextrade 2") == norm_key("Flextrade")
    assert norm_key("Dish Networks") == norm_key("Dish Network")
    assert norm_key("Siemens Healthineers") != norm_key("Siemens Energy")
    assert norm_key("Accenture ASE") != norm_key("Accenture")         # merged only through the evidence-based alias table


def test_pay_bar():
    from pi.model import pay_bar
    tc = {"cs_ctc_lpa": 7, "core_ctc_lpa": 6, "core_borderline_ctc_lpa": 5, "internship_stipend_pm": 30000, "internship_ppo_ctc_lpa": 8}
    base = {"branch_fams": [], "ctc_median": None, "stipend_median": None, "mass_recruiter": False}
    assert pay_bar({**base}, tc) == ("Pay unknown", "Stipend unknown")          # missing pay is never a fail
    assert pay_bar({**base, "ctc_median": 7.5}, tc)[0] == "Meets bar"
    assert pay_bar({**base, "ctc_median": 6.5, "branch_fams": ["CS_IT"]}, tc)[0] == "Below CS bar"
    assert pay_bar({**base, "ctc_median": 6.5, "branch_fams": ["MECHANICAL_ALLIED"]}, tc)[0] == "Meets core bar only"
    assert pay_bar({**base, "ctc_median": 5.5, "branch_fams": ["ALL"]}, tc)[0] == "Borderline (core 5-6 LPA)"
    assert pay_bar({**base, "ctc_median": 12, "mass_recruiter": True}, tc)[0] == "Mass recruiter (ITES/MRC)"
    assert pay_bar({**base, "ctc_median": 9, "stipend_median": 40000}, tc)[1] == "Meets internship bar"
    assert pay_bar({**base, "ctc_median": 6, "stipend_median": 40000}, tc)[1] == "Stipend meets; placement CTC below bar"


def test_mit_hires_from_crm():
    from pi.model import mit_hires_by_batch
    cfg = {"policy": {"mit_complete_batch": 2026}}
    crm = [{"batch": 2026, "hires": 12, "status": "Confirmed"}, {"batch": 2027, "hires": 0, "status": "Confirmed"},
           {"batch": 2025, "hires": 0, "status": "Confirmed"}, {"batch": 2026, "hires": 0, "status": "Prospective"}]
    out, src = mit_hires_by_batch(crm, [], cfg)
    assert out == {2026: 12, 2025: 0}            # 2027 is still running, so its 0 stays unknown
    out, src = mit_hires_by_batch(crm, [{"batch": 2026, "hires": 15}], cfg)
    assert out[2026] == 15 and src[2026] == "placement-office results"


def test_jsearch_employer_match():
    from pi.enrich.jsearch import _employer_matches
    assert _employer_matches("Amazon Development Centre India", "amazon", None, None)
    assert _employer_matches("Walmart Global Tech India", "walmart", None, None)
    assert not _employer_matches("Ola Electric", "ola", None, None)        # short keys need an exact match
    assert _employer_matches("Zomato Ltd", "eternal", "zomato.com", "https://www.zomato.com")
