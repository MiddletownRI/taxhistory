# Property Tax History — taxhistory.middletownri.gov

Public lookup of assessed values and gross property tax by year for the Town of Middletown, RI.
Replaces the Wix site at middletownhometax.com. Static site on GitHub Pages: no server, no database, no login.

## How it works

```
source/wix-properties-2012-2023.csv   Original Wix export, 6,445 parcels, 2012–2023 (do not edit)
source/taxroll/*.csv                  Tax roll exports, one per tax year (2024 on)
source/assessor/*.csv                 Other Assessor files (optional)
        │
        ▼  tools/build.py  (runs automatically on every push to main)
data/parcels.json                     What the site loads
        │
        ▼
index.html + assets/                  Search page and parcel pages (all in the browser)
404.html                              Sends old Wix /items/... links to the right parcel
```

## Adding a tax year from the tax roll (preferred)

Export **All Tax Roll Items** for the year (Real Property; tangible rows are skipped automatically) and upload the
CSV, unchanged, to `source/taxroll/` — e.g. `source/taxroll/AllTaxRollItems_TAX_YEAR_2025.csv`. The build reads
Parcel Id, State Code + description (shown on the site as the Use Code), Total Value, Bill Amount, owner and
location; parcels billed in parts (mixed use) are added together; new parcels are added by Parcel Id.
Years are labeled by tax roll year (roll 2024 = assessment date 12/31/2023 = FY2025).

## Adding years from the Assessor (other formats)

1. Get a CSV from the Assessor with **one row per parcel per year**:

   | AccountNumber | Year | Assessment | GrossTax | Name | StreetLocation | Plat | Lot |
   |---|---|---|---|---|---|---|---|

   `AccountNumber`, `Year`, `Assessment`, `GrossTax` are required. `Name`, `StreetLocation`, `Plat`, `Lot`
   are optional but recommended. They update the owner and address shown on the site, and they are
   needed to add a parcel that is not already on file. Dollar signs and commas are fine.
   Header names are flexible (for example `Acct`, `Tax Year`, `Assessed Value`, `Total Tax`, `Address`, `Map/Block` are understood).
   See `source/assessor/TEMPLATE-assessor-years.csv.example`.

2. Save it as `source/assessor/2024-2026.csv` (any name ending in `.csv`).

3. Optional: check it locally first:

   ```
   python tools/build.py --check
   ```

   It lists any rows it could not match to a parcel. The GitHub Action runs the same check and
   will stop before publishing if a file has problems.

4. Commit and push to `main`. The Action rebuilds `data/parcels.json` and publishes in a couple of minutes.

Rows are matched by account number first, then plat + lot. A year that is already on file is
replaced by the Assessor's figure.

## Notes on the data

- The Wix export had `#NAME?` instead of an address for three parcels (R-1997-00096, R-1995-00319, R-2003-00544);
  the 2024 tax roll supplies their addresses. Those lots have no street number (the roll shows `-`).
- Parcels created after 2023 (e.g. the 115-33 and 120-46 condo units) come from the tax roll without an
  account number; the site identifies them by plat/lot.

## Hosting setup (one time)

1. Create the repo `middletownri/taxhistory` and push this folder to `main`.
2. Repo **Settings → Pages → Build and deployment → Source: GitHub Actions**.
3. DNS for middletownri.gov: `CNAME  taxhistory  →  middletownri.github.io`
4. Repo **Settings → Pages → Custom domain**: `taxhistory.middletownri.gov`, then tick **Enforce HTTPS** once the certificate is issued.
5. Confirm `middletownri.gov` is a verified domain under **Org Settings → Pages**.

## Local preview

```
python tools/build.py
python -m http.server 8000
```
Then open http://localhost:8000
