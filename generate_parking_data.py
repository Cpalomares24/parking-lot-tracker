"""Generate reproducible synthetic occupancy CSV files for ParkSmart.

Outputs are compatible with the existing import_data.py CSV interface.
No database connection is made.
"""
import argparse
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

PROFILES = ('campus', 'shopping', 'commuter', 'event', 'overnight')


def generate(output, lots=10, readings=168, interval=60, seed=42,
             start='2026-11-01 00:00:00', anomalies=0.0, overwrite=False):
    if lots < 1 or readings < 1 or interval < 1:
        raise ValueError('lots, readings, and interval must be positive')
    if not 0 <= anomalies <= 1:
        raise ValueError('anomalies must be between 0 and 1')
    if lots * readings > 2_000_000:
        raise ValueError('more than 2 million readings; choose a smaller dataset')
    start_at = datetime.strptime(start, '%Y-%m-%d %H:%M:%S')
    # Reject timestamp overflow before writing any output files.
    start_at + timedelta(minutes=(readings - 1) * interval)
    out = Path(output)
    if out.exists() and not out.is_dir():
        raise ValueError('output path exists and is not a directory')
    paths = (out / 'occupancy.csv',)
    if not overwrite and any(p.exists() for p in paths):
        raise FileExistsError('output already exists; use --overwrite to replace generated files')
    rng = random.Random(seed)
    specs = []
    for i in range(lots):
        profile = PROFILES[i % len(PROFILES)]
        capacity = rng.randint(5, 30) * 10
        specs.append((f'SYN_{seed & 0xffffffff:08X}_{i+1:05d}', capacity, profile))

    out.mkdir(parents=True, exist_ok=True)
    # Open files after validation; no database connection or destructive SQL.
    with paths[0].open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle, lineterminator='\n')
        writer.writerow(('SystemCodeNumber', 'Capacity', 'Occupancy', 'LastUpdated'))
        for code, capacity, profile in specs:
            baseline = rng.uniform(-0.07, 0.07)
            for j in range(readings):
                at = start_at + timedelta(minutes=j * interval)
                hour, weekend = at.hour, at.weekday() >= 5
                if profile == 'campus':
                    demand = 0.72 if 8 <= hour < 17 and not weekend else 0.13
                elif profile == 'shopping':
                    demand = 0.78 if 11 <= hour < 20 and weekend else (0.57 if 10 <= hour < 20 else 0.10)
                elif profile == 'commuter':
                    demand = 0.85 if 7 <= hour < 18 and not weekend else 0.12
                elif profile == 'event':
                    demand = 0.83 if 17 <= hour < 23 and at.day % 4 == 0 else 0.19
                else:
                    demand = 0.58 if hour >= 20 or hour < 7 else 0.31
                occupancy = round(capacity * max(0, min(1, demand + baseline + rng.gauss(0, 0.065))))
                if rng.random() < anomalies:
                    occupancy = -rng.randint(1, 5) if rng.random() < 0.5 else capacity + rng.randint(1, 10)
                writer.writerow((code, capacity, occupancy, at.strftime('%Y-%m-%d %H:%M:%S')))

    return {'lots': lots, 'readings': lots * readings, 'occupancy': paths[0]}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default='data/synthetic')
    parser.add_argument('--lots', type=int, default=10)
    parser.add_argument('--readings', type=int, default=168, help='Readings per lot')
    parser.add_argument('--interval', type=int, default=60, help='Minutes between readings')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--start', default='2026-11-01 00:00:00')
    parser.add_argument('--anomalies', type=float, default=0.0)
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()
    try:
        result = generate(args.output, args.lots, args.readings, args.interval,
                          args.seed, args.start, args.anomalies, args.overwrite)
    except (ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))
    print(f"Generated {result['lots']} lots and {result['readings']} readings")
    print(f"Occupancy: {result['occupancy']}")


if __name__ == '__main__':
    main()
