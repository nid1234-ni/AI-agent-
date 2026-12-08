# Bank Finder Agent

Find bank branches mapped in a named area using OpenStreetMap's Nominatim
geocoder and Overpass API. No API key or third-party Python packages are
required.

```sh
python3 bank_finder.py "Cambridge, UK"
```

For machine-readable output:

```sh
python3 bank_finder.py "Manhattan, New York" --format json
```

To start the browser dashboard, run:

```sh
python3 bank_finder.py --dashboard
```

Open `http://127.0.0.1:8000` and search for an area. Set a different local
port with `--port`, for example `python3 bank_finder.py --dashboard --port 8080`.
Each result shows its bank name, available location/contact information, a
map link, and expandable raw OpenStreetMap details. Filter results by bank
name, branch name, country, state/region, or branch location without making
another map-service request.

The results include mapped `amenity=bank` branches and available address,
coordinates, phone, and website details. Coverage depends on OpenStreetMap
contributors; this is not a guaranteed exhaustive or official bank directory.
The area is resolved to the best Nominatim match, which is printed in the
results. The public geocoding and map services have usage policies and rate
limits, so avoid repeated or high-volume requests. This dashboard uses
OpenStreetMap, not Google, and does not provide IFSC codes.
