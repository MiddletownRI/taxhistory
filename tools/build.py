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
TAXROLL_GLOB = os.path.join(ROOT, "source", "taxroll", "*.csv")   # Tax roll exports ("AllTaxRollItems")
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
    lot = str(lot).strip().upper()
    if re.fullmatch(r"\d+\.\d+", lot):          # 10.10 and 10.1 are the same lot
        lot = lot.rstrip("0").rstrip(".")
    return (re.sub(r"[\s-]", "", str(plat)).upper(), lot)


def split_parcel_id(pid):
    """Tax roll Parcel Id -> (plat, lot): '114-600' -> ('114','600'); '109-NE-138' -> ('109NE','138')."""
    parts = [x.strip() for x in pid.replace("\t", "").strip().split("-") if x.strip()]
    if len(parts) >= 3:
        return parts[0] + parts[1], "-".join(parts[2:])
    if len(parts) == 2:
        return parts[0], parts[1]
    return pid.strip(), ""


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
                p["years"][y] = [a, t, None]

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
                p["years"][year] = [a, t, (p["years"].get(year) or [None, None, None])[2]]
                updated += 1
                if year >= p["src_year"]:
                    if clean_text(g("name")):
                        p["name"] = clean_text(g("name"))
                    if clean_text(g("street")):
                        p["street"] = clean_text(g("street"))
                    if g("plat") and g("lot"):
                        p["plat"], p["lot"] = g("plat"), g("lot")
                    p["src_year"] = year


    # ---- 2b. Tax roll exports (one file per tax year) ---------------------------
    # Columns used: Roll Name, Parcel Id, Street Number, Street Name, State Code, State Code Description,
    # Total Value, Bill Amount, Account Primary Full Name. Only Real Property ("RP") rows are used;
    # tangible ("Tng") rows are skipped. A parcel billed in parts (mixed use) is added together.
    for path in sorted(glob.glob(TAXROLL_GLOB)):
        fname = os.path.basename(path)
        with open(path, encoding="utf-8-sig", newline="") as f:
            lines = f.read().splitlines()
        start = next((i for i, l in enumerate(lines[:5]) if "Parcel Id" in l), None)
        if start is None:
            problems.append(f"{fname}: no 'Parcel Id' header found in the first lines")
            continue
        groups, skipped = {}, 0
        for i, r in enumerate(csv.DictReader(lines[start:]), start=start + 2):
            roll = (r.get("Roll Name") or "").strip()
            if " RP " not in f" {roll} ":
                skipped += 1
                continue
            m = re.match(r"(20\d\d)", roll)
            pid = (r.get("Parcel Id") or "").replace("\t", "").strip()
            if not m or not pid:
                problems.append(f"{fname} line {i}: missing tax year or Parcel Id")
                continue
            try:
                val, bill = money(r.get("Total Value")), money(r.get("Bill Amount"))
            except ValueError as e:
                problems.append(f"{fname} line {i}: {e}")
                continue
            g = groups.setdefault((int(m.group(1)), pid), {"val": 0.0, "bill": 0.0, "uses": [], "row": r})
            g["val"] += val or 0
            g["bill"] += bill or 0
            code = (r.get("State Code") or "").replace("\t", "").strip()
            desc = clean_text(r.get("State Code Description"))
            use = f"{code} {desc}".strip()
            if use and use not in g["uses"]:
                g["uses"].append(use)
        for (year, pid), g in sorted(groups.items()):
            r = g["row"]
            plat, lot = split_parcel_id(pid)
            num = (r.get("Street Number") or "").strip()
            num = "" if num in ("-", "0") else num                 # "-" means no street number
            street = clean_text(f"{num} {(r.get('Street Name') or '').strip()}")
            name = clean_text(r.get("Account Primary Full Name"))
            p = by_pl.get(key_pl(plat, lot))
            if p is None:
                key = "PID:" + pid
                p = parcels.setdefault(key, {"acct": "", "name": "", "street": "", "plat": plat, "lot": lot,
                                             "src_year": 0, "years": {}})
                by_pl[key_pl(plat, lot)] = p
                added += 1
            p["years"][year] = [g["val"], g["bill"], " / ".join(sorted(g["uses"]))]
            updated += 1
            if year >= p["src_year"]:
                if name:
                    p["name"] = name
                if street:
                    p["street"] = street
                p["src_year"] = year
        print(f"{fname}: {len(groups)} parcels, {skipped} non-real-property rows skipped")

    for p in parcels.values():
        if not p["street"]:
            problems.append(f"Data: {p['acct'] or 'no account #'} (Plat {p['plat']} Lot {p['lot']}) has no usable address")

    # ---- 3. Output -------------------------------------------------------------
    years = sorted({y for p in parcels.values() for y in p["years"]})
    out_rows = []
    empty = [None, None, None]
    for p in sorted(parcels.values(), key=lambda p: (p["acct"] == "", p["acct"], p["plat"], p["lot"])):
        assess = [p["years"].get(y, empty)[0] for y in years]
        tax = [p["years"].get(y, empty)[1] for y in years]
        use = [p["years"].get(y, empty)[2] for y in years]
        assess = [None if v is None else int(round(v)) for v in assess]
        tax = [None if v is None else round(v, 2) for v in tax]
        out_rows.append([p["acct"], p["name"], p["street"], p["plat"], p["lot"], assess, tax, use])

    print(f"Parcels: {len(out_rows)}  (new parcels added: {added})")
    print(f"Years:   {years[0]}-{years[-1]}  ({len(years)} years)")
    print(f"Rows applied from Assessor/tax roll files: {updated}")
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for m in problems:
            print("  - " + m)

    if check_only:
        sys.exit(1 if any(not m.startswith("Data:") for m in problems) else 0)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    doc = {
        "built": datetime.date.today().isoformat(),
        "years": years,
        "fields": ["account", "owner", "address", "plat", "lot", "assessment_by_year", "gross_tax_by_year", "use_by_year"],
        "parcels": out_rows,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    print(f"\nWrote {os.path.relpath(OUT, ROOT)} ({os.path.getsize(OUT) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
