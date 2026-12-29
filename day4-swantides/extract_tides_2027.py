#!/usr/bin/env python3
"""
Extract and rigorously verify tide data for all 41 Western Australia locations
from MAR_P_2027_Tide_Predictions_by_Location_WA.pdf.
Outputs individual JSON files and a locations.json index into ./2027/.
"""

import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime

try:
    import fitz  # PyMuPDF
except ImportError:
    print("ERROR: PyMuPDF (fitz) required. Run: pip install pymupdf")
    sys.exit(1)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PDF_PATH = os.path.join(SCRIPT_DIR, "MAR_P_2027_Tide_Predictions_by_Location_WA.pdf")
OUT_DIR = os.path.join(SCRIPT_DIR, "2027")
YEAR = 2027

DOW_MAP = {
    "MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6,
    "MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6,
}

# All 41 locations in order of appearance in 2027 PDF (0-indexed pages 2..124, 3 pages each)
LOCATIONS_CONFIG = [
    {"slug": "albany", "name": "Albany", "pages": (2, 3, 4)},
    {"slug": "augusta", "name": "Augusta", "pages": (5, 6, 7)},
    {"slug": "barrow_tanker", "name": "Barrow Island (Tanker Mooring)", "pages": (8, 9, 10)},
    {"slug": "barrow_wapet", "name": "Barrow Island (Wapet Landing)", "pages": (11, 12, 13)},
    {"slug": "bremer_bay", "name": "Bremer Bay", "pages": (14, 15, 16)},
    {"slug": "broome", "name": "Broome", "pages": (17, 18, 19)},
    {"slug": "bunbury", "name": "Bunbury", "pages": (20, 21, 22)},
    {"slug": "caddadup", "name": "Caddadup", "pages": (23, 24, 25)},
    {"slug": "cape_bouvard", "name": "Cape Bouvard", "pages": (26, 27, 28)},
    {"slug": "cape_domett", "name": "Cape Domett", "pages": (29, 30, 31)},
    {"slug": "cape_voltaire", "name": "Cape Voltaire (Krait Bay)", "pages": (32, 33, 34)},
    {"slug": "carnarvon", "name": "Carnarvon", "pages": (35, 36, 37)},
    {"slug": "coral_bay", "name": "Coral Bay (Ningaloo Reef)", "pages": (38, 39, 40), "dtmi": True},
    {"slug": "cowaramup", "name": "Cowaramup Bay", "pages": (41, 42, 43), "dtmi": True},
    {"slug": "dampier", "name": "Dampier (King Bay)", "pages": (44, 45, 46)},
    {"slug": "denham", "name": "Denham", "pages": (47, 48, 49)},
    {"slug": "derby", "name": "Derby", "pages": (50, 51, 52)},
    {"slug": "esperance", "name": "Esperance", "pages": (53, 54, 55)},
    {"slug": "exmouth", "name": "Exmouth", "pages": (56, 57, 58)},
    {"slug": "fremantle", "name": "Fremantle", "pages": (59, 60, 61)},
    {"slug": "geraldton_fbh", "name": "Geraldton Fishing Boat Harbour", "pages": (62, 63, 64)},
    {"slug": "geraldton", "name": "Geraldton", "pages": (65, 66, 67)},
    {"slug": "harvey", "name": "Harvey Estuary", "pages": (68, 69, 70)},
    {"slug": "hillarys", "name": "Hillarys", "pages": (71, 72, 73)},
    {"slug": "jurien_bay", "name": "Jurien Bay", "pages": (74, 75, 76)},
    {"slug": "mandurah", "name": "Mandurah (Ocean Marina)", "pages": (77, 78, 79)},
    {"slug": "monkey_mia", "name": "Monkey Mia (Shark Bay)", "pages": (80, 81, 82), "dtmi": True},
    {"slug": "napier_broome", "name": "Napier Broome Bay", "pages": (83, 84, 85), "dtmi": True},
    {"slug": "onslow", "name": "Onslow (Beadon Creek)", "pages": (86, 87, 88)},
    {"slug": "peel_inlet", "name": "Peel Inlet", "pages": (89, 90, 91)},
    {"slug": "barrack", "name": "Perth (Barrack Street Jetty)", "pages": (92, 93, 94)},
    {"slug": "port_geographe", "name": "Port Geographe (Busselton)", "pages": (95, 96, 97)},
    {"slug": "port_hedland", "name": "Port Hedland", "pages": (98, 99, 100)},
    {"slug": "port_walcott", "name": "Port Walcott (Cape Lambert)", "pages": (101, 102, 103)},
    {"slug": "shale_island", "name": "Shale Island (Collier Bay)", "pages": (104, 105, 106), "dtmi": True},
    {"slug": "tantabiddi", "name": "Tantabiddi (Ningaloo Reef)", "pages": (107, 108, 109), "dtmi": True},
    {"slug": "thevenard", "name": "Thevenard Island", "pages": (110, 111, 112)},
    {"slug": "two_rocks", "name": "Two Rocks Marina", "pages": (113, 114, 115)},
    {"slug": "woodbridge", "name": "Woodbridge (Swan River)", "pages": (116, 117, 118), "dtmi": True},
    {"slug": "wyndham", "name": "Wyndham", "pages": (119, 120, 121)},
    {"slug": "yampi_sound", "name": "Yampi Sound (Koolan Island)", "pages": (122, 123, 124)},
]


def parse_merged_text(text):
    """Handle merged tokens like 'TU1413' -> ['TU', '1413']."""
    match = re.match(r'^([A-Z]{2,3})(\d{4})$', text)
    if match:
        return [match.group(1), match.group(2)]
    return [text]


def extract_from_words(words, month_idx, dow_mismatches):
    """Extract tides from a sorted column of word tokens and verify day-of-week."""
    # Sort by row (rounded y) then x0; note day number can be ~0.6-2.5pt above first time row,
    # so sorting by raw top (1 decimal) puts day number strictly before its tides.
    words.sort(key=lambda w: (round(w['top'], 1), round(w['x0'], 1)))
    entries = []
    current_day = None

    tokens_stream = []
    for w in words:
        for t in parse_merged_text(w['text']):
            tokens_stream.append({'text': t, 'top': w['top'], 'x0': w['x0']})

    i = 0
    while i < len(tokens_stream):
        token = tokens_stream[i]['text']

        # Day token (e.g. '1' or '01' up to '31')
        if token.isdigit() and len(token) <= 2 and 1 <= int(token) <= 31:
            current_day = int(token)
            i += 1
            continue

        # Day-of-week verification token
        if token in DOW_MAP and current_day is not None:
            try:
                d = date(YEAR, month_idx + 1, current_day)
                if d.weekday() != DOW_MAP[token]:
                    dow_mismatches.append(f"{d.isoformat()}: PDF={token}, expected_wd={d.weekday()}")
            except ValueError:
                dow_mismatches.append(f"Invalid date {YEAR}-{month_idx+1:02d}-{current_day:02d} with {token}")
            i += 1
            continue

        # Time token: exactly 4 digits 'HHMM'
        if re.match(r'^\d{4}$', token):
            time_str = token
            if i + 1 < len(tokens_stream):
                next_token = tokens_stream[i + 1]['text']
                if re.match(r'^-?\d+\.\d{2}$', next_token):
                    height = float(next_token)
                    if -2.0 <= height <= 16.0 and current_day is not None:
                        d = date(YEAR, month_idx + 1, current_day)
                        entries.append({
                            'date': d.isoformat(),
                            'time': f"{time_str[:2]}:{time_str[2:]}",
                            'height': height
                        })
                        i += 2
                        continue

        i += 1

    return entries


def extract_location(doc, config):
    """Extract all tides for a location across its 3 pages + collect audit stats."""
    is_dtmi = config.get("dtmi", False)
    pages = config["pages"]

    if is_dtmi:
        subcols_left = [(30, 97), (97, 162), (162, 227), (227, 295)]
        subcols_right = [(298, 365), (365, 430), (430, 495), (495, 565)]
        y_top = (105, 400)
        y_bot = (485, 780)
    else:
        subcols_left = [(30, 95), (95, 160), (160, 225), (225, 295)]
        subcols_right = [(300, 365), (365, 430), (430, 495), (495, 565)]
        y_top = (115, 415)
        y_bot = (435, 730)

    all_entries = []
    dow_mismatches = []
    raw_height_tokens = 0
    raw_time_tokens = 0

    for p_offset, page_no in enumerate(pages):
        p = doc[page_no]
        words_raw = p.get_text("words")
        words = [{'x0': w[0], 'top': w[1], 'text': w[4]} for w in words_raw]
        base_m = p_offset * 4

        # Count ground-truth tokens in table y-windows for strict accounting
        for w in words:
            if (y_top[0] <= w['top'] < y_top[1]) or (y_bot[0] <= w['top'] < y_bot[1]):
                for t in parse_merged_text(w['text']):
                    if re.match(r'^-?\d+\.\d{2}$', t):
                        raw_height_tokens += 1
                    elif re.match(r'^\d{4}$', t):
                        raw_time_tokens += 1

        # Month 1 of page (top-left)
        for (x_min, x_max) in subcols_left:
            col_words = [w for w in words if x_min <= w['x0'] < x_max and y_top[0] <= w['top'] < y_top[1]]
            all_entries.extend(extract_from_words(col_words, base_m, dow_mismatches))

        # Month 2 of page (top-right)
        for (x_min, x_max) in subcols_right:
            col_words = [w for w in words if x_min <= w['x0'] < x_max and y_top[0] <= w['top'] < y_top[1]]
            all_entries.extend(extract_from_words(col_words, base_m + 1, dow_mismatches))

        # Month 3 of page (bottom-left)
        for (x_min, x_max) in subcols_left:
            col_words = [w for w in words if x_min <= w['x0'] < x_max and y_bot[0] <= w['top'] < y_bot[1]]
            all_entries.extend(extract_from_words(col_words, base_m + 2, dow_mismatches))

        # Month 4 of page (bottom-right)
        for (x_min, x_max) in subcols_right:
            col_words = [w for w in words if x_min <= w['x0'] < x_max and y_bot[0] <= w['top'] < y_bot[1]]
            all_entries.extend(extract_from_words(col_words, base_m + 3, dow_mismatches))

    # Check for duplicate date+time before deduplication
    seen = {}
    duplicates = []
    for entry in all_entries:
        key = f"{entry['date']}_{entry['time']}"
        if key in seen:
            duplicates.append(key)
        seen[key] = entry

    audit = {
        "raw_height_tokens": raw_height_tokens,
        "raw_time_tokens": raw_time_tokens,
        "extracted_count": len(all_entries),
        "unique_count": len(seen),
        "duplicates": duplicates,
        "dow_mismatches": dow_mismatches,
    }
    return list(seen.values()), audit


def classify_tides(tides):
    """Classify tides into high and low using local extrema + strict alternation on ties."""
    tides.sort(key=lambda x: (x['date'], x['time']))

    n = len(tides)
    if not n:
        return tides

    types = [None] * n

    # Pass 1: unambiguous strict local extrema
    for i in range(n):
        prev_h = tides[i - 1]['height'] if i > 0 else None
        next_h = tides[i + 1]['height'] if i < n - 1 else None
        curr = tides[i]['height']

        if prev_h is not None and next_h is not None:
            if curr > prev_h and curr > next_h:
                types[i] = 'high'
            elif curr < prev_h and curr < next_h:
                types[i] = 'low'
        elif prev_h is None and next_h is not None:
            if curr > next_h:
                types[i] = 'high'
            elif curr < next_h:
                types[i] = 'low'
        elif next_h is None and prev_h is not None:
            if curr > prev_h:
                types[i] = 'high'
            elif curr < prev_h:
                types[i] = 'low'

    # Pass 2: propagate alternation into ambiguous plateaus/ties from left neighbor
    for i in range(n):
        if types[i] is None and i > 0 and types[i - 1] is not None:
            types[i] = 'low' if types[i - 1] == 'high' else 'high'

    # Pass 3: if leading entries were None, propagate backwards from right neighbor
    for i in range(n - 1, -1, -1):
        if types[i] is None and i < n - 1 and types[i + 1] is not None:
            types[i] = 'low' if types[i + 1] == 'high' else 'high'

    # Fallback if somehow still None
    heights = sorted(t['height'] for t in tides)
    median_h = heights[n // 2]
    for i in range(n):
        tides[i]['type'] = types[i] if types[i] is not None else ('high' if tides[i]['height'] > median_h else 'low')

    return tides


def validate_data(tides, audit):
    """Strict validation of extracted tide data."""
    issues = []

    if audit["raw_height_tokens"] != audit["raw_time_tokens"]:
        issues.append(f"PDF token mismatch: heights={audit['raw_height_tokens']} vs times={audit['raw_time_tokens']}")
    if audit["extracted_count"] != audit["raw_height_tokens"]:
        issues.append(f"Extraction count mismatch: extracted={audit['extracted_count']} vs PDF={audit['raw_height_tokens']}")
    if audit["duplicates"]:
        issues.append(f"Duplicates: {len(audit['duplicates'])} ({audit['duplicates'][:3]})")
    if audit["dow_mismatches"]:
        issues.append(f"DOW mismatches: {len(audit['dow_mismatches'])} ({audit['dow_mismatches'][:3]})")

    unique_days = sorted(set(t['date'] for t in tides))
    if len(unique_days) != 365:
        issues.append(f"Day count: {len(unique_days)}/365")

    day_counts = defaultdict(int)
    for t in tides:
        day_counts[t['date']] += 1
        m = re.match(r'^(\d{2}):(\d{2})$', t['time'])
        if not m or not (0 <= int(m.group(1)) <= 23 and 0 <= int(m.group(2)) <= 59):
            issues.append(f"Bad time: {t['time']} on {t['date']}")

    suspicious = [d for d, c in day_counts.items() if c < 1 or c > 6]
    if suspicious:
        issues.append(f"Suspicious tide count on {len(suspicious)} days: {suspicious[:3]}")

    # Check high/low alternation
    non_alt = []
    for i in range(1, len(tides)):
        if tides[i]['type'] == tides[i - 1]['type']:
            non_alt.append((tides[i - 1], tides[i]))
    if non_alt:
        issues.append(f"Non-alternating high/low pairs: {len(non_alt)}")

    return issues, non_alt


def get_metadata(doc, page_no):
    """Extract official title and coordinate subtitle from page header."""
    p = doc[page_no]
    text = p.get_text()
    lines = [l.strip() for l in text.split('\n') if l.strip()]

    raw_title = lines[0]
    title = raw_title
    if "WESTERN AUSTRALIA" not in title and "BAY" not in title and "RIVER" not in title and "MARINA" not in title:
        title = f"{raw_title} – WESTERN AUSTRALIA"

    subtitle = ""
    for l in lines[1:6]:
        if "LAT" in l or "LONG" in l:
            subtitle = l
            break

    return title, subtitle


def main():
    if not os.path.exists(PDF_PATH):
        print(f"ERROR: {PDF_PATH} not found!")
        sys.exit(1)

    os.makedirs(OUT_DIR, exist_ok=True)

    print(f"Opening {PDF_PATH}...")
    doc = fitz.open(PDF_PATH)
    print(f"Total pages: {len(doc)}")

    manifest = {}
    all_issues = {}
    all_non_alt = {}

    for idx, cfg in enumerate(LOCATIONS_CONFIG):
        slug = cfg["slug"]
        name = cfg["name"]

        title, subtitle = get_metadata(doc, cfg["pages"][0])
        raw_tides, audit = extract_location(doc, cfg)
        classified = classify_tides(raw_tides)
        issues, non_alt = validate_data(classified, audit)

        status = "OK" if not issues else f"WARN: {'; '.join(issues)}"
        print(f"[{idx + 1:02d}/{len(LOCATIONS_CONFIG)}] {name:35s} | {len(classified):4d} tides | {status}")
        if issues:
            all_issues[slug] = issues
        if non_alt:
            all_non_alt[slug] = non_alt

        output_filename = f"tides_{slug}.json"
        output_path = os.path.join(OUT_DIR, output_filename)
        with open(output_path, "w") as f:
            json.dump({
                "location": name,
                "slug": slug,
                "year": YEAR,
                "title": title,
                "subtitle": subtitle,
                "source": "Government of Western Australia Department of Transport / Bureau of Meteorology",
                "extracted": datetime.now().isoformat(),
                "tides": classified
            }, f, indent=2)

        heights = [t["height"] for t in classified]
        min_h = min(heights) if heights else 0.0
        max_h = max(heights) if heights else 1.5

        slider_min = max(0.0, round(min_h - 0.1, 1))
        slider_max = round(max_h + 0.2, 1)

        manifest[slug] = {
            "id": slug,
            "name": name,
            "file": f"2027/{output_filename}",
            "title": title,
            "subtitle": subtitle,
            "minHeight": slider_min,
            "maxHeight": slider_max,
            "heightStep": 0.1,
            "tideCount": len(classified)
        }

    manifest_path = os.path.join(OUT_DIR, "locations.json")
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    print(f"\nSaved {manifest_path} ({len(manifest)} locations)")
    print(f"Locations with any issue: {len(all_issues)}")
    if all_non_alt:
        print("\nNon-alternating high/low samples:")
        for slug, pairs in list(all_non_alt.items())[:10]:
            print(f"  {slug}: {len(pairs)} pairs, e.g. {pairs[0]}")


if __name__ == "__main__":
    main()
