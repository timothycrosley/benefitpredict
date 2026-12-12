# Washington community and clinician data outside King County

Run `uv run --frozen python scripts/wa_community.py` after generating each county's doctors and ZIPs. Install Poppler's `pdftotext` first. Allow about 1.5 GB of scratch space. To reuse one snapshot across this and the [King community build](community.md), give both commands the same `--cache DIRECTORY`. Start with an empty cache each month.

The script streams the national clinician file once and emits only matching clinicians' specialties and cities in local ZIPs. It splits [CMS hospital data](https://data.cms.gov/provider-data/dataset/xubh-q36u) and [active HRSA centers](https://data.hrsa.gov/DataDownload/DD_Files/Health_Center_Service_Delivery_and_LookAlike_Sites.csv) by published county. Counties with no reported sites keep an empty list and offer links to nearby providers. An inventory entry does not establish eligibility, access, network status or whether a facility offers a service.

## Hospital quality and financial help

The [measure definitions, fee reports and assistance calculations](community.md) match King's. Review each addition to `wa_hospitals.csv` against the CMS facility ID, name, county, city, [Washington license and tier](https://doh.wa.gov/sites/default/files/2022-10/HospitalTierListing.pdf) and exact [hospital policy table entry](https://doh.wa.gov/data-and-statistical-reports/healthcare-washington/hospital-and-patient-data/hospital-policies). A changed name, county, tier, missing policy or missing reviewed ID stops the build. Madigan, Spokane VA and Eastern State lack reviewed tier matches. A missing report does not rule out facility fees.

## Address pins

* Active health centers use HRSA coordinates. Pharmacy points are supplied separately by the pharmacy pipeline.
* Only published hospital addresses go to the [Census batch geocoder](https://geocoding.geo.census.gov/geocoder/locations/addressbatch). Accept exact matches with the same ZIP, plus reviewed original and returned address pairs in `wa_hospital_streets.csv`. Coordinates are approximate.
* For unresolved addresses, `wa_hospital_points.csv` contains reviewed point locations from the [Washington DOH Hospitals geodatabase](https://fortress.wa.gov/doh/base/gis/hospitals.zip), dated September 2, 2020. The source is older, so a match requires an unchanged CMS ID, name and full address. Mary Bridge uses a mailing ZIP in CMS. Madigan is a campus-level point. Each affected county records the source, vintage and IDs in `locations.json`. To refresh, read the Hospitals point layer with GDAL, reproject EPSG:2927 to longitude and latitude in EPSG:4326 and review facility identities and addresses again. Do not infer location from a shared health system name.
