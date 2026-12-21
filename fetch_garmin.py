import json, os, sys
from datetime import datetime, timedelta
from garminconnect import Garmin

email = os.environ.get('GARMIN_EMAIL')
password = os.environ.get('GARMIN_PASSWORD')

if not email or not password:
    print("GARMIN_EMAIL and GARMIN_PASSWORD must be set before running this script.", file=sys.stderr)
    print("Example:", file=sys.stderr)
    print("  set GARMIN_EMAIL=your_email@example.com", file=sys.stderr)
    print("  set GARMIN_PASSWORD=your_password", file=sys.stderr)
    print("  python fetch_garmin.py", file=sys.stderr)
    sys.exit(1)

try:
    client = Garmin(email, password)
    client.login()
    print("Login OK")
except Exception as e:
    print(f"Login failed: {e}", file=sys.stderr)
    sys.exit(1)

# Use tomorrow as end to catch JST activities (UTC+9 offset)
end = datetime.today() + timedelta(days=2)
start = end - timedelta(days=152)

print(f"Fetching {start.strftime('%Y-%m-%d')} to {end.strftime('%Y-%m-%d')}")

try:
    activities = client.get_activities_by_date(
        start.strftime('%Y-%m-%d'),
        end.strftime('%Y-%m-%d')
    )
    print(f"Fetched {len(activities)} activities")
except Exception as e:
    print(f"Fetch failed: {e}", file=sys.stderr)
    sys.exit(1)

# Also get the 20 most recent to ensure latest are included
try:
    recent = client.get_activities(0, 20)
    print(f"Also fetched {len(recent)} recent activities")
    # Merge: add recent activities not already in the list
    existing_ids = {a.get('activityId') for a in activities}
    for a in recent:
        if a.get('activityId') not in existing_ids:
            activities.append(a)
            existing_ids.add(a.get('activityId'))
    print(f"Total after merge: {len(activities)} activities")
except Exception as e:
    print(f"Recent fetch warning: {e}")

type_map = {
    'running': '\u30e9\u30f3',
    'trail_running': '\u30e9\u30f3',
    'treadmill_running': '\u30c8\u30ec\u30c3\u30c9\u30df\u30eb',
    'cycling': '\u30ed\u30fc\u30c9\u30b5\u30a4\u30af\u30ea\u30f3\u30b0',
    'road_biking': '\u30ed\u30fc\u30c9\u30b5\u30a4\u30af\u30ea\u30f3\u30b0',
    'indoor_cycling': '\u5c4b\u5185\u30d0\u30a4\u30af',
    'virtual_ride': '\u4eee\u60f3\u30b5\u30a4\u30af\u30ea\u30f3\u30b0',
    'mountain_biking': '\u30de\u30a6\u30f3\u30c6\u30f3\u30d0\u30a4\u30af',
    'swimming': '\u30d7\u30fc\u30eb\u30b9\u30a4\u30e0',
    'open_water_swimming': '\u5c4b\u5916\u30b9\u30a4\u30e0',
    'lap_swimming': '\u30d7\u30fc\u30eb\u30b9\u30a4\u30e0',
    'walking': '\u30a6\u30a9\u30fc\u30af',
    'strength_training': '\u7b4b\u529b\u30c8\u30ec\u30fc\u30cb\u30f3\u30b0',
    'multi_sport': '\u30de\u30eb\u30c1\u30b9\u30dd\u30fc\u30c4',
    'triathlon': '\u30de\u30eb\u30c1\u30b9\u30dd\u30fc\u30c4',
    'indoor_rowing': '\u30ed\u30fc\u30a4\u30f3\u30b0',
    'yoga': '\u30e8\u30ac',
    'jump_rope': '\u306a\u308f\u3068\u3073',
    'fitness_equipment': '\u30d5\u30a3\u30c3\u30c8\u30cd\u30b9',
}

out = []
for a in activities:
    atype = a.get('activityType', {}).get('typeKey', 'other')
    jp_type = type_map.get(atype, atype)
    dist_m = a.get('distance', 0) or 0
    duration_s = a.get('duration', 0) or 0
    avg_hr = a.get('averageHR', None)
    max_hr = a.get('maxHR', None)
    tss = a.get('trainingStressScore', 0) or 0
    np_val = a.get('normPower', None)
    start_local = (a.get('startTimeLocal', '') or '')[:10]
    if not start_local:
        continue
    out.append({
        'type': jp_type,
        'date': start_local,
        'dist': round(dist_m / 1000, 3),
        'time': round(duration_s / 60, 2),
        'avgHR': int(avg_hr) if avg_hr else None,
        'maxHR': int(max_hr) if max_hr else None,
        'np': int(np_val) if np_val else None,
        'tss': float(tss),
        'p20': None,
        'name': a.get('activityName', '')
    })

# Sort by date descending
out.sort(key=lambda x: x['date'], reverse=True)

if out:
    print(f"Date range: {out[-1]['date']} to {out[0]['date']}")

with open('activities.json', 'w') as f:
    json.dump(out, f, ensure_ascii=False, indent=2)

print(f"Saved {len(out)} activities to activities.json")

# --- Heart rate / sleep for morning notification ---
from datetime import timezone

JST = timezone(timedelta(hours=9))
today_jst = datetime.now(JST).date()

def fetch_day_hr(d):
    """Return dict for one date (JST) or None values when unavailable."""
    ds = d.strftime('%Y-%m-%d')
    result = {
        'date': ds,
        'sleep_start': None,
        'sleep_end': None,
        'pre_wake_hr': None,
        'pre_wake_hr_at': None,
        'resting_hr': None,
    }
    sleep_end_ms = None
    try:
        sleep = client.get_sleep_data(ds) or {}
        dto = sleep.get('dailySleepDTO') or {}
        start_ms = dto.get('sleepStartTimestampGMT')
        sleep_end_ms = dto.get('sleepEndTimestampGMT')
        if start_ms:
            result['sleep_start'] = datetime.fromtimestamp(start_ms / 1000, JST).isoformat()
        if sleep_end_ms:
            result['sleep_end'] = datetime.fromtimestamp(sleep_end_ms / 1000, JST).isoformat()
        if dto.get('restingHeartRate'):
            result['resting_hr'] = int(dto['restingHeartRate'])
    except Exception as e:
        print(f"Sleep fetch warning {ds}: {e}")
    try:
        hr = client.get_heart_rates(ds) or {}
        if result['resting_hr'] is None and hr.get('restingHeartRate'):
            result['resting_hr'] = int(hr['restingHeartRate'])
        values = sorted(
            (v for v in (hr.get('heartRateValues') or []) if v and v[1] is not None),
            key=lambda v: v[0],
        )
        if sleep_end_ms and values:
            before = [v for v in values if v[0] < sleep_end_ms]
            if before:
                ts, bpm = before[-1]
                result['pre_wake_hr'] = int(bpm)
                result['pre_wake_hr_at'] = datetime.fromtimestamp(ts / 1000, JST).isoformat()
    except Exception as e:
        print(f"Heart rate fetch warning {ds}: {e}")
    return result

try:
    hr_out = fetch_day_hr(today_jst)
    history = []
    for i in range(7, 0, -1):
        d = today_jst - timedelta(days=i)
        day = fetch_day_hr(d)
        history.append({
            'date': day['date'],
            'resting_hr': day['resting_hr'],
            'pre_wake_hr': day['pre_wake_hr'],
        })
    hr_out['resting_hr_history'] = history
    hr_out['fetched_at'] = datetime.now(JST).isoformat()
    with open('heart_rate.json', 'w') as f:
        json.dump(hr_out, f, ensure_ascii=False, indent=2)
    print(f"Saved heart_rate.json: {hr_out['date']} pre_wake={hr_out['pre_wake_hr']} resting={hr_out['resting_hr']}")
except Exception as e:
    print(f"Heart rate section failed: {e}")
