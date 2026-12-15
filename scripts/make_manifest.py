"""Writes data/manifest.json: which circulars are in the corpus and how they
relate. Edit the lists below, not the JSON.

The supersedes / amends links were set by hand after reading each circular's
own text (RBI's November 2025 consolidated directions list what they repeal in
an annex; SEBI master circulars say which earlier master circular they
replace). scripts/check_lineage.py re-checks them against the text.
"""
import json
from pathlib import Path

RBI = "https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id={}&Mode=0"
S = "https://www.sebi.gov.in/legal/"

KYC_OLD = ["rbi-kyc-md-2016", "rbi-kyc-amd-2023-apr", "rbi-kyc-wire-2023", "rbi-kyc-amd-2023-oct",
           "rbi-kyc-amd-2024-jan", "rbi-kyc-amd-2024-nov", "rbi-kyc-periodic-2025",
           "rbi-kyc-amd-2025-jun", "rbi-kyc-amd-2025-aug"]

# id, short name, full title, date, source url, supersedes, amends, topic
RBI_DOCS = [
    ("rbi-kyc-md-2016", "RBI KYC Master Direction 2016", "Master Direction - Know Your Customer (KYC) Direction, 2016 (updated as on August 14, 2025)", "2016-02-25",
     "https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=11566", [], [], "kyc"),
    ("rbi-kyc-amd-2023-apr", "RBI KYC amendment (Apr 2023)", "Amendment to the Master Direction (MD) on KYC", "2023-04-28", RBI.format(12497), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-wire-2023", "RBI KYC amendment on wire transfers (May 2023)", "Amendment to the Master Direction (MD) on KYC - Instructions on Wire Transfer", "2023-05-04", RBI.format(12498), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-amd-2023-oct", "RBI KYC amendment (Oct 2023)", "Amendment to the Master Direction (MD) on KYC", "2023-10-17", RBI.format(12549), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-amd-2024-jan", "RBI KYC amendment (Jan 2024)", "Amendment to the Master Direction (MD) on KYC", "2024-01-04", RBI.format(12593), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-amd-2024-nov", "RBI KYC amendment (Nov 2024)", "Amendment to the Master Direction - Know Your Customer (KYC) Direction, 2016", "2024-11-06", RBI.format(12746), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-periodic-2025", "RBI periodic KYC updation circular (Jun 2025)", "Updation/ Periodic Updation of KYC - Revised Instructions", "2025-06-12", RBI.format(12865), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-amd-2025-jun", "RBI KYC Amendment Directions (Jun 2025)", "Reserve Bank of India (Know Your Customer (KYC)) (Amendment) Directions, 2025", "2025-06-12", RBI.format(12866), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-amd-2025-aug", "RBI KYC 2nd Amendment Directions (Aug 2025)", "Reserve Bank of India (Know Your Customer (KYC)) (2nd Amendment) Directions, 2025", "2025-08-14", RBI.format(12893), [], ["rbi-kyc-md-2016"], "kyc"),
    ("rbi-kyc-cb-2025", "RBI KYC Directions 2025 (Commercial Banks)", "Reserve Bank of India (Commercial Banks - Know Your Customer) Directions, 2025", "2025-11-28", RBI.format(13141), KYC_OLD, [], "kyc"),
    ("rbi-kyc-compliance-2025", "RBI circular on compliance with KYC norms (Nov 2025)", "Compliance with Know Your Customer (KYC) norms", "2025-11-28", RBI.format(13169), [], [], "kyc"),
    ("rbi-kyc-cb-amd-2025-dec", "RBI KYC Amendment Directions (Dec 2025)", "Reserve Bank of India (Commercial Banks - Know Your Customer) Amendment Directions, 2025", "2025-12-29", RBI.format(13242), [], ["rbi-kyc-cb-2025"], "kyc"),
    ("rbi-kyc-cb-amd-2026-sep", "RBI KYC Amendment Directions (Sep 2026)", "Reserve Bank of India (Commercial Banks - Know Your Customer) Amendment Directions, 2026", "2026-09-18", RBI.format(13699), [], ["rbi-kyc-cb-2025"], "kyc"),
    ("rbi-kyc-cb-amd-2026-nov", "RBI KYC Second Amendment Directions (Nov 2026)", "Reserve Bank of India (Commercial Banks - Know Your Customer) Second Amendment Directions, 2026", "2026-11-27", RBI.format(13763), [], ["rbi-kyc-cb-2025"], "kyc"),
    ("rbi-kyc-pb-amd-2026", "RBI KYC Amendment Directions for Payments Banks (Nov 2026)", "Reserve Bank of India (Payment Banks - Know Your Customer) Amendment Directions, 2026", "2026-11-27", RBI.format(13768), [], [], "kyc"),
    ("rbi-dl-2022", "RBI Guidelines on Digital Lending 2022", "Guidelines on Digital Lending", "2022-09-02", RBI.format(12382), [], [], "digital-lending"),
    ("rbi-dlg-2023", "RBI Default Loss Guarantee guidelines 2023", "Guidelines on Default Loss Guarantee (DLG) in Digital Lending", "2023-06-08", RBI.format(12514), [], [], "digital-lending"),
    ("rbi-dl-2025", "RBI Digital Lending Directions 2025", "Reserve Bank of India (Digital Lending) Directions, 2025", "2025-05-08", RBI.format(12848), ["rbi-dl-2022", "rbi-dlg-2023"], [], "digital-lending"),
    ("rbi-frm-md-2024", "RBI Fraud Risk Management Master Directions 2024", "Master Directions on Fraud Risk Management in Commercial Banks (including Regional Rural Banks) and All India Financial Institutions", "2024-07-15", RBI.format(12702), [], [], "fraud"),
    ("rbi-frm-cb-2026", "RBI Fraud Risk Management Directions 2026 (Commercial Banks)", "Reserve Bank of India (Commercial Banks - Fraud Risk Management) Directions, 2026", "2026-07-31", RBI.format(13641), ["rbi-frm-md-2024"], [], "fraud"),
    ("rbi-fraud-calls-2025", "RBI circular on frauds via voice calls and SMS (Jan 2025)", "Prevention of financial frauds perpetrated using voice calls and SMS - Regulatory prescriptions and Institutional Safeguards", "2025-01-17", RBI.format(12770), [], [], "fraud"),
    ("rbi-io-md-2023", "RBI Internal Ombudsman Master Direction 2023", "Master Direction - Reserve Bank of India (Internal Ombudsman for Regulated Entities) Directions, 2023", "2023-12-29", RBI.format(12586), [], [], "grievance"),
    ("rbi-io-cb-2026", "RBI Internal Ombudsman Directions 2026 (Commercial Banks)", "Reserve Bank of India (Commercial Banks - Internal Ombudsman) Directions, 2026", "2026-01-14", RBI.format(13271), ["rbi-io-md-2023"], [], "grievance"),
    ("rbi-auth-2025", "RBI Authentication Directions 2025", "Reserve Bank of India (Authentication mechanisms for digital payment transactions) Directions, 2025", "2025-09-25", RBI.format(12898), [], [], "payments"),
    ("rbi-penal-2023", "RBI circular on penal charges in loan accounts (Aug 2023)", "Fair Lending Practice - Penal Charges in Loan Accounts", "2023-08-18", RBI.format(12527), [], [], "lending"),
    ("rbi-inoperative-2024", "RBI inoperative accounts circular (Jan 2024)", "Inoperative Accounts / Unclaimed Deposits in Banks - Revised Instructions", "2024-01-01", RBI.format(12589), [], [], "deposits"),
    ("rbi-inoperative-amd-2025", "RBI inoperative accounts amendment (Jun 2025)", "Inoperative Accounts/ Unclaimed Deposits in Banks - Revised Instructions (Amendment) 2025", "2025-06-12", RBI.format(12864), [], ["rbi-inoperative-2024"], "deposits"),
    ("rbi-pso-cyber-2024", "RBI Cyber Resilience Master Directions for PSOs 2024", "Master Directions on Cyber Resilience and Digital Payment Security Controls for non-bank Payment System Operators", "2024-07-30", RBI.format(12715), [], [], "cyber"),
    ("rbi-pso-cyber-2026", "RBI Cyber Resilience Master Directions for PSOs (Nov 2026)", "Master Directions on Cyber Resilience and Digital Payment Security Controls for non-bank Payment System Operators (November 2026)", "2026-11-05", RBI.format(13751), ["rbi-pso-cyber-2024"], [], "cyber"),
    ("rbi-raai-2026", "RBI RAAI Guidance 2026", "Guidance on Responsible Adoption of Artificial Intelligence (RAAI Guidance) in the Financial Sector, 2026", "2026-12-10", RBI.format(13782), [], [], "ai"),
    ("rbi-recovery-2022", "RBI circular on recovery agents (Aug 2022)", "Outsourcing of Financial Services - Responsibilities of regulated entities employing Recovery Agents", "2022-08-12", RBI.format(12378), [], [], "lending"),
]

SEBI_DOCS = [
    ("sebi-kyc-mc-2023", "SEBI KYC Master Circular 2023", "Master Circular on Know Your Client (KYC) norms for the securities market", "2023-10-12",
     S + "master-circulars/oct-2023/master-circular-on-know-your-client-kyc-norms-for-the-securities-market_77945.html", [], [], "kyc"),
    ("sebi-kra-2026", "SEBI circular on KRA client on-boarding (Nov 2026)", "Simplification of client on-boarding and rationalisation of risk management framework at KYC Registration Agencies", "2026-11-25",
     S + "circulars/nov-2026/simplification-of-client-on-boarding-and-rationalisation-of-risk-management-framework-at-kyc-registration-agencies_105839.html", [], ["sebi-kyc-mc-2023"], "kyc"),
    ("sebi-proi-kyc-2026", "SEBI circular on KYC for PROI clients (Nov 2026)", "Review of Know Your Client process for individual Person Resident Outside India clients", "2026-11-04",
     S + "circulars/nov-2026/review-of-know-your-client-process-for-individual-person-resident-outside-india-clients_105603.html", [], ["sebi-kyc-mc-2023"], "kyc"),
    ("sebi-fpi-kyc-2026", "SEBI circular on KYC review periodicity for FPIs (Oct 2026)", "Rationalisation of periodicity of KYC review for FPIs", "2026-10-30",
     S + "circulars/oct-2026/rationalisation-of-periodicity-of-kyc-review-for-fpis_105504.html", [], [], "kyc"),
    ("sebi-fatca-2026", "SEBI circular on FATCA/CRS reporting (Nov 2026)", "Reporting requirement under FATCA and CRS revised through Income Tax Act, 2025 read with Income Tax Rules, 2026", "2026-11-11",
     S + "circulars/nov-2026/reporting-requirement-under-foreign-account-tax-compliance-act-fatca-and-common-reporting-standard-crs-revised-through-income-tax-act-2025-read-with-income-tax-rules-2026_105705.html", [], [], "kyc"),
    ("sebi-ia-mc-2025", "SEBI Investment Advisers Master Circular 2025", "Master Circular for Investment Advisers", "2025-06-27", S + "master-circulars/jun-2025/master-circular-for-investment-advisers_94821.html", [], [], "intermediaries"),
    ("sebi-ia-mc-2026", "SEBI Investment Advisers Master Circular 2026", "Master Circular for Investment Advisers", "2026-02-06", S + "master-circulars/feb-2026/master-circular-for-investment-advisers_99569.html", ["sebi-ia-mc-2025"], [], "intermediaries"),
    ("sebi-ra-mc-2025", "SEBI Research Analysts Master Circular 2025", "Master Circular for Research Analysts", "2025-06-27", S + "master-circulars/jun-2025/master-circular-for-research-analysts_94840.html", [], [], "intermediaries"),
    ("sebi-ra-mc-2026", "SEBI Research Analysts Master Circular 2026", "Master Circular for Research Analysts", "2026-02-06", S + "master-circulars/feb-2026/master-circular-for-research-analysts_99571.html", ["sebi-ra-mc-2025"], [], "intermediaries"),
    ("sebi-ra-calls-2026", "SEBI circular on RA call records (Oct 2026)", "Review of regulatory requirement for maintenance of call records of institutional clients by Research Analysts or Research Entities", "2026-10-23",
     S + "circulars/oct-2026/review-of-regulatory-requirement-for-maintenance-of-call-records-of-institutional-clients-by-research-analysts-or-research-entities_105400.html", [], ["sebi-ra-mc-2026"], "intermediaries"),
    ("sebi-ai-2026", "SEBI circular on accredited investors (Nov 2026)", "Review of the framework for Accredited Investors", "2026-11-05",
     S + "circulars/nov-2026/review-of-the-framework-for-accredited-investors_105618.html", [], [], "investors"),
    ("sebi-mii-bcp-2026", "SEBI circular on MII BCP and DR (Dec 2026)", "Additional measures to strengthen Business Continuity Plan (BCP) and Disaster Recovery (DR) of Market Infrastructure Institutions (MIIs)", "2026-12-03",
     S + "circulars/dec-2026/additional-measures-to-strengthen-business-continuity-plan-bcp-and-disaster-recovery-dr-of-market-infrastructure-institutions-miis-_83903.html", [], [], "cyber"),
    ("sebi-mii-techgov-2026", "SEBI circular on tech governance of MII subsidiaries (Dec 2026)", "Technology Governance framework of Subsidiaries of Market Infrastructure Institutions (MIIs)", "2026-12-01",
     S + "circulars/dec-2026/technology-governance-framework-of-subsidiaries-of-market-infrastructure-institutions-miis-_99682.html", [], [], "cyber"),
    ("sebi-accessibility-2026", "SEBI circular extending digital accessibility timelines (Oct 2026)", "Extension of timeline with respect to compliance of Digital Accessibility Circulars", "2026-10-30",
     S + "circulars/oct-2026/extension-of-timeline-with-respect-to-compliance-of-digital-accessibility-circulars_105523.html", [], [], "accessibility"),
    ("sebi-cra-reporting-2026", "SEBI circular on CRA periodic reporting (Dec 2026)", "Review of Periodic Reporting format for Credit Rating Agencies", "2026-12-15",
     S + "circulars/dec-2026/review-of-periodic-reporting-format-for-credit-rating-agencies_106293.html", [], [], "intermediaries"),
    ("sebi-amc-remuneration-2026", "SEBI circular on AMC executive remuneration disclosures (Dec 2026)", "Rationalisation and harmonisation of disclosures relating to executive remuneration by AMCs", "2026-12-15",
     S + "circulars/dec-2026/rationalisation-and-harmonisation-of-disclosures-relating-to-executive-remuneration-by-amcs_106292.html", [], [], "mutual-funds"),
    ("sebi-commodity-margin-2026", "SEBI circular on commodity derivatives margins (Nov 2026)", "Review of Margin Framework for Commodity Derivatives Segment", "2026-11-17",
     S + "circulars/nov-2026/review-of-margin-framework-for-commodity-derivatives-segment_105799.html", [], [], "markets"),
    ("sebi-mf-netsettle-2026", "SEBI circular on MF net settlement (Nov 2026)", "Framework for net settlement of funds for transactions undertaken by mutual fund schemes in cash market", "2026-11-05",
     S + "circulars/nov-2026/framework-for-net-settlement-of-funds-for-transactions-undertaken-by-mutual-fund-schemes-in-cash-market_105616.html", [], [], "mutual-funds"),
    ("sebi-dt-timeline-2026", "SEBI circular on debenture trustee timelines (Oct 2026)", "Extension of timeline for compliance with terms and conditions by Debenture Trustees for carrying out activities outside the purview of SEBI", "2026-10-27",
     S + "circulars/oct-2026/extension-of-timeline-for-compliance-with-terms-and-conditions-by-debenture-trustees-dts-for-carrying-out-activities-outside-the-purview-of-sebi_105454.html", [], [], "intermediaries"),
]


def rows():
    for reg, docs in (("RBI", RBI_DOCS), ("SEBI", SEBI_DOCS)):
        for did, short, title, date, url, sup, amd, topic in docs:
            ext = "pdf" if reg == "SEBI" else "html"
            yield {"id": did, "regulator": reg, "short": short, "title": title, "date": date,
                   "url": url, "file": f"{did}.{ext}", "topic": topic,
                   "supersedes": sup, "amends": amd}


if __name__ == "__main__":
    out = list(rows())
    ids = {d["id"] for d in out}
    for d in out:
        for x in d["supersedes"] + d["amends"]:
            assert x in ids, f"{d['id']} points at unknown {x}"
    p = Path(__file__).resolve().parent.parent / "data" / "manifest.json"
    p.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(out)} circulars to {p}")
