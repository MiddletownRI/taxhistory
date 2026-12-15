#!/usr/bin/env python3
"""Build data/parcels.json for taxhistory.middletownri.gov.

Inputs
  source/wix-properties-2012-2023.csv   The original Wix export (2012-2023). Never edited.
  source/assessor/*.csv                 Additional years from the Tax Assessor (any number of files).

Assessor CSV format (one row per parcel per year; header names are flexible, case-insensitive):
  AccountNumber, Year, Assessment, GrossTax          required
  Name, StreetLocation, Plat, Lot                    optional - used to update the owner/address shown,
                                                     and required to add a parcel that is not on file yet

Rows are matched to parcels by AccountNumber, then by Plat + Lot.
The owner name and address shown on the site come from the newest year that has them.

Usage:  python tools/build.py           (writes data/parcels.json and prints a summary)
        python tools/build.py --check   (validates only; exits 1 if any row could not be used)
"""
import csv, glob, json, os, re, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIX = os.path.join(ROOT, "source", "wix-properties-2012-2023.csv")
ASSESSOR_GLOB = os.path.join(ROOT, "source", "assessor", "*.csv")
OUT = os.path.join(ROOT, "data", "parcels.json")

ALIASES = {
    "account": ["accountnumber", "account", "acct", "acctno", "accountno", "account#"],
    "year": ["year", "taxyear", "fiscalyear", "assessmentyear", "rollyear"],
    "assess": ["assessment", "assessedvalue", "totalassessment", "assessed", "totalvalue", "netassessment"],
    "tax": ["grosstax", "tax", "totaltax", "taxamount"],
    "name": ["name", "owner", "ownername", "owners"],
    "street": ["streetlocation", "address", "location", "propertyaddress", "streetaddress"],
    "plat": ["plat", "mapblock", "map", "map/block"],
    "lot": ["lot", "lotunit", "lot/unit"],
}


def norm_header(h):
    return re.sub(r"[^a-z0-9/#]", "", (h or "").lower())


def money(v):
    v = (v or "").strip().replace("$", "").replace(",", "")
    if v in ("", "-"):
        return None
    try:
        return float(v)
    except ValueError:
        raise ValueError(f"not a number: {v!r}")


def clean_text(v):
    v = re.sub(r"\s+", " ", (v or "").strip())
    return "" if v.startswith("#") and v.endswith("?") else v  # Excel errors like #NAME?


def key_pl(plat, lot):
    return (str(plat).strip().upper(), str(lot).strip().upper())


def main():
    check_only = "--check" in sys.argv
    parcels = {}  # account -> dict
    problems = []

    # ---- 1. Wix baseline ------------------------------------------------------
    with open(WIX, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    year_cols = {}
    for c in rows[0].keys():
        m = re.match(r"(20\d\d)\s*(ASSESSMENT|Assess)", c)
        if m:
            year_cols.setdefault(int(m.group(1)), {})["assess"] = c
        m = re.match(r"(20\d\d)\s*(GROSS TAX|GrossTax)", c)
        if m:
            year_cols.setdefault(int(m.group(1)), {})["tax"] = c
    for r in rows:
        acct = r["AccountNumber"].strip()
        p = parcels[acct] = {
            "acct": acct, "name": clean_text(r["NAME"]), "street": clean_text(r["StreetLocation"]),
            "plat": r["Map/Block"].strip(), "lot": r["Lot/Unit"].strip(), "src_year": 2023, "years": {},
        }
        for y, cols in year_cols.items():
            a, t = money(r[cols["assess"]]), money(r[cols["tax"]])
            if a is not None or t is not None:
                p["years"][y] = [a, t]

    by_pl = {key_pl(p["plat"], p["lot"]): p for p in parcels.values()}

    # ---- 2. Assessor files ----------------------------------------------------
    added = updated = 0
    for path in sorted(glob.glob(ASSESSOR_GLOB)):
        fname = os.path.basename(path)
        with open(path, encoding="utf-8-sig", newline="") as f:
            rdr = csv.DictReader(f)
            hmap = {}
            for h in rdr.fieldnames or []:
                nh = norm_header(h)
                for k, al in ALIASES.items():
                    if nh in al and k not in hmap:
                        hmap[k] = h
            missing = [k for k in ("year", "assess", "tax") if k not in hmap]
            if missing or ("account" not in hmap and not ("plat" in hmap and "lot" in hmap)):
                problems.append(f"{fname}: missing column(s) {missing or ['AccountNumber or Plat+Lot']}; "
                                f"found {rdr.fieldnames}")
                continue
            for i, r in enumerate(rdr, start=2):
                g = lambda k: (r.get(hmap[k]) or "").strip() if k in hmap else ""
                try:
                    year = int(float(g("year")))
                    a, t = money(g("assess")), money(g("tax"))
                except ValueError as e:
                    problems.append(f"{fname} line {i}: {e}")
                    continue
                p = parcels.get(g("account")) if g("account") else None
                if p is None and g("plat") and g("lot"):
                    p = by_pl.get(key_pl(g("plat"), g("lot")))
                if p is None:
                    if g("account") and g("name") and g("street") and g("plat") and g("lot"):
                        p = parcels[g("account")] = {"acct": g("account"), "name": "", "street": "",
                                                     "plat": g("plat"), "lot": g("lot"), "src_year": 0, "years": {}}
                        by_pl[key_pl(p["plat"], p["lot"])] = p
                        added += 1
                    else:
                        problems.append(f"{fname} line {i}: no parcel matches account {g('account')!r} "
                                        f"/ plat {g('plat')!r} lot {g('lot')!r}, and the row lacks the "
                                        f"name/address/plat/lot needed to add it")
                        continue
                p["years"][year] = [a, t]
                updated += 1
                if year >= p["src_year"]:
                    if clean_text(g("name")):
                        p["name"] = clean_text(g("name"))
                    if clean_text(g("street")):
                        p["street"] = clean_text(g("street"))
                    if g("plat") and g("lot"):
                        p["plat"], p["lot"] = g("plat"), g("lot")
                    p["src_year"] = year

    for p in parcels.values():
        if not p["street"]:
            problems.append(f"Wix data: {p['acct']} (Plat {p['plat']} Lot {p['lot']}) has no usable address")

    # ---- 3. Output -------------------------------------------------------------
    years = sorted({y for p in parcels.values() for y in p["years"]})
    out_rows = []
    for p in sorted(parcels.values(), key=lambda p: p["acct"]):
        assess = [p["years"].get(y, [None, None])[0] for y in years]
        tax = [p["years"].get(y, [None, None])[1] for y in years]
        assess = [None if v is None else int(round(v)) for v in assess]
        tax = [None if v is None else round(v, 2) for v in tax]
        out_rows.append([p["acct"], p["name"], p["street"], p["plat"], p["lot"], assess, tax])

    print(f"Parcels: {len(out_rows)}  (added from Assessor files: {added})")
    print(f"Years:   {years[0]}-{years[-1]}  ({len(years)} years)")
    print(f"Assessor rows applied: {updated}")
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for m in problems:
            print("  - " + m)

    if check_only:
        sys.exit(1 if any(not m.startswith("Wix data:") for m in problems) else 0)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    doc = {
        "built": datetime.date.today().isoformat(),
        "years": years,
        "fields": ["account", "owner", "address", "plat", "lot", "assessment_by_year", "gross_tax_by_year"],
        "parcels": out_rows,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    print(f"\nWrote {os.path.relpath(OUT, ROOT)} ({os.path.getsize(OUT) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
