#!/usr/bin/env python3
"""Find OpenStreetMap-mapped bank branches in a named area."""

import argparse
import html
import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.osm.ch/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
USER_AGENT = "bank-finder-agent/1.0 (OpenStreetMap Nominatim and Overpass)"
TIMEOUT_SECONDS = 40


class BankFinderError(Exception):
    """Raised when an area cannot be searched or a service request fails."""


def request_json(url, params=None, data=None, service="OpenStreetMap"):
    if params:
        url = f"{url}?{urlencode(params)}"
    body = data.encode("utf-8") if data is not None else None
    request = Request(
        url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            **({"Content-Type": "application/x-www-form-urlencoded"} if body else {}),
        },
    )
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
    except HTTPError as error:
        host = urlsplit(url).netloc
        response_body = error.read(700).decode("utf-8", errors="replace")
        response_body = html.unescape(re.sub(r"<[^>]*>", " ", response_body))
        response_body = " ".join(response_body.split())
        detail = f" ({response_body[:300]})" if response_body else ""
        raise BankFinderError(
            f"{service} request to {host} failed: HTTP {error.code} {error.reason}{detail}"
        ) from error
    except (URLError, TimeoutError) as error:
        host = urlsplit(url).netloc
        raise BankFinderError(f"{service} request to {host} failed: {error}") from error

    host = urlsplit(url).netloc
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise BankFinderError(
            f"{service} request to {host} returned an invalid response; "
            "the service may be temporarily unavailable."
        ) from error


def find_area(area_name):
    results = request_json(
        NOMINATIM_URL,
        {"q": area_name, "format": "jsonv2", "limit": 1, "addressdetails": 1},
        service="Nominatim",
    )
    if not results:
        raise BankFinderError(f"No matching area found for {area_name!r}.")

    match = results[0]
    osm_type = match.get("osm_type")
    osm_id = match.get("osm_id")
    address = match.get("address", {})
    area_offsets = {"way": 2_400_000_000, "relation": 3_600_000_000}
    if osm_type not in area_offsets or not isinstance(osm_id, int):
        raise BankFinderError(
            f"The matched place {match.get('display_name', area_name)!r} "
            "cannot be used as an OpenStreetMap search area. Try a city, "
            "district, or other named boundary."
        )

    return {
        "name": match.get("display_name", area_name),
        "id": area_offsets[osm_type] + osm_id,
        "country": address.get("country", ""),
        "state": address.get("state") or address.get("province") or address.get("region", ""),
    }


def find_banks(area_id):
    query = (
        "[out:json][timeout:30];"
        f"area({area_id})->.searchArea;"
        'nwr["amenity"="bank"](area.searchArea);'
        "out center tags;"
    )
    failures = []
    for endpoint in OVERPASS_URLS:
        try:
            response = request_json(
                endpoint,
                data=urlencode({"data": query}),
                service="Overpass",
            )
            return response.get("elements", [])
        except BankFinderError as error:
            failures.append(str(error))
    raise BankFinderError(
        "All Overpass endpoints are temporarily unavailable. Please try again "
        "in a minute. Details: " + "; ".join(failures)
    )


def format_bank(element):
    tags = element.get("tags", {})
    address_parts = [
        " ".join(
            part for part in (tags.get("addr:housenumber"), tags.get("addr:street"))
            if part
        ),
        tags.get("addr:suburb") or tags.get("addr:neighbourhood") or tags.get("addr:district"),
        tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village"),
        tags.get("addr:postcode"),
    ]
    address = ", ".join(part for part in address_parts if part)

    center = element.get("center", element)
    name = tags.get("name") or tags.get("brand") or tags.get("operator") or "Unnamed bank"
    bank_name = tags.get("brand") or tags.get("operator") or name
    branch_name = tags.get("branch") or (
        name if bank_name != name and name != "Unnamed bank" else ""
    )
    return {
        "name": name,
        "bank_name": bank_name,
        "branch_name": branch_name,
        "address": address,
        "country": tags.get("addr:country", ""),
        "state": tags.get("addr:state") or tags.get("addr:province", ""),
        "latitude": center.get("lat"),
        "longitude": center.get("lon"),
        "phone": tags.get("phone") or tags.get("contact:phone"),
        "email": tags.get("email") or tags.get("contact:email"),
        "website": tags.get("website") or tags.get("contact:website"),
        "opening_hours": tags.get("opening_hours"),
        "tags": tags,
        "osm_type": element.get("type"),
        "osm_id": element.get("id"),
    }


def display_text(area_name, banks):
    lines = [f"Area: {area_name}", f"Mapped banks found: {len(banks)}"]
    for bank in banks:
        details = [bank["name"]]
        if bank["address"]:
            details.append(bank["address"])
        if bank["latitude"] is not None and bank["longitude"] is not None:
            details.append(f'{bank["latitude"]}, {bank["longitude"]}')
        if bank["phone"]:
            details.append(f'Phone: {bank["phone"]}')
        if bank["email"]:
            details.append(f'Email: {bank["email"]}')
        if bank["website"]:
            details.append(f'Website: {bank["website"]}')
        if bank["opening_hours"]:
            details.append(f'Hours: {bank["opening_hours"]}')
        lines.append("- " + " | ".join(details))
    return "\n".join(lines)


def search_banks(area_name):
    area = find_area(area_name)
    banks = [format_bank(element) for element in find_banks(area["id"])]
    for bank in banks:
        bank["country"] = area["country"] or bank["country"]
        bank["state"] = area["state"] or bank["state"]
    banks.sort(key=lambda bank: (bank["name"].casefold(), bank["address"].casefold()))
    return {
        "area": area["name"],
        "country": area["country"],
        "state": area["state"],
        "count": len(banks),
        "banks": banks,
    }


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        request = urlsplit(self.path)
        if request.path == "/":
            page = Path(__file__).with_name("bank_dashboard.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return

        if request.path != "/api/search":
            self.send_error(404)
            return

        area_name = parse_qs(request.query).get("area", [""])[0].strip()
        if not area_name:
            self.send_json(400, {"error": "Enter a town, district, or other area to search."})
            return

        try:
            self.send_json(200, search_banks(area_name))
        except BankFinderError as error:
            self.send_json(502, {"error": str(error)})

    def send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Find OpenStreetMap-mapped bank branches in a named area."
    )
    parser.add_argument("area", nargs="?", help="Area to search, e.g. 'Cambridge, UK'")
    parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Start a local browser dashboard instead of a one-time search",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Dashboard port (default: 8000)",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text)",
    )
    args = parser.parse_args(argv)

    if args.dashboard:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler)
        print(f"Bank Finder dashboard: http://127.0.0.1:{args.port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopping dashboard.")
        finally:
            server.server_close()
        return 0

    if not args.area:
        parser.error("provide an area or use --dashboard")

    try:
        result = search_banks(args.area)
    except BankFinderError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    if args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(display_text(result["area"], result["banks"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
