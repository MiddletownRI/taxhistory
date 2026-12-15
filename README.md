# Property Tax History — taxhistory.middletownri.gov

Public lookup of assessed values and gross property tax by year for the Town of Middletown, RI.
Replaces the Wix site at middletownhometax.com. Static site on GitHub Pages: no server, no database, no login.

## How it works

```
source/wix-properties-2012-2023.csv   Original Wix export, 6,445 parcels, 2012–2023 (do not edit)
source/assessor/*.csv                 New years from the Tax Assessor (drop files here)
        │
        ▼  tools/build.py  (runs automatically on every push to main)
data/parcels.json                     What the site loads
        │
        ▼
index.html + assets/                  Search page and parcel pages (all in the browser)
404.html                              Sends old Wix /items/... links to the right parcel
```

## Adding years from the Assessor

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

## Known data issues in the Wix export

Three parcels have `#NAME?` instead of an address (a spreadsheet error from when the data was loaded into Wix).
The site shows "Address unavailable" for them. Including those rows, with `StreetLocation`, in the Assessor file fixes them.

| Account | Plat | Lot |
|---|---|---|
| R-1997-00096 | 106 | 80 |
| R-1995-00319 | 114 | 139 |
| R-2003-00544 | 114 | 514 |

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
