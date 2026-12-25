# Wisconsin, Utah and Florida market labels in individual rate indexes

Checked only three inputs in `build/market-screen.json` and their small
archived index JSON files. Verify the uncompressed SHA-256 against each
input key and match its zero-based structure and position to the original
plan ID and market. Each structure below contains one in-network URL.
The link identifier is SHA-256 of the exact URL string, without fetching
the file. It does not identify the file's contents.

| Issuer index | Uncompressed SHA-256 |
|---|---|
| [GHC-SCW, Nov 28 2026](https://ghcmrf.azureedge.net/public/2026-11-28_GHC-SCW_index.json) | `238a3ffe88b20f5c5aad3f21b751ce41ce389e700f62f98683e1b70de13783b0` |
| [University of Utah, Dec 1 2026](https://doc.uhealthplan.utah.edu/machine-readable-data/TIC_MRF/u-of-u-health-plans_index.json) | `4dcee3fd17e05ec464d268d10704d8225ca72b4051995a53452fcc70636c176e` |
| [Health First, Sep 13 2026](https://apps.hf.org/applications/dn/cms_json/files/tic/index.json) | `e047974336c49717942e75d4dc2a14873e5daa5b5808e57688adfac48e8ba5c7` |

| Product | Structure | Matched bases | Group rows | URL SHA-256 |
|---|---:|---:|---:|---|
| 94529WI024 | 1 | 21 | 81 | `ae444bb7785269fa04fdff9bc615aa4516ad334e9528de9c83bf9462fb5a6267` |
| 42261UT006 | 2 | 6 | 24 | `93087a4937f6630aabd6f81a9ca8c32c547cce74f71a9b0e7110fa5fd8a66913` |
| 42261UT006 | 8 | 6 | 24 | `6f1e4e3a412215819b299fe4c875d05d718fe5d5bcf75361ad2c9117a778edfc` |
| 36194FL050 | 0 | 2 | 9 | `f5ae10f768d129c1d0570a8cf3c263aace738348153b661938db0a1977639f27` |

For the 35 shared 14-character bases the issuer labels 00 individual
and 01, 02 and 03 group. Eleven also have group 04, 05 and 06. No other
structure in the respective index includes a shared base.

- Wisconsin uses the same issuer-level name for every screened variant.
  The rate filename names a single 00 variant. Endings 0025, 0026,
  0057, 0058, 0074 and 0079 also have 04–06.
- Utah structure 2 includes 0001, 0002, 0003, 0019, 0020 and 0021.
  Structure 8 includes 0022 through 0027. The names are HIOS variants
  or numeric identifiers that differ between 00 and 01. Keep the two
  URLs separate. Endings 0002, 0020, 0023 and 0026 also have 04–06.
- Florida 0001 and 0002 have matching 00 and 01 names for Silver Value
  1815 and Gold Value 1819 with enhanced diabetes benefits. Only 0001
  has 04–06. Other variants have different names. Another 22 screened
  individual 00 entries lack a screened group counterpart.

These records show a shared file route at disclosure time. Preserve the
literal market labels. Do not relabel group entries, assume 2027 contract
continuity, or infer a particular site's prices. No rate files were read.
