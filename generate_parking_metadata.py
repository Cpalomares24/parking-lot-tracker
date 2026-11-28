"""Generate reproducible ParkSmart v2 metadata SQL for an occupancy CSV.

Run the SQL only after importing the corresponding occupancy.csv and applying
schema_v2_special_cases.sql. Never modifies a database itself.
"""
import argparse
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

PROFILES = ('campus', 'shopping', 'commuter', 'event', 'overnight')
REASONS = ('EVENT', 'MAINTENANCE', 'WEATHER', 'HOLIDAY')


def literal(value):
    """Quote generated values for MySQL (no external SQL input is accepted)."""
    if value is None:
        return 'NULL'
    return "'" + str(value).replace('\\', '\\\\').replace("'", "''") + "'"


def generate(csv_path='data/synthetic/occupancy.csv', output='data/synthetic/metadata.sql',
             seed=42, overwrite=False, database='parking_tracker_test'):
    if not database.replace('_', '').isalnum() or not (database[0].isalpha() or database[0] == '_'):
        raise ValueError('invalid database identifier')
    source = Path(csv_path)
    destination = Path(output)
    if source.resolve() == destination.resolve():
        raise ValueError('output must differ from input CSV')
    if destination.exists() and not overwrite:
        raise FileExistsError('metadata output exists; use --overwrite')
    lots = {}
    earliest = None
    with source.open(newline='', encoding='utf-8-sig') as handle:
        reader = csv.DictReader(handle)
        required = {'SystemCodeNumber', 'Capacity', 'Occupancy', 'LastUpdated'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('occupancy CSV is missing required columns')
        for row in reader:
            code = row['SystemCodeNumber'].strip()
            capacity = int(row['Capacity'])
            when = datetime.strptime(row['LastUpdated'].strip(), '%Y-%m-%d %H:%M:%S')
            if not code or len(code) > 32 or capacity <= 0:
                raise ValueError('invalid lot code or capacity')
            if code in lots and lots[code] != capacity:
                raise ValueError('inconsistent lot capacity')
            lots[code] = capacity
            if earliest is None or when < earliest:
                earliest = when
    if not lots:
        raise ValueError('occupancy CSV contains no readings')
    rng = random.Random(seed)
    start = earliest.date()
    end = start + timedelta(days=7)
    # Use stable input order, matching the Stage 1 generator's profile rotation.
    lines = [
        '-- GENERATED synthetic ParkSmart metadata; never use on production data.',
        '-- Requires v2 schema and pre-imported occupancy.csv lots.',
        '-- Adds records only for SYN_ lots in this CSV; no DELETE or DROP.',
        f'USE `{database}`;',
        'START TRANSACTION;',
        '-- Lookup types needed by generated metadata (also present in sample_data.sql).',
        'INSERT INTO requirement_type (code,name,description) VALUES '
        "('PERMIT','Permit required','Only vehicles with a valid parking permit'),"
        "('RESERVED','Reserved parking','Spaces reserved in advance') "
        'ON DUPLICATE KEY UPDATE requirement_type_id=requirement_type_id;',
    ]
    for index, (code, capacity) in enumerate(lots.items()):
        if not code.startswith('SYN_'):
            raise ValueError('metadata generator accepts only SYN_ lot codes')
        profile = PROFILES[index % len(PROFILES)]
        lot = f'(SELECT lot_id FROM parking_lot WHERE lot_code={literal(code)})'
        lines.append(f'-- {code}: {profile}')
        lines.append(f'UPDATE parking_lot SET display_name={literal(profile.title() + " Parking " + str(index+1))} WHERE lot_code={literal(code)};')
        for dow in range(1, 8):
            if profile == 'campus' and dow == 7:
                continue
            if profile == 'overnight':
                opens, closes = '20:00:00', '06:00:00'
            elif profile == 'event':
                opens, closes = '12:00:00', '23:00:00'
            elif profile == 'shopping':
                opens, closes = '09:00:00', '22:00:00'
            else:
                opens, closes = '06:00:00', '19:00:00'
            lines.append('INSERT INTO lot_hours (lot_id,day_of_week,open_time,close_time,effective_from) '
                         f'VALUES ({lot},{dow},{literal(opens)},{literal(closes)},{literal(start)});')
        # One whole-lot access rule per restricted profile.
        rule = 'PERMIT' if profile == 'campus' else ('RESERVED' if profile == 'event' else None)
        if rule:
            lines.append('INSERT INTO lot_requirement (lot_id,requirement_type_id,spaces_count,effective_from) '
                         f'VALUES ({lot},(SELECT requirement_type_id FROM requirement_type WHERE code={literal(rule)}),NULL,{literal(start)});')
        paid = profile not in ('campus',)
        amount = '2.50' if paid else '0.00'
        lines.append('INSERT INTO rate_plan (lot_id,plan_name,start_time,end_time,rate_amount,rate_unit,effective_from) '
                     f'VALUES ({lot},{literal("Synthetic hourly" if paid else "Synthetic free")},'
                     f"'00:00:00','23:59:59',{amount},{literal('PER_HOUR' if paid else 'FLAT')},{literal(start)});")
        if paid:
            lines.append('INSERT INTO lot_requirement (lot_id,requirement_type_id,spaces_count,effective_from) '
                         f"VALUES ({lot},(SELECT requirement_type_id FROM requirement_type WHERE code='PAID'),NULL,{literal(start)});")
        # Cover full and partial closures without exceeding lot capacity.
        if index % 4 == 0:
            reason = REASONS[rng.randrange(len(REASONS))]
            closure_day = start + timedelta(days=2)
            kind = 'PARTIAL' if index % 8 == 0 else 'FULL'
            spaces = str(max(1, min(capacity, capacity // 5))) if kind == 'PARTIAL' else 'NULL'
            lines.append('INSERT INTO lot_closure (lot_id,starts_at,ends_at,closure_type,spaces_closed,closure_reason_id,reason) '
                         f'VALUES ({lot},{literal(str(closure_day)+" 12:00:00")},{literal(str(closure_day)+" 16:00:00")},'
                         f"{literal(kind)},{spaces},(SELECT closure_reason_id FROM closure_reason WHERE code={literal(reason)}),'Synthetic demo');")
        # Special schedule on a dated holiday, using existing lookup records.
        if index % 3 == 0:
            holiday = start + timedelta(days=5)
            lines.append('INSERT INTO holiday (holiday_date,name) '
                         f'VALUES ({literal(holiday)},\'Synthetic demonstration holiday\') '
                         'ON DUPLICATE KEY UPDATE holiday_id=holiday_id;')
            closed = index % 2 == 0
            opens, closes = ('NULL', 'NULL') if closed else ("'10:00:00'", "'14:00:00'")
            lines.append('INSERT INTO lot_special_hours (lot_id,special_date,is_closed,open_time,close_time,holiday_id,note) '
                         f'VALUES ({lot},{literal(holiday)},{1 if closed else 0},{opens},{closes},'
                         f'(SELECT holiday_id FROM holiday WHERE holiday_date={literal(holiday)} '
                         "AND name='Synthetic demonstration holiday'),'Synthetic demo');")
    lines.append('COMMIT;')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {'lots': len(lots), 'metadata': destination}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', default='data/synthetic/occupancy.csv')
    parser.add_argument('--output', default='data/synthetic/metadata.sql')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--database', default='parking_tracker_test', help='Target database in generated SQL')
    parser.add_argument('--overwrite', action='store_true')
    args = parser.parse_args()
    try:
        result = generate(args.csv, args.output, args.seed, args.overwrite, args.database)
    except (ValueError, OSError, OverflowError) as exc:
        parser.error(str(exc))
    print(f"Generated metadata for {result['lots']} lots: {result['metadata']}")


if __name__ == '__main__':
    main()
