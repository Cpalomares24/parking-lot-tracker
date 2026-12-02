"""Export ParkSmart data from MySQL into the website's JavaScript data files.

The website (index.html + script.js) supports two exported datasets:

    data.js:
        PARKSMART_HOURLY and PARKSMART_GARAGES

    synthetic-data.js:
        SYNTHETIC_HOURLY and SYNTHETIC_GARAGES

This script rebuilds the appropriate file from MySQL, allowing the website
to display historical or simulated parking data. No backend server is needed.

Requires: schema.sql, occupancy data, schema_v2_special_cases.sql,
parking metadata and website_views.sql loaded in MySQL.

Usage:
    python export_data_js.py
    python export_data_js.py path/to/data.js

Synthetic dataset:
    MYSQL_DATABASE=parking_tracker_synthetic python export_data_js.py synthetic-data.js

Connection settings come from environment variables (same names as
import_data.py): MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD,
MYSQL_DATABASE. Anything not set is asked for or defaulted. No password is
ever written to a file.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from getpass import getpass

import mysql.connector


def connect():
    user = os.getenv('MYSQL_USER') or input('MySQL user [root]: ').strip() or 'root'
    password = os.getenv('MYSQL_PASSWORD')
    if password is None:
        password = getpass(f'MySQL password for {user}: ')
    return mysql.connector.connect(
        host=os.getenv('MYSQL_HOST', 'localhost'),
        port=int(os.getenv('MYSQL_PORT', '3306')),
        user=user,
        password=password,
        database=os.getenv('MYSQL_DATABASE', 'parking_tracker'),
    )


def fetch(cursor, sql):
    cursor.execute(sql)
    return cursor.fetchall()


# Export operating statuses using the existing MySQL function.
def fetch_parking_statuses(cur):
    dates = set()

    # Include the first occupancy date from the selected dataset.
    for row in fetch(cur, """
        SELECT DATE(MIN(recorded_at)) AS date_value
        FROM occupancy_reading
    """):
        if row['date_value'] is not None:
            dates.add(str(row['date_value']))

    # Include dates with special operating hours.
    for row in fetch(cur, """
        SELECT special_date AS date_value
        FROM lot_special_hours
        UNION
        SELECT holiday_date FROM holiday
    """):
        dates.add(str(row['date_value']))

    # Include dates covered by temporary closures.
    closures = fetch(cur, """
        SELECT DATE(starts_at) AS start_date,
               DATE(ends_at) AS end_date
        FROM lot_closure
    """)

    for closure in closures:
        current = closure['start_date']

        # Include one week of demonstration dates for
        # ongoing closures without an ending date.
        end = closure['end_date']

        if end is None:
            end = current + timedelta(days=7)

        while current <= end:
            dates.add(str(current))
            current += timedelta(days=1)

    statuses = {}

    # Let MySQL determine each garage's operating status.
    for date in sorted(dates):
        cur.execute("""
            SELECT p.lot_id, h.hour_of_day,
                   fn_lot_status(
                       p.lot_id,
                       TIMESTAMP(
                           %s,
                           MAKETIME(h.hour_of_day, 0, 0)
                       )
                   ) AS parking_status
            FROM v_lot_profile p
            CROSS JOIN v_overall_hourly h
            WHERE p.is_total = 0
        """, (date,))

        for row in cur.fetchall():
            lot_id = row['lot_id']
            hour = str(row['hour_of_day'])

            statuses.setdefault(lot_id, {})
            statuses[lot_id].setdefault(date, {})
            statuses[lot_id][date][hour] = row['parking_status']

    return statuses


def build(conn, is_synthetic=False):
    cur = conn.cursor(dictionary=True)

    overall = fetch(cur, """
        SELECT hour_of_day AS hour, avg_available_pct AS available
        FROM v_overall_hourly ORDER BY hour_of_day""")
    hourly = [{'hour': int(r['hour']), 'available': float(r['available'])} for r in overall]
    overall_by_hour = {h['hour']: h['available'] for h in hourly}
    if 14 not in overall_by_hour:
        raise SystemExit('No data for 14:00; the website needs that hour as its baseline.')

    per_lot = {}
    for r in fetch(cur, "SELECT lot_id, hour_of_day, avg_available_pct FROM v_lot_hourly"):
        per_lot.setdefault(r['lot_id'], {})[int(r['hour_of_day'])] = float(r['avg_available_pct'])

    profiles = fetch(cur, """
        SELECT lot_id, lot_code, display_name, area, capacity, parking_type, payment
        FROM v_lot_profile
        WHERE is_total = 0
        ORDER BY display_name""")

    parking_statuses = fetch_parking_statuses(cur)
    garages = []

    for p in profiles:
        lot_hours = per_lot.get(p['lot_id'], {})
        at14 = lot_hours.get(14, overall_by_hour[14])
        garages.append({
            'id': f"LOT-{p['lot_id']}",
            'name': p['display_name'],
            'code': p['lot_code'],
            'capacity': int(p['capacity']),
            'availabilityAt14': round(at14),
            'area': 'Simulated location' if is_synthetic else (p['area'] or 'Birmingham'),
            'parkingType': p['parking_type'],
            'payment': p['payment'],
            'statusByDate': parking_statuses.get(p['lot_id'], {}),
            # Extra field: per-hour availability for this lot.
            # script.js uses it instead of the 14:00-based estimate.
            'hourly': {str(h): v for h, v in sorted(lot_hours.items())},
        })

    cur.close()
    return hourly, garages


def write_js(path, hourly, garages, database, is_synthetic=False):
    stamp = datetime.now().strftime('%Y-%m-%d %H:%M')

    # Use separate constant names so both datasets can be loaded together.
    prefix = 'SYNTHETIC' if is_synthetic else 'PARKSMART'

    with open(path, 'w', encoding='utf-8') as f:
        f.write(f'// GENERATED by export_data_js.py from the {database} MySQL database\n')
        f.write(f'// on {stamp}. Do not edit by hand; re-run the script instead.\n')

        if is_synthetic:
            f.write('// Occupancy: generated synthetic parking data, quality_flag = OK only.\n')
            f.write('// Parking metadata comes from generate_parking_metadata.py.\n')
        else:
            f.write('// Occupancy: UCI Parking Birmingham (Oct-Dec 2016), quality_flag = OK only.\n')
            f.write('// Parking type and payment come from SAMPLE rules in sample_data.sql.\n')

        f.write(f'const {prefix}_HOURLY = ')
        f.write(json.dumps(hourly, indent=2))
        f.write(f';\n\nconst {prefix}_GARAGES = ')
        f.write(json.dumps(garages, indent=2))
        f.write(';\n')


def main():
    database = os.getenv('MYSQL_DATABASE', 'parking_tracker')
    is_synthetic = database == 'parking_tracker_synthetic'

    # Select the correct default filename for the database.
    default_file = 'synthetic-data.js' if is_synthetic else 'data.js'
    out = sys.argv[1] if len(sys.argv) > 1 else default_file

    # Prevent accidentally overwriting the other dataset.
    if is_synthetic and os.path.basename(out) == 'data.js':
        raise SystemExit('Use synthetic-data.js when exporting the synthetic database.')

    if not is_synthetic and os.path.basename(out) == 'synthetic-data.js':
        raise SystemExit('Use the synthetic database to export synthetic-data.js.')

    try:
        conn = connect()
    except mysql.connector.Error as exc:
        raise SystemExit(f'Could not connect to MySQL: {exc}')
    try:
        hourly, garages = build(conn, is_synthetic)
    finally:
        conn.close()

    write_js(out, hourly, garages, database, is_synthetic)
    print(f'Wrote {out}: {len(hourly)} hours, {len(garages)} lots')


if __name__ == '__main__':
    main()
