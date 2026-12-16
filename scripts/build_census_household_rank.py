#!/usr/bin/env python3
"""Generate US + state household income percentiles from official ACS 1-year PUMS housing files.

Population: occupied housing units (TYPEHUGQ == 1, excludes group quarters and
vacant units) with positive household income HINCP. Dollars are multiplied by
ADJINC/1,000,000; rank is weighted by the household weight WGTP.
Never substitute, extrapolate, or fabricate missing states.
Source: https://www.census.gov/programs-surveys/acs/microdata/access/2024.html

Usage:
 python3 scripts/build_census_household_rank.py --download --output data/income-census-household-2024.json
 python3 scripts/build_census_household_rank.py --input-dir /path/to/official-zips --states AZ,CA --output /tmp/hh.json
"""
import argparse
import csv
import io
import json
import math
import sys
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_census_rank import PERCENTILES, SOURCE, STATES, YEAR, weighted_percentiles  # noqa: E402


def archive_rows(binary, state):
    with zipfile.ZipFile(io.BytesIO(binary)) as archive:
        files = [f for f in archive.namelist() if f.lower().endswith('.csv') and not f.startswith('__MACOSX')]
        if len(files) != 1:
            raise ValueError(f'{state}: expected 1 housing CSV, got {files}')
        with archive.open(files[0]) as handle:
            reader = csv.DictReader(io.TextIOWrapper(handle, encoding='utf-8-sig', newline=''))
            columns = set(reader.fieldnames or [])
            needed = {'HINCP', 'WGTP', 'TYPEHUGQ', 'ADJINC'}
            if not needed.issubset(columns):
                raise ValueError(f'{state}: missing {sorted(needed - columns)}')
            seen = 0
            for row in reader:
                if (row['TYPEHUGQ'] or '').strip() != '1' or not (row['HINCP'] or '').strip():
                    continue
                amount = float(row['HINCP'])
                weight = int(row['WGTP'] or 0)
                adj = float(row['ADJINC'] or 0)
                if amount <= 0 or weight <= 0 or adj <= 0:
                    continue
                income = round(amount * adj / 1_000_000)
                if income <= 0 or not math.isfinite(income):
                    continue
                seen += 1
                yield income, weight
            if not seen:
                raise ValueError(f'{state}: no eligible household records')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--download', action='store_true', help='Download zip files from official Census FTP over HTTPS')
    parser.add_argument('--input-dir', type=Path, help='Offline directory of original csv_hXX.zip files')
    parser.add_argument('--states', default=','.join(STATES), help='Comma-separated list; full production requires all 51')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    if args.download == bool(args.input_dir):
        parser.error('Specify exactly one of --download or --input-dir')
    states = args.states.upper().split(',')
    if len(states) != len(set(states)) or any(s not in STATES for s in states):
        parser.error('Duplicate or unknown states')
    result = {'schema': 2, 'incomeYear': YEAR, 'editionYear': YEAR,
              'source': 'https://www.census.gov/programs-surveys/acs/microdata/access/2024.html',
              'sourceFiles': SOURCE + 'csv_h{state}.zip',
              'metric': 'HINCP', 'weight': 'WGTP', 'inflationAdjuster': 'ADJINC',
              'population': 'Occupied households (no group quarters) with positive total household income',
              'percentiles': PERCENTILES, 'values': {}, 'sampleCounts': {}}
    all_rows = []
    for state in states:
        name = f'csv_h{state.lower()}.zip'
        if args.download:
            url = SOURCE + name
            print('Downloading', url, flush=True)
            request = urllib.request.Request(url, headers={'User-Agent': 'SalaryFlowPUMSDataBuild/1.0'})
            with urllib.request.urlopen(request, timeout=180) as response:
                raw = response.read()
        else:
            raw = (args.input_dir / name).read_bytes()
        records = list(archive_rows(raw, state))
        if len(records) < 10:
            raise ValueError(f'{state}: insufficient records ({len(records)})')
        result['sampleCounts'][state] = len(records)
        all_rows.extend(records)
        result['values'][state] = weighted_percentiles(records)
        print(state, len(records), 'median', result['values'][state][49], flush=True)
    if set(states) == set(STATES):
        result['sampleCounts']['US'] = len(all_rows)
        result['values']['US'] = weighted_percentiles(all_rows)
        if len(all_rows) < 100_000:
            raise ValueError('US sample unexpectedly small')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, separators=(',', ':')) + '\n', encoding='utf-8')
    print('Generated', args.output, 'from', len(states), 'Census state housing files', flush=True)


if __name__ == '__main__':
    main()
