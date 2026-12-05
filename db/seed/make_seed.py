#!/usr/bin/env python3
"""Generate seed_synthetic.sql: synthetic demo data for every table (SY-005), set in Hsinchu City.

Six services: hospital appointments, home care visits, remote diagnosis, pickups to the hospital,
emergency transport to the ER, and urgent assignment of a doctor. One hospital.

    python3 make_seed.py                # writes seed_synthetic.sql next to this file

Python standard library only. The output is deterministic (fixed random seed), so every
teammate gets the same rows and ids. All dates are relative to the day the SQL is RUN
(Asia/Taipei), so "today's routes" are always today. Nothing here is a real person:
names are random combinations, phones/IDs are made up, e-mails use example.com.

Load order: schema_tables.sql -> 20_reference_data.sql -> (optional) hsinchu_roads.sql -> this file.
With the road network loaded, homes snap to real roads, get real street names, and routes
follow real roads (pgr_dijkstra). Without it, routes are straight-line placeholders.
"""
import hashlib, json, math, os, random

R = random.Random(20261205)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'seed_synthetic.sql')
PASSWORD = 'demo1234'          # every demo login
# Argon2id hash of PASSWORD, made once with argon2-cffi (PasswordHasher defaults), as SY-002 requires.
# PostgreSQL can't make Argon2 hashes, so it is stored here. All demo accounts share it.
PASSWORD_HASH = '$argon2id$v=19$m=65536,t=3,p=4$SI4tJ0bCw4hnAN4/d6lY4w$t8YlQ4Lpgvvg0EfpDzishunldb1KsyBSb2w99DqINlY'


class S(str):
    """Raw SQL expression (not quoted)."""


def lit(v):
    if v is None: return 'NULL'
    if isinstance(v, S): return str(v)
    if isinstance(v, bool): return 'true' if v else 'false'
    if isinstance(v, (int, float)): return repr(v)
    if isinstance(v, (dict, list)): return lit(json.dumps(v, ensure_ascii=False)) + '::jsonb'
    return "'" + str(v).replace("'", "''") + "'"


def hm(minutes):
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def T(day, minutes, plus=None):
    """Timestamp: local Taipei clock time on (today + day)."""
    e = f"pg_temp.ts({day},'{hm(minutes)}')"
    return S(f"({e} + interval '{plus}')" if plus else e)


def D(day):
    return S(f'pg_temp.day({day})')


def NOW(delta=None):
    return S(f"(now() {delta})" if delta else 'now()')


def sha(*parts):
    return hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()


out = []
def emit(s=''): out.append(s)


def insert(table, cols, rows, suffix=''):
    for i in range(0, len(rows), 200):
        chunk = rows[i:i + 200]
        vals = ',\n'.join('  (' + ', '.join(lit(r[c]) for c in cols) + ')' for r in chunk)
        emit(f'INSERT INTO {table} ({", ".join(cols)}) VALUES\n{vals}{suffix};')
    emit()


# ============================================================ fixed reference data
# Areas are simplified rectangles around Hsinchu City's three districts (not official boundaries).
AREAS = [
    (1, 'North District patrol zone', 'patrol', '08:00', '22:00', (120.900, 24.805, 120.975, 24.860)),
    (2, 'East District patrol zone', 'patrol', '08:00', '22:00', (120.975, 24.760, 121.035, 24.830)),
    (3, 'Xiangshan District patrol zone', 'patrol', '07:00', '22:00', (120.880, 24.725, 120.975, 24.805)),
    (4, 'North & City Centre practice zone', 'practice', None, None, (120.900, 24.790, 120.990, 24.860)),
    (5, 'East & Science Park practice zone', 'practice', None, None, (120.975, 24.760, 121.035, 24.830)),
    (6, 'Xiangshan practice zone', 'practice', None, None, (120.880, 24.725, 120.975, 24.805)),
]
# zone: patrol area, practice area, district name, box where homes are placed (inside both areas)
ZONES = {
    'N': dict(patrol=1, practice=4, district='North', box=(120.948, 24.812, 120.968, 24.835), cars=[1, 2]),
    'E': dict(patrol=2, practice=5, district='East', box=(120.982, 24.772, 121.015, 24.808), cars=[3, 4]),
    'X': dict(patrol=3, practice=6, district='Xiangshan', box=(120.928, 24.765, 120.958, 24.795), cars=[5, 6]),
}
SPECIALTIES = [
    ('FM', 'Family medicine', None), ('GER', 'Geriatrics', None), ('CARD', 'Cardiology', 'ecg'),
    ('RESP', 'Pulmonology', 'oxygen'), ('WOUND', 'Wound care', 'wound_kit'), ('PALL', 'Palliative care', 'infusion_pump'),
]
SPEC_EQ = {c: e for c, _, e in SPECIALTIES}
CONDITIONS = {
    'FM': [('I10', 'Essential hypertension'), ('E11.9', 'Type 2 diabetes mellitus'),
           ('J06.9', 'Acute upper respiratory infection'), ('K59.0', 'Constipation')],
    'GER': [('F03', 'Dementia, unspecified'), ('M81.0', 'Age-related osteoporosis'), ('R26.8', 'Gait abnormality')],
    'CARD': [('I50.9', 'Heart failure'), ('I48.9', 'Atrial fibrillation'), ('I25.1', 'Coronary artery disease')],
    'RESP': [('J44.1', 'COPD with acute exacerbation'), ('J18.9', 'Pneumonia'), ('J45.9', 'Asthma')],
    'WOUND': [('L89.1', 'Pressure ulcer, stage 2'), ('E11.621', 'Diabetic foot ulcer'), ('T81.4', 'Post-procedure wound infection')],
    'PALL': [('C34.9', 'Lung cancer, palliative care'), ('C18.9', 'Colon cancer, palliative care'), ('R52', 'Chronic pain')],
}
DRUGS = {
    'FM': [('Amlodipine', '5 mg', 'once daily'), ('Metformin', '500 mg', 'twice daily'), ('Acetaminophen', '500 mg', 'every 6 h as needed')],
    'GER': [('Donepezil', '5 mg', 'once nightly'), ('Calcium carbonate', '600 mg', 'twice daily'), ('Vitamin D3', '1000 IU', 'once daily')],
    'CARD': [('Furosemide', '40 mg', 'once daily'), ('Apixaban', '5 mg', 'twice daily'), ('Bisoprolol', '2.5 mg', 'once daily')],
    'RESP': [('Tiotropium inhaler', '18 mcg', 'once daily'), ('Amoxicillin', '500 mg', 'three times daily'), ('Salbutamol inhaler', '100 mcg', 'as needed')],
    'WOUND': [('Silver sulfadiazine cream', '1%', 'daily dressing'), ('Cephalexin', '500 mg', 'four times daily')],
    'PALL': [('Morphine oral solution', '5 mg', 'every 4 h as needed'), ('Ondansetron', '4 mg', 'every 8 h as needed')],
}
EQUIPMENT = [  # id, name, type
    (1, 'Portable ECG monitor', 'ecg'), (2, 'Portable oxygen concentrator', 'oxygen'), (3, 'Wound care kit', 'wound_kit'),
    (4, 'Infusion pump', 'infusion_pump'), (5, 'AED defibrillator', 'aed'), (6, 'Vital signs monitor', 'vitals'),
    (7, 'Wheelchair lift', 'wheelchair_lift'), (8, 'Stretcher', 'stretcher'),
]
# car -> {equipment_id: status}
CAR_EQ = {
    1: {5: 'ok', 6: 'ok', 1: 'ok', 2: 'ok', 7: 'ok', 8: 'ok'},
    2: {5: 'ok', 6: 'ok', 2: 'expired', 3: 'ok', 8: 'ok'},  # expired oxygen: car 2 can't serve RESP (GFR-008)
    3: {5: 'ok', 6: 'ok', 1: 'ok', 4: 'ok', 7: 'ok'},
    4: {5: 'ok', 6: 'ok', 3: 'ok', 2: 'ok', 8: 'ok'},
    5: {5: 'ok', 6: 'ok', 2: 'ok', 3: 'ok', 7: 'ok', 8: 'ok'},
    6: {5: 'ok', 6: 'ok', 2: 'ok', 1: 'broken', 7: 'ok'},   # broken ECG
}
CAR_ZONE = {1: 'N', 2: 'N', 3: 'E', 4: 'E', 5: 'X', 6: 'X'}

SURNAMES = '陳林黃張李王吳劉蔡楊許鄭謝郭洪曾邱廖賴徐周葉蘇莊呂江何蕭羅高潘簡朱鍾彭'
GIVEN = '怡君雅婷志明家豪淑芬美玲建宏冠宇俊傑宗翰承恩詠晴思妤柏翰品妍子涵宇軒佳穎文雄秀英國華玉蘭金鳳春梅'
used_names = set()


# Names are written in Hanyu Pinyin (surname first), e.g. "Chen Yijun". The Chinese characters are
# only used to draw realistic name combinations.
PINYIN = {
    '陳': 'Chen', '林': 'Lin', '黃': 'Huang', '張': 'Zhang', '李': 'Li', '王': 'Wang', '吳': 'Wu', '劉': 'Liu',
    '蔡': 'Cai', '楊': 'Yang', '許': 'Xu', '鄭': 'Zheng', '謝': 'Xie', '郭': 'Guo', '洪': 'Hong', '曾': 'Zeng',
    '邱': 'Qiu', '廖': 'Liao', '賴': 'Lai', '徐': 'Xu', '周': 'Zhou', '葉': 'Ye', '蘇': 'Su', '莊': 'Zhuang',
    '呂': 'Lyu', '江': 'Jiang', '何': 'He', '蕭': 'Xiao', '羅': 'Luo', '高': 'Gao', '潘': 'Pan', '簡': 'Jian',
    '朱': 'Zhu', '鍾': 'Zhong', '彭': 'Peng',
    '怡': 'yi', '君': 'jun', '雅': 'ya', '婷': 'ting', '志': 'zhi', '明': 'ming', '家': 'jia', '豪': 'hao',
    '淑': 'shu', '芬': 'fen', '美': 'mei', '玲': 'ling', '建': 'jian', '宏': 'hong', '冠': 'guan', '宇': 'yu',
    '俊': 'jun', '傑': 'jie', '宗': 'zong', '翰': 'han', '承': 'cheng', '恩': 'en', '詠': 'yong', '晴': 'qing',
    '思': 'si', '妤': 'yu', '柏': 'bo', '品': 'pin', '妍': 'yan', '子': 'zi', '涵': 'han', '軒': 'xuan',
    '佳': 'jia', '穎': 'ying', '文': 'wen', '雄': 'xiong', '秀': 'xiu', '英': 'ying', '國': 'guo', '華': 'hua',
    '玉': 'yu', '蘭': 'lan', '金': 'jin', '鳳': 'feng', '春': 'chun', '梅': 'mei',
}


def pinyin_name(zh):
    return f"{PINYIN[zh[0]]} {(PINYIN[zh[1]] + PINYIN[zh[2]]).capitalize()}"


def name():
    while True:
        n = R.choice(SURNAMES) + R.choice(GIVEN) + R.choice(GIVEN)
        if n not in used_names and n[1] != n[2]:
            used_names.add(n)
            return pinyin_name(n)


def phone():
    return f'09{R.randint(10, 99)}-{R.randint(100, 999)}-{R.randint(100, 999)}'


def haversine_km(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def rand_point(box):
    w, s, e, n = box
    return round(R.uniform(w, e), 6), round(R.uniform(s, n), 6)


# ============================================================ build rows
locations = []
def add_location(kind, lon, lat, address):
    lid = len(locations) + 1
    locations.append(dict(location_id=lid, address=address, location_type=kind,
                          geom=S(f'ST_SetSRID(ST_MakePoint({lon}, {lat}), 4326)')))
    return lid


def synthetic_address(zone_key):
    return f"Synthetic address, {ZONES[zone_key]['district']} District, Hsinchu City"


HOSPITAL_XY = (120.9705, 24.8045)   # the one hospital, in the city centre; all doctors work here
hospital = add_location('clinic', *HOSPITAL_XY, 'Hsinchu General Hospital (synthetic), East District, Hsinchu City')
depot = {z: add_location('depot', *rand_point(ZONES[z]['box']), f"Patrol car depot, {ZONES[z]['district']} District, Hsinchu City (synthetic)") for z in ZONES}
clinic_rows = [dict(clinic_id=1, name='Hsinchu General Hospital (synthetic)', phone='03-5000000', location_id=hospital)]

# doctors: per zone FM + 3 others; schedule type A or B; FM doctors also have evening emergency slots
DOC_SPECS = {'N': ['FM', 'GER', 'CARD', 'RESP'], 'E': ['FM', 'CARD', 'WOUND', 'PALL'], 'X': ['FM', 'GER', 'RESP', 'WOUND']}
DOC_CLINIC = {'N': [1, 1, 1, 1], 'E': [1, 1, 1, 1], 'X': [1, 1, 1, 1]}
TIMES_A = [(540, 720), (840, 1020)]   # 09:00-12:00, 14:00-17:00
TIMES_B = [(510, 690), (810, 990)]   # 08:30-11:30, 13:30-16:30
doctors = []
for z in 'NEX':
    for k, sp in enumerate(DOC_SPECS[z]):
        did = len(doctors) + 1
        times = TIMES_A if did % 2 else TIMES_B
        doctors.append(dict(doctor_id=did, full_name=name(), license_no=f'SYN-DOC-{did:04d}', specialty_code=sp,
                            phone=phone(), email=f'dr{did:02d}@example.com', clinic_id=DOC_CLINIC[z][k],
                            practice_area_id=ZONES[z]['practice'], zone=z, times=times, evening=(sp == 'FM')))
doc_grid = {d['doctor_id']: [m for a, b in d['times'] for m in range(a, b, 30)] for d in doctors}

# patients
patients = []
MINORS = {7: '2018-05-14', 20: '2014-09-02', 33: '2010-03-21'}
for pid in range(1, 41):
    z = 'N' if pid <= 14 else 'E' if pid <= 28 else 'X'
    specs = DOC_SPECS[z]
    need = 'FM' if pid in MINORS else R.choices(specs, weights=[4, 2, 2, 2])[0]
    if pid in MINORS:
        bd = MINORS[pid]
    elif pid % 9 == 0:
        bd = f'{R.randint(1968, 1990)}-{R.randint(1, 12):02d}-{R.randint(1, 28):02d}'
    else:
        bd = f'{R.randint(1931, 1958)}-{R.randint(1, 12):02d}-{R.randint(1, 28):02d}'
    minor = pid in MINORS
    p = dict(patient_id=pid, full_name=name(), birth_date=bd, phone=None if minor else phone(),
             email=None if minor else f'pt{pid:02d}@example.com', national_id_hash=sha('SYNTHETIC-NATIONAL-ID', pid),
             identity_verified_at=T(-R.randint(100, 200), 600),
             emergency_contact_name=None if minor else name(), emergency_contact_phone=None if minor else phone(),
             guardian_name=name() if minor else None, guardian_phone=phone() if minor else None,
             zone=z, need=need, minor=minor)
    if pid == 25: p['phone'] = None; p['email'] = None      # no phone, no login: admin acts on their behalf
    patients.append(p)
P = {p['patient_id']: p for p in patients}

home, home_xy = {}, {}
patient_locations = []
for p in patients:
    z = p['zone']
    if p['patient_id'] == 5:   # moved two months ago
        old = add_location('home', *rand_point(ZONES[z]['box']), synthetic_address(z))
        patient_locations.append(dict(patient_id=5, location_id=old, label='previous home', is_primary=False,
                                      valid_from=T(-400, 600), valid_to=T(-60, 600)))
    xy = rand_point(ZONES[z]['box'])
    lid = add_location('home', *xy, synthetic_address(z))
    home[p['patient_id']] = lid; home_xy[p['patient_id']] = xy
    patient_locations.append(dict(patient_id=p['patient_id'], location_id=lid, label='home', is_primary=True,
                                  valid_from=T(-400 if p['patient_id'] != 5 else -60, 600), valid_to=None))
    if p['patient_id'] == 9:
        sec = add_location('home', *rand_point(ZONES[z]['box']), synthetic_address(z))
        patient_locations.append(dict(patient_id=9, location_id=sec, label="daughter's home (weekends)", is_primary=False,
                                      valid_from=T(-200, 600), valid_to=None))
# Other places some patients spend time (SD-001): work, a day care centre, a relative's home.
# Fixed points (no random numbers), so the rest of the demo data stays the same.
PLACES = {
    'work_N': ('other', 120.9600, 24.8240, 'Office building, Synthetic address, North District, Hsinchu City'),
    'work_E': ('other', 121.0050, 24.7800, 'Office park, Synthetic address, East District, Hsinchu City'),
    'daycare_N': ('other', 120.9550, 24.8180, 'Day care centre for seniors, Synthetic address, North District, Hsinchu City'),
    'daycare_E': ('other', 120.9900, 24.8000, 'Day care centre for seniors, Synthetic address, East District, Hsinchu City'),
    'daycare_X': ('other', 120.9350, 24.7700, 'Day care centre for seniors, Synthetic address, Xiangshan District, Hsinchu City'),
    'family_E': ('home', 121.0100, 24.7900, synthetic_address('E')),
}
place = {k: add_location(*v) for k, v in PLACES.items()}
for pid, key, label in [(9, 'work_N', 'work (weekdays)'), (18, 'work_E', 'work (weekdays)'), (27, 'work_E', 'work (weekdays)'),
                        (36, 'work_E', 'work (weekdays)'), (3, 'daycare_N', 'day care centre (weekdays)'),
                        (16, 'daycare_E', 'day care centre (weekdays)'), (30, 'daycare_X', 'day care centre (Mon, Wed, Fri)'),
                        (22, 'family_E', "son's home (some weekends)")]:
    patient_locations.append(dict(patient_id=pid, location_id=place[key], label=label, is_primary=False,
                                  valid_from=T(-200, 600), valid_to=None))
for i, r in enumerate(patient_locations, 1): r['patient_location_id'] = i
park = add_location('emergency', *rand_point(ZONES['E']['box']), 'Riverside park, Synthetic address, East District, Hsinchu City')
# More places where emergencies happen away from home (RT-005)
market_E = add_location('emergency', 120.9950, 24.7950, 'Traditional market, Synthetic address, East District, Hsinchu City')
market_N = add_location('emergency', 120.9625, 24.8300, 'Morning market, Synthetic address, North District, Hsinchu City')
station_E = add_location('emergency', 120.9860, 24.8050, 'Railway station plaza, Synthetic address, East District, Hsinchu City')
bikepath_X = add_location('emergency', 120.9300, 24.7900, 'Seaside bike path, Synthetic address, Xiangshan District, Hsinchu City')

# patrol cars
cars = []
for c in range(1, 7):
    z = CAR_ZONE[c]
    lon, lat = rand_point(ZONES[z]['box'])
    cars.append(dict(patrol_car_id=c, plate_number=f'SYN-{1000 + c}', vehicle_model=R.choice(['Toyota HiAce home-care van', 'Ford Transit home-care van']),
                     status='unavailable' if c == 6 else 'en_route' if c == 2 else 'idle',
                     current_geom=S(f'ST_SetSRID(ST_MakePoint({lon}, {lat}), 4326)'),
                     last_seen_at=NOW("- interval '2 hours'") if c == 6 else NOW(f"- interval '{c} minutes'"),
                     depot_location_id=depot[z]))

# crew: car c -> crew 2c-1 (driver), 2c (paramedic/nurse); 13,14 evening crew; 15 inactive
crew = []
for i in range(1, 16):
    role = 'driver' if i % 2 else ('paramedic' if i % 4 == 0 else 'nurse')
    if i == 13: role = 'nurse'
    if i == 14: role = 'paramedic'
    crew.append(dict(crew_member_id=i, full_name=name(), role=role, license_no=f'SYN-CREW-{i:04d}', phone=phone(),
                     status='inactive' if i == 15 else 'active'))

# users
users = [dict(user_id=1, username='admin', role='admin', doctor_id=None, crew_member_id=None, patient_id=None),
         dict(user_id=2, username='custodian', role='custodian', doctor_id=None, crew_member_id=None, patient_id=None)]
doc_user, crew_user, pat_user = {}, {}, {}
for d in doctors:
    uid = len(users) + 1; doc_user[d['doctor_id']] = uid
    users.append(dict(user_id=uid, username=f"dr{d['doctor_id']:02d}", role='doctor', doctor_id=d['doctor_id'], crew_member_id=None, patient_id=None))
for c in crew:
    uid = len(users) + 1; crew_user[c['crew_member_id']] = uid
    users.append(dict(user_id=uid, username=f"crew{c['crew_member_id']:02d}", role='crew', doctor_id=None, crew_member_id=c['crew_member_id'], patient_id=None))
for p in patients:
    if p['minor'] or p['patient_id'] == 25: continue
    uid = len(users) + 1; pat_user[p['patient_id']] = uid
    users.append(dict(user_id=uid, username=f"pt{p['patient_id']:02d}", role='patient', doctor_id=None, crew_member_id=None, patient_id=p['patient_id']))
for u in users:
    u['password_hash'] = PASSWORD_HASH
    u['is_active'] = u['username'] != 'crew15'
ADMIN, CUSTODIAN = 1, 2


def submitter(pid):
    return pat_user.get(pid, ADMIN)


# ============================================================ appointments (Hospital, HomeVisit, Remote)
doc_busy, pat_busy = set(), set()
car_iv = {}                      # (car, day) -> [(start, end)] in minutes, padded for driving
prev_doctor = {}
appointments = []
URGENT_DOC = next(d['doctor_id'] for d in doctors if d['zone'] == 'E' and d['specialty_code'] == 'FM')
doc_off = {(URGENT_DOC, 0)}      # on emergency duty today: no regular bookings (GFR-013 demo)
MOB_EQ = {'none': None, 'wheelchair': 'wheelchair_lift', 'stretcher': 'stretcher'}


def car_has(car, eq_type):
    return eq_type is None or any(EQUIPMENT[e - 1][2] == eq_type and st == 'ok' for e, st in CAR_EQ[car].items())


def car_free(car, day, a, b):
    return all(b <= x or a >= y for x, y in car_iv.get((car, day), []))


def take_car(car, day, a, b):
    car_iv.setdefault((car, day), []).append((a, b))


def pick_mode():
    r = R.random()
    return 'Hospital' if r < 0.45 else 'HomeVisit' if r < 0.75 else 'Remote'


def book(pid, day, modality, status, prefer_car=None, triage=None, avoid_cars=()):
    p = P[pid]
    if (pid, day) in pat_busy: return None
    z = p['zone']
    docs = [d for d in doctors if d['zone'] == z and d['specialty_code'] == p['need']] or \
           [d for d in doctors if d['zone'] == z and d['specialty_code'] == 'FM']
    docs = sorted(docs, key=lambda d: (d['doctor_id'] != prev_doctor.get(pid), R.random()))
    for d in docs:
        if (d['doctor_id'], day) in doc_off: continue
        times = doc_grid[d['doctor_id']][:]
        R.shuffle(times)
        for t in times:
            if (d['doctor_id'], day, t) in doc_busy: continue
            car = None
            if modality == 'HomeVisit':
                cands = [prefer_car] if prefer_car else [c for c in ZONES[z]['cars'] if c not in avoid_cars]
                cands = [c for c in cands if car_has(c, SPEC_EQ[p['need']]) and car_free(c, day, t - 20, t + 40)]
                if not cands: continue
                car = R.choice(cands)
                take_car(car, day, t - 20, t + 40)
            doc_busy.add((d['doctor_id'], day, t)); pat_busy.add((pid, day))
            prev_doctor.setdefault(pid, d['doctor_id'])
            a = dict(appointment_id=len(appointments) + 1, patient_id=pid, doctor_id=d['doctor_id'], patrol_car_id=car,
                     location_id=hospital if modality == 'Hospital' else home[pid], day=day, t=t, modality=modality,
                     status=status, triage_level=triage or R.choice([2, 3, 3]), spec=p['need'], care_request_id=None)
            appointments.append(a)
            return a
    return None


pids = [p['patient_id'] for p in patients]
for day in range(-30, 0):
    for _ in range(R.choice([1, 2, 2, 3])):
        book(R.choice(pids), day, pick_mode(), 'cancelled' if R.random() < 0.1 else 'done')


def book_for_car(day, car, n):
    cand = [p for p in pids if P[p]['zone'] == CAR_ZONE[car]]
    R.shuffle(cand)
    got = 0
    for pid in cand:
        if got == n: break
        if book(pid, day, 'HomeVisit', 'confirmed', prefer_car=car): got += 1
    assert got == n, (day, car, n)


# today car 2 is kept free for the emergency transport; car 6 breaks down today and tomorrow
for day, plan in [(0, {1: 3, 3: 3, 4: 2, 5: 2, 6: 2}), (1, {1: 2, 2: 2, 3: 2, 4: 1, 5: 2, 6: 2})]:
    for car, n in plan.items(): book_for_car(day, car, n)
    for _ in range(5): book(R.choice(pids), day, 'Hospital', 'confirmed')
    for _ in range(2): book(R.choice(pids), day, 'Remote', 'confirmed')
for day in range(2, 15):
    for _ in range(R.choice([1, 2, 2, 3])):
        book(R.choice(pids), day, pick_mode(), R.choice(['confirmed', 'requested']))
# one rescheduled visit: the old booking stays as history
resched_old = next(a for a in appointments if a['day'] in (2, 3, 4) and a['status'] in ('confirmed', 'requested') and a['modality'] == 'Hospital')
resched_old['status'] = 'rescheduled'
resched_new = None
for day in (6, 7, 8, 9):
    resched_new = book(resched_old['patient_id'], day, 'Hospital', 'confirmed')
    if resched_new: break

# urgent case (GFR-013): doctor URGENT_DOC is pulled onto an urgent remote consult today, so two of
# their bookings for this afternoon were moved to later days
displaced = []
for pid in [p for p in pids if P[p]['zone'] == 'E' and (p, 0) not in pat_busy and p in range(15, 29)][:2]:
    t = doc_grid[URGENT_DOC][len(displaced) - 3]
    old = dict(appointment_id=len(appointments) + 1, patient_id=pid, doctor_id=URGENT_DOC, patrol_car_id=None, location_id=hospital,
               day=0, t=t, modality='Hospital', status='rescheduled', triage_level=3, spec=P[pid]['need'], care_request_id=None)
    appointments.append(old); pat_busy.add((pid, 0)); prev_doctor.setdefault(pid, URGENT_DOC)
    new = None
    for day in (2, 3, 4, 5, 6):
        new = book(pid, day, 'Hospital', 'confirmed')
        if new: break
    displaced.append((old, new))
A = {a['appointment_id']: a for a in appointments}
active = ('confirmed', 'requested')

# doctor off sick tomorrow: the one with the most bookings tomorrow (RT-008/RT-012)
tomorrow = [a for a in appointments if a['day'] == 1 and a['status'] in active]
sick_doc = max({a['doctor_id'] for a in tomorrow} - {URGENT_DOC}, key=lambda d: sum(a['doctor_id'] == d for a in tomorrow))

# ============================================================ care requests (PAT-002)
care_requests = []
def add_request(pid, day, t0, t1, modality, status, spec, sub_day, pref=None):
    rid = len(care_requests) + 1
    care_requests.append(dict(request_id=rid, patient_id=pid, location_id=hospital if modality == 'Hospital' else home[pid], modality=modality,
                              window_start=T(day, t0), window_end=T(day, t1), specialty_code=spec,
                              preferred_doctor_id=pref, notes=R.choice([None, 'Please call before arriving.', 'Elevator is out of order, 3rd floor.', 'Daughter will come along.']),
                              status=status, submitted_by=submitter(pid), submitted_at=T(sub_day, R.choice([540, 600, 780, 900]))))
    return rid


for a in appointments:
    if a['day'] < 0 and R.random() < 0.5 or a['day'] >= 0 and R.random() < 0.7 or a is resched_new or a is resched_old:
        if a is resched_new and resched_old['care_request_id']:
            a['care_request_id'] = resched_old['care_request_id']; continue
        a['care_request_id'] = add_request(a['patient_id'], a['day'], max(a['t'] - 90, 480), min(a['t'] + 120, 1080), a['modality'],
                                           'cancelled' if a['status'] == 'cancelled' else 'booked', a['spec'],
                                           a['day'] - R.randint(2, 6), prev_doctor.get(a['patient_id']) if R.random() < 0.3 else None)
open_requests = []
for k, (pid, mode) in enumerate(zip(R.sample([p for p in pids if p not in MINORS], 5), ['Hospital', 'HomeVisit', 'Remote', 'Hospital', 'HomeVisit'])):
    open_requests.append(add_request(pid, 3 + k, 540, 1020, mode, 'open', P[pid]['need'], -1, prev_doctor.get(pid) if k == 0 else None))
for pid in R.sample(pids, 2):
    add_request(pid, 5, 540, 720, 'HomeVisit', 'cancelled', P[pid]['need'], -4)

# ============================================================ pickup trips to the hospital (PAT-003)
trips = []


def travel_min(pid):
    km = haversine_km(home_xy[pid], HOSPITAL_XY) * 1.4
    return max(10, math.ceil(km / 25 * 60 / 5) * 5)


def add_trip(a, want):
    pid = a['patient_id']
    need = R.choices(['none', 'wheelchair', 'stretcher'], [6, 3, 1])[0]
    arr = a['t'] - 15
    pick = arr - travel_min(pid)
    car = None
    if want != 'requested' and pick >= 450 and arr <= 1080:
        cands = [c for c in ZONES[P[pid]['zone']]['cars'] if car_has(c, MOB_EQ[need])
                 and car_free(c, a['day'], pick - 20, arr + 10) and not (c == 2 and a['day'] == 0)]
        if cands:
            car = R.choice(cands)
            take_car(car, a['day'], pick - 20, arr + 10)
    if not car and a['day'] < 0: return None
    status = want if car or want in ('requested', 'cancelled') else 'requested'
    done = status in ('arrived', 'no_show')
    tr = dict(trip_id=len(trips) + 1, kind='appointment_pickup', patient_id=pid, appointment_id=a['appointment_id'], alert_id=None,
              pickup_location_id=home[pid], destination_location_id=hospital, mobility_need=need,
              notes=R.choice([None, None, 'Patient uses a walker.', 'Ring the bell twice.', 'Family member comes along.']),
              patrol_car_id=car if status != 'requested' else None, status=status,
              planned_pickup_at=T(a['day'], pick), planned_arrival_at=T(a['day'], arr),
              picked_up_at=T(a['day'], pick + R.randint(0, 4)) if status == 'arrived' else None,
              arrived_at=T(a['day'], arr + R.randint(-3, 4)) if status == 'arrived' else None,
              requested_by=submitter(pid), requested_at=T(a['day'] - R.randint(1, 5), R.choice([600, 660, 840])),
              day=a['day'], pick=pick, arr=arr)
    trips.append(tr)
    return tr


for a in appointments:
    if a['modality'] != 'Hospital' or a in [d[0] for d in displaced]: continue
    old = int(P[a['patient_id']]['birth_date'][:4]) < 1956
    if R.random() > (0.6 if old else 0.15): continue
    if a['status'] == 'done': add_trip(a, 'arrived')
    elif a['status'] == 'cancelled' and not any(t['status'] == 'no_show' for t in trips): add_trip(a, 'no_show')
    elif a['status'] in active:
        add_trip(a, 'scheduled' if a['day'] <= 1 or R.random() < 0.5 else 'requested')
future_scheduled = [t for t in trips if t['day'] >= 3 and t['status'] == 'scheduled']
if future_scheduled:
    t = future_scheduled[0]; t['status'] = 'cancelled'; t['notes'] = 'Family will drive the patient instead.'

# ============================================================ emergencies: to the ER, and urgent doctor (RT-005/006, GFR-013)
def first(pred):
    return next(p for p in pids if pred(P[p]))


er_open_pid = first(lambda p: p['zone'] == 'E' and p['patient_id'] in pat_user and p['need'] in ('RESP', 'CARD', 'FM'))
er_live_pid = first(lambda p: p['zone'] == 'N' and p['patient_id'] in pat_user and (p['patient_id'], 0) not in pat_busy)
er_done_pid = first(lambda p: p['zone'] == 'N' and p['patient_id'] in pat_user and (p['patient_id'], -1) not in pat_busy and p['patient_id'] != er_live_pid)
urgent_pid = first(lambda p: p['zone'] == 'E' and p['patient_id'] in pat_user and (p['patient_id'], 0) not in pat_busy and p['patient_id'] != er_open_pid)
waiting_pid = first(lambda p: p['zone'] == 'X' and p['patient_id'] in pat_user and (p['patient_id'], 0) not in pat_busy)
urgent_appt = dict(appointment_id=len(appointments) + 1, patient_id=urgent_pid, doctor_id=URGENT_DOC, patrol_car_id=None, location_id=home[urgent_pid],
                   day=0, t=None, modality='Remote', status='confirmed', triage_level=1, spec=P[urgent_pid]['need'], care_request_id=None,
                   slot_id=None, scheduled_start=NOW("- interval '15 minutes'"), scheduled_end=NOW("+ interval '15 minutes'"))
appointments.append(urgent_appt); A[urgent_appt['appointment_id']] = urgent_appt
take_car(1, -1, 1110, 1200)
alerts = [
    dict(alert_id=1, alert_type='to_er', patient_id=er_open_pid, location_id=market_E, urgency_level=1,
         description='Sudden shortness of breath at the market; pulse oximeter shows SpO2 88%.', raised_by=pat_user[er_open_pid],
         reported_at=NOW("- interval '8 minutes'"), status='open', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
    dict(alert_id=2, alert_type='to_er', patient_id=er_live_pid, location_id=home[er_live_pid], urgency_level=1,
         description='Fall at home, cannot stand up, possible hip fracture.', raised_by=pat_user[er_live_pid],
         reported_at=NOW("- interval '45 minutes'"), status='dispatched', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
    dict(alert_id=3, alert_type='to_er', patient_id=er_done_pid, location_id=market_N, urgency_level=2,
         description='Chest pain for 20 minutes at the morning market, sweating.', raised_by=pat_user[er_done_pid],
         reported_at=T(-1, 1125), status='resolved', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
    dict(alert_id=4, alert_type='urgent_doctor', patient_id=urgent_pid, location_id=home[urgent_pid], urgency_level=1,
         description='Blood sugar 38 mg/dL and confused; family needs a doctor on video now.', raised_by=pat_user[urgent_pid],
         reported_at=NOW("- interval '25 minutes'"), status='resolved', assigned_doctor_id=URGENT_DOC,
         doctor_assigned_at=NOW("- interval '22 minutes'"), appointment_id=urgent_appt['appointment_id']),
    dict(alert_id=5, alert_type='urgent_doctor', patient_id=waiting_pid, location_id=home[waiting_pid], urgency_level=2,
         description='New pressure wound bleeding; asks for a doctor today.', raised_by=pat_user[waiting_pid],
         reported_at=NOW("- interval '5 minutes'"), status='open', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
    dict(alert_id=6, alert_type='to_er', patient_id=first(lambda p: p['zone'] == 'E' and p['patient_id'] in pat_user and p['patient_id'] not in (er_open_pid, urgent_pid)),
         location_id=park, urgency_level=3, description='Alarm button pressed by mistake during a walk.',
         raised_by=ADMIN, reported_at=T(-3, 1000), status='cancelled', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
]
_taken = {a['patient_id'] for a in alerts}
_p7 = first(lambda p: p['zone'] == 'E' and p['patient_id'] in pat_user and p['patient_id'] not in _taken)
_p8 = first(lambda p: p['zone'] == 'X' and p['patient_id'] in pat_user and p['patient_id'] not in _taken)
alerts += [
    dict(alert_id=7, alert_type='to_er', patient_id=_p7, location_id=station_E, urgency_level=2,
         description='Fainted at the railway station; woke up quickly and family took them home.', raised_by=pat_user[_p7],
         reported_at=T(-6, 1010), status='cancelled', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
    dict(alert_id=8, alert_type='to_er', patient_id=_p8, location_id=bikepath_X, urgency_level=3,
         description='Dizzy after a long bike ride; felt better after resting and drinking water.', raised_by=pat_user[_p8],
         reported_at=T(-10, 960), status='cancelled', assigned_doctor_id=None, doctor_assigned_at=None, appointment_id=None),
]
dispatches = [
    dict(dispatch_id=1, alert_id=1, patrol_car_id=4, proposal_rank=1, est_minutes=7.5, status='proposed', proposed_at=NOW("- interval '7 minutes'"), confirmed_by=None, confirmed_at=None, acknowledged_at=None),
    dict(dispatch_id=2, alert_id=1, patrol_car_id=3, proposal_rank=2, est_minutes=11.0, status='proposed', proposed_at=NOW("- interval '7 minutes'"), confirmed_by=None, confirmed_at=None, acknowledged_at=None),
    dict(dispatch_id=3, alert_id=1, patrol_car_id=1, proposal_rank=3, est_minutes=18.5, status='proposed', proposed_at=NOW("- interval '7 minutes'"), confirmed_by=None, confirmed_at=None, acknowledged_at=None),
    dict(dispatch_id=4, alert_id=2, patrol_car_id=2, proposal_rank=1, est_minutes=9.0, status='acknowledged', proposed_at=NOW("- interval '44 minutes'"), confirmed_by=ADMIN, confirmed_at=NOW("- interval '42 minutes'"), acknowledged_at=NOW("- interval '41 minutes'")),
    dict(dispatch_id=5, alert_id=2, patrol_car_id=1, proposal_rank=2, est_minutes=13.5, status='rejected', proposed_at=NOW("- interval '44 minutes'"), confirmed_by=None, confirmed_at=None, acknowledged_at=None),
    dict(dispatch_id=6, alert_id=3, patrol_car_id=1, proposal_rank=1, est_minutes=10.0, status='completed', proposed_at=T(-1, 1127), confirmed_by=ADMIN, confirmed_at=T(-1, 1129), acknowledged_at=T(-1, 1130)),
]
er_live_trip = dict(trip_id=len(trips) + 1, kind='emergency_to_er', patient_id=er_live_pid, appointment_id=None, alert_id=2,
                    pickup_location_id=home[er_live_pid], destination_location_id=hospital, mobility_need='stretcher', notes='Suspected hip fracture: keep flat.',
                    patrol_car_id=2, status='picked_up', planned_pickup_at=NOW("- interval '30 minutes'"), planned_arrival_at=NOW("+ interval '5 minutes'"),
                    picked_up_at=NOW("- interval '27 minutes'"), arrived_at=None, requested_by=ADMIN, requested_at=NOW("- interval '42 minutes'"),
                    day=0, pick=None, arr=None)
trips.append(er_live_trip)
trips.append(dict(trip_id=len(trips) + 1, kind='emergency_to_er', patient_id=er_done_pid, appointment_id=None, alert_id=3,
                  pickup_location_id=market_N, destination_location_id=hospital, mobility_need='stretcher', notes=None,
                  patrol_car_id=1, status='arrived', planned_pickup_at=T(-1, 1140), planned_arrival_at=T(-1, 1160),
                  picked_up_at=T(-1, 1141), arrived_at=T(-1, 1158), requested_by=ADMIN, requested_at=T(-1, 1129), day=-1, pick=1140, arr=1160))

# ============================================================ routes (today, tomorrow, yesterday)
routes, stops = [], []
route_ids = {}


def jobs(car, day):
    """(minute, stop_type, location, appointment_id, trip_id) for the car's home visits and trips that day."""
    out = [(a['t'] - 5, 'home_visit', a['location_id'], a['appointment_id'], None) for a in appointments
           if a['patrol_car_id'] == car and a['day'] == day and a['t'] is not None and a['status'] in ('confirmed', 'requested', 'done')]
    for t in trips:
        if t['patrol_car_id'] == car and t['day'] == day and t['pick'] is not None and t['status'] in ('scheduled', 'en_route', 'picked_up', 'arrived'):
            out += [(t['pick'], 'pickup', t['pickup_location_id'], None, t['trip_id']), (t['arr'], 'dropoff', t['destination_location_id'], None, t['trip_id'])]
    return sorted(out)


def add_route(car, day, version, active_, reason, supersedes=None, delay=None, unreachable_seq=None, arrived=False, custom=None):
    rid = len(routes) + 1
    routes.append(dict(route_id=rid, patrol_car_id=car, route_date=D(day), version=version, is_active=active_, reason=reason,
                       supersedes_route_id=supersedes, computed_at=NOW(f"- interval '{(3 - version) * 30} minutes'") if day == 0 else T(day, 420)))
    if custom:
        for seq, s in enumerate(custom):
            stops.append(dict(route_id=rid, stop_seq=seq, **s))
        return rid
    js = jobs(car, day)
    stops.append(dict(route_id=rid, stop_seq=0, location_id=depot[CAR_ZONE[car]], stop_type='depot', appointment_id=None, trip_id=None,
                      eta=T(day, js[0][0] - 30), delay_minutes=None, arrived_at=T(day, js[0][0] - 30) if arrived else None, reachable=True))
    for seq, (m, kind, loc, appt, trip) in enumerate(js, 1):
        late = delay and seq >= 2
        stops.append(dict(route_id=rid, stop_seq=seq, location_id=loc, stop_type=kind, appointment_id=appt, trip_id=trip,
                          eta=T(day, m, f'{delay} minutes') if late else T(day, m), delay_minutes=float(delay) if late else None,
                          arrived_at=T(day, m + 2) if arrived else None, reachable=seq != unreachable_seq))
    return rid


route_ids['car1_v1'] = add_route(1, 0, 1, False, 'planned', unreachable_seq=2)
route_ids['car1_v2'] = add_route(1, 0, 2, True, 'traffic', supersedes=route_ids['car1_v1'], delay=6)
route_ids['car2_er'] = add_route(2, 0, 1, True, 'emergency', custom=[
    dict(location_id=depot['N'], stop_type='depot', appointment_id=None, trip_id=None, eta=NOW("- interval '41 minutes'"), delay_minutes=None, arrived_at=NOW("- interval '41 minutes'"), reachable=True),
    dict(location_id=home[er_live_pid], stop_type='pickup', appointment_id=None, trip_id=er_live_trip['trip_id'], eta=NOW("- interval '30 minutes'"), delay_minutes=None, arrived_at=NOW("- interval '29 minutes'"), reachable=True),
    dict(location_id=hospital, stop_type='dropoff', appointment_id=None, trip_id=er_live_trip['trip_id'], eta=NOW("+ interval '5 minutes'"), delay_minutes=None, arrived_at=None, reachable=True)])
route_ids['car3_v1'] = add_route(3, 0, 1, True, 'planned', delay=12)       # congestion not yet handled (RT-003 demo)
for car in (4, 5): add_route(car, 0, 1, True, 'planned')
for car in (1, 2, 3, 4, 5):
    if jobs(car, 1): add_route(car, 1, 1, True, 'planned')          # car 6 is out of service tomorrow
for car in range(1, 7):
    if jobs(car, -1): add_route(car, -1, 1, True, 'planned', arrived=True)
for i, s in enumerate(stops, 1): s['route_stop_id'] = i

# ============================================================ clinical records
diagnoses, meds, updates, evidence = [], [], [], []
signed_hours = {}


def add_diagnosis(pid, doc, appt, modality, at, status='current', signed=True, trial=False):
    did = len(diagnoses) + 1
    code, disease = R.choice(CONDITIONS[P[pid]['need']])
    d = dict(diagnosis_id=did, patient_id=pid, doctor_id=doc, appointment_id=appt, modality=modality, diagnosed_at=at,
             symptoms=R.choice(['Fatigue and reduced appetite for a week.', 'Shortness of breath on exertion.', 'Swelling of both ankles.',
                                'Wound on the left heel, slow healing.', 'Intermittent dizziness when standing.', 'Cough with yellow sputum.']),
             icd10_code=code, disease_name=disease, summary=f'Home visit assessment: {disease.lower()}. Condition stable, follow-up planned.',
             treatment=R.choice(['Medication adjusted; review in two weeks.', 'Dressing changed; family taught wound care.', 'Continue current therapy; monitor vital signs daily.']),
             status=status, identity_check_method=R.choice(['NHI card checked in person', 'Video call: ID card shown and face matched', 'Known patient, verified with date of birth and address']),
             record_hash=sha('diagnosis', did, pid, code), signature_type='doctor' if signed else None,
             doctor_signature=('sig:' + sha('signature', did)[:48]) if signed else None,
             signed_at=S(f"({at} + interval '{R.randint(1, 6)} hours')") if signed else None, is_human_trial=trial)
    diagnoses.append(d)
    for drug in R.sample(DRUGS[P[pid]['need']], R.randint(0, 2)):
        meds.append(dict(diagnosis_id=did, drug_name=drug[0], dose=drug[1], frequency=drug[2], duration_days=R.choice([7, 14, 30, 90])))
    return d


done = [a for a in appointments if a['status'] == 'done']
for a in done:
    add_diagnosis(a['patient_id'], a['doctor_id'], a['appointment_id'], a['modality'], T(a['day'], a['t'] + 25),
                  status='past' if a['day'] < -20 and R.random() < 0.5 else 'current')
# two overdue unsigned records (DM-005) + one fresh unsigned one
for d in [x for x in diagnoses if x['appointment_id'] and A[x['appointment_id']]['day'] in (-6, -4)][:2]:
    d.update(signature_type=None, doctor_signature=None, signed_at=None)
fresh = next(a for a in done if a['day'] == -1)
add_diagnosis(fresh['patient_id'], fresh['doctor_id'], None, 'Remote', NOW("- interval '3 hours'"), signed=False)

adults = [p for p in pids if not P[p]['minor'] and int(P[p]['birth_date'][:4]) < 1960]
YEARS7 = 7 * 365 + 2
old_patients = R.sample(adults, 9)
expiring = add_diagnosis(old_patients[0], prev_doctor.get(old_patients[0], 1), None, 'Hospital', T(-YEARS7 + 18, 630), status='past')      # retention ends in ~2-3 weeks (DM-002)
expired = add_diagnosis(old_patients[1], prev_doctor.get(old_patients[1], 1), None, 'Hospital', T(-YEARS7 - 45, 630), status='past')       # retention ended (DM-003/004)
for pid in old_patients[2:8]:
    add_diagnosis(pid, prev_doctor.get(pid, 1), None, R.choice(['Hospital', 'HomeVisit', 'Remote']), T(-R.randint(300, 2400), 600), status='past')
trial = add_diagnosis(old_patients[8], prev_doctor.get(old_patients[8], 1), None, 'Hospital', T(-500, 600), status='past', trial=True)
er_diag = add_diagnosis(er_done_pid, next(d['doctor_id'] for d in doctors if d['specialty_code'] == 'CARD'), None, 'Hospital', T(-1, 1185))   # seen in the ER after alert 3
er_diag['modality'] = 'Emergency'
minor_diag = add_diagnosis(7, prev_doctor.get(7, 1), None, 'Remote', T(-700, 600), status='past')
for d in diagnoses:
    if d['status'] == 'past':
        updates.append(dict(diagnosis_id=d['diagnosis_id'], updated_by=doc_user[d['doctor_id']], changed_at=S(f"least({d['diagnosed_at']} + interval '{R.randint(20, 60)} days', now() - interval '1 day')"),
                            previous_status='current', new_status='past', notes='Resolved at follow-up visit.'))

# evidence files
def add_evidence(diag=None, appt=None, uploader=None, ftype='image', captured=None, integrity='ok', pid=None):
    eid = len(evidence) + 1
    big = ftype == 'video'
    evidence.append(dict(evidence_id=eid, diagnosis_id=diag, appointment_id=appt, uploaded_by=uploader, file_type=ftype,
                         storage_uri=f'evidence://seed/{sha("uri", eid)[:24]}.enc', sha256=sha('file', eid),
                         size_bytes=R.randint(5_000_000, 80_000_000) if big else R.randint(150_000, 3_000_000),
                         mime_type='video/mp4' if big else 'image/jpeg', captured_at=captured,
                         stored_at=S(f"({captured} + interval '{R.randint(1, 30)} minutes')"), encryption_key_id='kek-synthetic-2026',
                         integrity_status=integrity, last_verified_at=NOW("- interval '1 day'"),
                         retention_until=S(f"retention_date('{ftype}', ({captured})::date, (SELECT birth_date FROM patient WHERE patient_id = {pid}))")))
    return eid


recording_withdrawn = R.choice([p for p in pat_user if P[p]['zone'] == 'N'])
recent = [d for d in diagnoses if d['appointment_id'] and A[d['appointment_id']]['day'] >= -20]
for d in recent[:10]:
    for _ in range(R.randint(1, 2)):
        add_evidence(diag=d['diagnosis_id'], uploader=doc_user[d['doctor_id']], ftype=R.choice(['image', 'image', 'video']),
                     captured=S(f"({d['diagnosed_at']} - interval '10 minutes')"), pid=d['patient_id'])
evidence[1]['integrity_status'] = 'mismatch'
evidence[4]['integrity_status'] = 'missing'
upcoming = [a for a in appointments if 1 <= a['day'] <= 6 and a['status'] in active and a['patient_id'] in pat_user and a['patient_id'] != recording_withdrawn]
patient_uploads = []
for a in upcoming[:4]:
    patient_uploads.append(add_evidence(appt=a['appointment_id'], uploader=pat_user[a['patient_id']], ftype=R.choice(['image', 'video']),
                                        captured=NOW(f"- interval '{R.randint(2, 30)} hours'"), pid=a['patient_id']))
old_img_expired = add_evidence(diag=expired['diagnosis_id'], uploader=doc_user[expired['doctor_id']], captured=expired['diagnosed_at'], pid=expired['patient_id'])
add_evidence(diag=expiring['diagnosis_id'], uploader=doc_user[expiring['doctor_id']], captured=expiring['diagnosed_at'], pid=expiring['patient_id'])

# consents (RD-006, DM-006, DM-007)
consents = []
PURPOSES = [('clinical_care', 'Diagnosis and treatment during home and remote visits', 'Medical Care Act / PDPA Art. 6: written consent for medical records'),
            ('remote_recording', 'Recording images and video for remote diagnosis', 'PDPA Art. 6: written consent'),
            ('record_sharing', 'Sharing records with another care provider', 'PDPA Art. 6: written consent')]
for p in patients:
    pid = p['patient_id']
    rel = 'guardian' if p['minor'] else ('agent' if pid in (12, 31) else 'self')
    who = p['guardian_name'] if p['minor'] else (name() if rel == 'agent' else p['full_name'])
    meth = 'paper_scanned' if rel != 'self' else R.choice(['e_signature', 'checkbox'])
    base = dict(patient_id=pid, appointment_id=None, given_by_name=who, relationship=rel, method=meth)
    consents.append(dict(base, consent_type='diagnosis', purpose_code='clinical_care', given_at=T(-150, 600), withdrawn_at=None))
    if R.random() < 0.85 or pid == recording_withdrawn or any(e['uploaded_by'] == pat_user.get(pid) for e in evidence):
        consents.append(dict(base, consent_type='recording', purpose_code='remote_recording', given_at=T(-150, 605),
                             withdrawn_at=T(-5, 900) if pid == recording_withdrawn else None))
    if R.random() < 0.2:
        consents.append(dict(base, consent_type='sharing', purpose_code='record_sharing', given_at=T(-90, 610), withdrawn_at=None))
# patients who upload need active recording consent; make sure it exists
for e in evidence:
    if e['appointment_id']:
        pid = A[e['appointment_id']]['patient_id']
        if not any(c['patient_id'] == pid and c['consent_type'] == 'recording' and not c['withdrawn_at'] for c in consents):
            consents.append(dict(patient_id=pid, appointment_id=e['appointment_id'], given_by_name=P[pid]['full_name'], relationship='self',
                                 method='checkbox', consent_type='recording', purpose_code='remote_recording', given_at=T(-10, 600), withdrawn_at=None))

acks = []
for p in patients:
    acks.append(dict(patient_id=p['patient_id'], notice_version=1, acknowledged_at=T(-160 + p['patient_id'], 600)))
    if p['patient_id'] % 8 != 3:
        acks.append(dict(patient_id=p['patient_id'], notice_version=2, acknowledged_at=T(-R.randint(1, 9), 700)))

# access log (RD-009)
access = []
for d in diagnoses:
    if d['diagnosis_id'] in (expiring['diagnosis_id'], expired['diagnosis_id']) or R.random() < 0.6:
        at = d['diagnosed_at']
        access.append(dict(user_id=doc_user[d['doctor_id']], diagnosis_id=d['diagnosis_id'], evidence_id=None, action='edit', outcome='allowed',
                           purpose_code='clinical_care', accessed_at=S(f"({at} + interval '5 minutes')"), ip_address=f'10.20.{d["doctor_id"]}.{R.randint(2, 250)}'))
        if d['patient_id'] in pat_user and R.random() < 0.6:
            access.append(dict(user_id=pat_user[d['patient_id']], diagnosis_id=d['diagnosis_id'], evidence_id=None, action='view', outcome='allowed',
                               purpose_code='clinical_care', accessed_at=S(f"({at} + interval '{R.randint(1, 5)} days')"), ip_address=f'192.168.{R.randint(0, 9)}.{R.randint(2, 250)}'))
for e in evidence:
    access.append(dict(user_id=e['uploaded_by'], diagnosis_id=e['diagnosis_id'], evidence_id=e['evidence_id'], action='upload', outcome='allowed',
                       purpose_code='remote_recording', accessed_at=e['stored_at'], ip_address=f'10.30.0.{R.randint(2, 250)}'))
e0 = evidence[0]
access += [
    dict(user_id=doc_user[doctors[0]['doctor_id']], diagnosis_id=e0['diagnosis_id'], evidence_id=e0['evidence_id'], action='download', outcome='allowed', purpose_code='clinical_care', accessed_at=NOW("- interval '2 days'"), ip_address='10.20.1.15'),
    dict(user_id=pat_user[er_open_pid], diagnosis_id=next(d['diagnosis_id'] for d in diagnoses if d['patient_id'] != er_open_pid), evidence_id=None, action='view', outcome='denied', purpose_code=None, accessed_at=NOW("- interval '1 day'"), ip_address='192.168.3.77'),
    dict(user_id=CUSTODIAN, diagnosis_id=expired['diagnosis_id'], evidence_id=None, action='view', outcome='allowed', purpose_code='clinical_care', accessed_at=NOW("- interval '3 days'"), ip_address='10.10.0.5'),
    dict(user_id=CUSTODIAN, diagnosis_id=None, evidence_id=patient_uploads[0], action='delete', outcome='denied', purpose_code=None, accessed_at=NOW("- interval '2 days'"), ip_address='10.10.0.5'),
]

destruction_requests = [
    dict(request_id=1, diagnosis_id=expired['diagnosis_id'], evidence_id=None, requested_by=CUSTODIAN, requested_at=NOW("- interval '3 days'"), status='pending', decided_by=None, decided_at=None),
    dict(request_id=2, diagnosis_id=None, evidence_id=patient_uploads[0], requested_by=uploader if (uploader := evidence[patient_uploads[0] - 1]['uploaded_by']) else ADMIN,
         requested_at=NOW("- interval '2 days'"), status='rejected', decided_by=CUSTODIAN, decided_at=NOW("- interval '2 days' + interval '1 hour'")),
    dict(request_id=3, diagnosis_id=900001, evidence_id=None, requested_by=CUSTODIAN, requested_at=T(-40, 600), status='done', decided_by=CUSTODIAN, decided_at=T(-39, 600)),
]
destruction_logs = [dict(record_type='diagnosis', record_id=900001, file_sha256=None, destroyed_at=T(-39, 630), approved_by=CUSTODIAN,
                         method='Row deleted; linked evidence files crypto-shredded (key destroyed) and overwritten')]

# ============================================================ real-time: unavailability, notifications, plan changes
unavail = [
    dict(unavailability_id=1, doctor_id=sick_doc, patrol_car_id=None, crew_member_id=None, starts_at=T(1, 480), ends_at=T(1, 1200), reason='Sick leave', created_by=ADMIN),
    dict(unavailability_id=2, doctor_id=None, patrol_car_id=6, crew_member_id=None, starts_at=T(0, 420), ends_at=T(2, 420), reason='Engine warning light; vehicle at the garage', created_by=ADMIN),
    dict(unavailability_id=3, doctor_id=None, patrol_car_id=None, crew_member_id=4, starts_at=T(3, 480), ends_at=T(3, 1080), reason='Annual leave (still on the car 2 roster: conflict to resolve)', created_by=ADMIN),
]
notifications = []
def notify(uid, appt, kind, payload, read=False, response=None, created=None):
    if uid is None: return
    notifications.append(dict(recipient_user_id=uid, appointment_id=appt, kind=kind, payload=payload,
                              created_at=created or NOW("- interval '20 minutes'"), read_at=NOW("- interval '10 minutes'") if read else None, response=response))


TR = {t['trip_id']: t for t in trips}
for m, kind, loc, appt, trip in jobs(3, 0)[1:]:
    pid = A[appt]['patient_id'] if appt else TR[trip]['patient_id']
    if kind != 'dropoff':
        notify(pat_user.get(pid), appt or TR[trip]['appointment_id'], 'eta_change', {'delay_minutes': 12, 'reason': 'congestion', 'route_id': route_ids['car3_v1'], 'stop': kind})
for t in trips:
    if t['kind'] == 'appointment_pickup' and t['status'] == 'scheduled' and 0 <= t['day'] <= 2:
        notify(pat_user.get(t['patient_id']), t['appointment_id'], 'pickup',
               {'trip_id': t['trip_id'], 'patrol_car_id': t['patrol_car_id'], 'pickup_time': hm(t['pick']), 'arrive_hospital': hm(t['arr'])},
               read=R.random() < 0.5, created=T(t['day'] - 1, 1080))
for k, a in enumerate([a for a in tomorrow if a['doctor_id'] == sick_doc]):
    notify(pat_user.get(a['patient_id']), a['appointment_id'], 'doctor_unavailable',
           {'doctor_id': sick_doc, 'options': 'GET /api/appointments/%d/alternatives' % a['appointment_id']},
           read=k == 0, response='accepted' if k == 0 else None)
car6_appts = [a for a in appointments if a['patrol_car_id'] == 6 and a['day'] in (0, 1) and a['status'] in active]
car6_trips = [t for t in trips if t['patrol_car_id'] == 6 and t['day'] in (0, 1) and t['status'] == 'scheduled']
for a in car6_appts:
    notify(pat_user.get(a['patient_id']), a['appointment_id'], 'reassignment', {'patrol_car_id': 6, 'reason': 'car unavailable', 'proposal': 'pending admin approval'})
for t in car6_trips:
    notify(pat_user.get(t['patient_id']), t['appointment_id'], 'reassignment', {'trip_id': t['trip_id'], 'patrol_car_id': 6, 'reason': 'car unavailable', 'proposal': 'pending admin approval'})
for c in (3, 4):
    notify(crew_user[c], None, 'dispatch', {'alert_id': 2, 'patrol_car_id': 2, 'to': 'ER', 'urgency_level': 1}, read=True, created=NOW("- interval '42 minutes'"))
notify(doc_user[URGENT_DOC], urgent_appt['appointment_id'], 'urgent_assignment', {'alert_id': 4, 'patient_id': urgent_pid, 'mode': 'Remote'},
       read=True, created=NOW("- interval '22 minutes'"))
for old, new in displaced:
    notify(pat_user.get(old['patient_id']), old['appointment_id'], 'reassignment',
           {'reason': 'your doctor was called to an urgent case', 'new_appointment_id': new['appointment_id'] if new else None},
           created=NOW("- interval '21 minutes'"))
for p in patients:
    if p['patient_id'] % 8 == 3:
        notify(pat_user.get(p['patient_id']), None, 'other', {'message': 'A new privacy notice (version 2) needs your acknowledgement.'})

plan_changes = [
    dict(trigger_type='traffic', trigger_ref='traffic_event:1', old_plan={'route_id': route_ids['car1_v1'], 'version': 1},
         new_plan={'route_id': route_ids['car1_v2'], 'version': 2, 'note': 'detour around road block'}, approved_by=ADMIN, changed_at=NOW("- interval '45 minutes'")),
    dict(trigger_type='alert', trigger_ref='emergency_alert:2', old_plan=None,
         new_plan={'dispatch_id': 4, 'patrol_car_id': 2, 'trip_id': er_live_trip['trip_id'], 'route_id': route_ids['car2_er'], 'to': 'ER'}, approved_by=ADMIN, changed_at=NOW("- interval '42 minutes'")),
    dict(trigger_type='alert', trigger_ref='emergency_alert:3', old_plan=None, new_plan={'dispatch_id': 6, 'patrol_car_id': 1, 'to': 'ER'},
         approved_by=ADMIN, changed_at=T(-1, 1129)),
    dict(trigger_type='urgent_case', trigger_ref='emergency_alert:4', old_plan={'doctor_id': URGENT_DOC, 'appointments': [o['appointment_id'] for o, _ in displaced]},
         new_plan={'urgent_appointment_id': urgent_appt['appointment_id'], 'moved_to': [n['appointment_id'] if n else None for _, n in displaced]},
         approved_by=ADMIN, changed_at=NOW("- interval '22 minutes'")),
    dict(trigger_type='car_unavailable', trigger_ref='resource_unavailability:2', old_plan={'patrol_car_id': 6},
         new_plan={'status': 'proposal pending', 'affected_appointments': [a['appointment_id'] for a in car6_appts],
                   'affected_trips': [t['trip_id'] for t in car6_trips]}, approved_by=None, changed_at=NOW("- interval '2 hours'")),
    dict(trigger_type='manual', trigger_ref=f"appointment:{resched_old['appointment_id']}", old_plan={'appointment_id': resched_old['appointment_id']},
         new_plan={'appointment_id': resched_new['appointment_id'] if resched_new else None, 'note': 'patient asked for a later date'}, approved_by=ADMIN, changed_at=T(-2, 700)),
]

# ============================================================ write SQL
emit('-- Synthetic demo data for the ADB home-care system (SY-005). GENERATED by make_seed.py; do not edit by hand.')
emit('-- Every person, phone, ID and record here is fake. Dates are relative to the day you run this (Asia/Taipei).')
emit('-- Run after schema_tables.sql and 20_reference_data.sql (and, optionally, hsinchu_roads.sql).')
emit('-- It EMPTIES the data tables first (keeps retention_rule, processing_purpose, privacy_notice and the road network).')
emit(f'-- All demo logins use the password "{PASSWORD}" (stored as an Argon2id hash): admin, custodian, dr01-dr12, crew01-crew15, pt01-pt40 (not every number exists).')
emit()
emit("SET client_encoding = 'UTF8';")
emit('BEGIN;')
emit("""CREATE FUNCTION pg_temp.day(d int) RETURNS date LANGUAGE sql STABLE AS
  $$ SELECT (now() AT TIME ZONE 'Asia/Taipei')::date + d $$;
CREATE FUNCTION pg_temp.ts(d int, t time) RETURNS timestamptz LANGUAGE sql STABLE AS
  $$ SELECT ((now() AT TIME ZONE 'Asia/Taipei')::date + d + t) AT TIME ZONE 'Asia/Taipei' $$;""")
emit()
TRUNC = ['access_log', 'auth_log', 'backup_log', 'destruction_log', 'destruction_request', 'evidence_file', 'diagnosis_update',
         'diagnosis_medication', 'diagnosis', 'consent', 'notice_ack', 'notification', 'plan_change_log', 'route_stop', 'route',
         'traffic_event', 'trip', 'dispatch', 'emergency_alert', 'appointment', 'care_request', 'car_equipment', 'car_crew_assignment',
         'patrol_schedule', 'resource_unavailability', 'doctor_slot', 'doctor_availability', 'patient_location', 'app_user',
         'patrol_car', 'equipment', 'crew_member', 'doctor', 'patient', 'clinic', 'location', 'area', 'specialty',
         'live_edge_speed', 'tdx_section_map', 'graph_sync_outbox']
emit('TRUNCATE ' + ', '.join(TRUNC) + ' RESTART IDENTITY CASCADE;')
emit()
emit('-- reference data (kept if 20_reference_data.sql already loaded it)')
insert('retention_rule', ['record_kind', 'min_years', 'years_after_majority', 'basis', 'effective_from'],
       [dict(record_kind=k, min_years=7, years_after_majority=7, basis='Medical Care Act Art. 70', effective_from='1900-01-01') for k in ('diagnosis', 'image', 'video')],
       ' ON CONFLICT (record_kind, effective_from) DO NOTHING')
insert('processing_purpose', ['purpose_code', 'description', 'lawful_basis'],
       [dict(purpose_code=a, description=b, lawful_basis=c) for a, b, c in PURPOSES], ' ON CONFLICT (purpose_code) DO NOTHING')
insert('privacy_notice', ['notice_version', 'body', 'published_at'], [
    dict(notice_version=1, body='Privacy notice v1 (synthetic): purpose, data categories, use, retention period and your rights.', published_at=T(-365, 0)),
    dict(notice_version=2, body='Privacy notice v2 (synthetic): adds recording of images and video for remote diagnosis.', published_at=T(-10, 0))],
    ' ON CONFLICT (notice_version) DO NOTHING')

emit('-- people, places, resources')
insert('specialty', ['specialty_code', 'name', 'required_equipment_type'], [dict(specialty_code=a, name=b, required_equipment_type=c) for a, b, c in SPECIALTIES])
insert('area', ['area_id', 'area_name', 'area_type', 'required_from', 'required_to', 'geom'],
       [dict(area_id=i, area_name=nm, area_type=ty, required_from=f, required_to=t,
             geom=S(f"ST_GeomFromText('MULTIPOLYGON((({w} {s_}, {e} {s_}, {e} {n}, {w} {n}, {w} {s_})))', 4326)"))
        for i, nm, ty, f, t, (w, s_, e, n) in AREAS])
insert('location', ['location_id', 'address', 'location_type', 'geom'], locations)
emit("""-- With the Hsinchu road network loaded: move every location onto the nearest road node and give it a real street name.
DO $$
BEGIN
  IF to_regclass('public.ways_vertices_pgr') IS NULL THEN
    RAISE NOTICE 'No road network (ways_vertices_pgr): locations keep their generated coordinates.';
    RETURN;
  END IF;
  UPDATE location l SET geom = (SELECT v.the_geom FROM ways_vertices_pgr v ORDER BY v.the_geom <-> l.geom LIMIT 1);
  -- Street name of the nearest road: English (OSM name:en) when the map has one, otherwise the Chinese name.
  UPDATE location l SET address = regexp_replace(l.address, 'Synthetic address',
           concat_ws(', ', 'No. ' || ((l.location_id * 37) % 280 + 1),
                  (SELECT w.name FROM ways w WHERE w.name IS NOT NULL ORDER BY w.the_geom <-> l.geom LIMIT 1)))
   WHERE l.address LIKE '%Synthetic address%';
END $$;
""")
insert('clinic', ['clinic_id', 'name', 'phone', 'location_id'], clinic_rows)
insert('patient', ['patient_id', 'full_name', 'birth_date', 'phone', 'email', 'national_id_hash', 'identity_verified_at',
                   'emergency_contact_name', 'emergency_contact_phone', 'guardian_name', 'guardian_phone'], patients)
insert('doctor', ['doctor_id', 'full_name', 'license_no', 'specialty_code', 'phone', 'email', 'clinic_id', 'practice_area_id'], doctors)
insert('crew_member', ['crew_member_id', 'full_name', 'role', 'license_no', 'phone', 'status'], crew)
insert('equipment', ['equipment_id', 'name', 'equipment_type', 'description'],
       [dict(equipment_id=i, name=n, equipment_type=t, description=f'{n} (synthetic inventory)') for i, n, t in EQUIPMENT])
insert('patrol_car', ['patrol_car_id', 'plate_number', 'vehicle_model', 'status', 'current_geom', 'last_seen_at', 'depot_location_id'], cars)
insert('app_user', ['user_id', 'username', 'password_hash', 'role', 'doctor_id', 'crew_member_id', 'patient_id', 'is_active'], users)
insert('patient_location', ['patient_location_id', 'patient_id', 'location_id', 'label', 'is_primary', 'valid_from', 'valid_to'], patient_locations)

emit('-- schedules')
avail = []
for d in doctors:
    for dow in range(7):
        for a, b in d['times']:
            avail.append(dict(doctor_id=d['doctor_id'], day_of_week=dow, start_time=hm(a), end_time=hm(b), slot_type='regular'))
        if d['evening']:
            avail.append(dict(doctor_id=d['doctor_id'], day_of_week=dow, start_time='18:00', end_time='20:00', slot_type='emergency'))
insert('doctor_availability', ['doctor_id', 'day_of_week', 'start_time', 'end_time', 'slot_type'], avail)
emit("""-- 30-minute slots from 30 days ago to 14 days ahead, generated from the weekly pattern
INSERT INTO doctor_slot (doctor_id, starts_at, ends_at, slot_type)
SELECT a.doctor_id, pg_temp.ts(d, a.start_time + make_interval(mins => 30 * m)),
       pg_temp.ts(d, a.start_time + make_interval(mins => 30 * m + 30)), a.slot_type
  FROM doctor_availability a
 CROSS JOIN generate_series(-30, 14) d
 CROSS JOIN LATERAL generate_series(0, (extract(epoch FROM a.end_time - a.start_time) / 1800)::int - 1) m
 WHERE extract(dow FROM pg_temp.day(d)) = a.day_of_week
 ORDER BY 2, 1;
""")
psched = []
for c in range(1, 7):
    z = CAR_ZONE[c]
    for dow in range(7):
        psched.append(dict(patrol_car_id=c, area_id=ZONES[z]['patrol'], day_of_week=dow, start_time='07:30', end_time='18:00', coverage_type='routine'))
        if c in (1, 3):
            psched.append(dict(patrol_car_id=c, area_id=ZONES[z]['patrol'], day_of_week=dow, start_time='18:00', end_time='22:00', coverage_type='emergency'))
emit('-- Xiangshan needs cover 07:00-22:00 but is only covered 07:30-18:00: a coverage gap for SD-006')
insert('patrol_schedule', ['patrol_car_id', 'area_id', 'day_of_week', 'start_time', 'end_time', 'coverage_type'], psched)
roster = ', '.join(f'({c},{2 * c - 1}),({c},{2 * c})' for c in range(1, 7))
emit(f"""-- crew shifts for 7 days back and 7 days ahead; crew 13 and 14 cover the evening emergency shifts of cars 1 and 3
INSERT INTO car_crew_assignment (patrol_car_id, crew_member_id, shift_start, shift_end)
SELECT r.car, r.crew, pg_temp.ts(d, '07:30'), pg_temp.ts(d, '18:30')
  FROM (VALUES {roster}) r(car, crew) CROSS JOIN generate_series(-7, 7) d
UNION ALL
SELECT r.car, r.crew, pg_temp.ts(d, '18:30'), pg_temp.ts(d, '22:30')
  FROM (VALUES (1, 13), (3, 14)) r(car, crew) CROSS JOIN generate_series(-7, 7) d
 ORDER BY 3, 1, 2;
""")
ce = []
for c, eqs in CAR_EQ.items():
    for e, st in eqs.items():
        ce.append(dict(patrol_car_id=c, equipment_id=e, quantity=2 if e == 3 else 1,
                       expiration_date=D(-10) if st == 'expired' else D(R.randint(60, 400)) if e in (2, 3, 4) else None, status=st))
insert('car_equipment', ['patrol_car_id', 'equipment_id', 'quantity', 'expiration_date', 'status'], ce)
insert('resource_unavailability', ['unavailability_id', 'doctor_id', 'patrol_car_id', 'crew_member_id', 'starts_at', 'ends_at', 'reason', 'created_by'], unavail)

emit('-- requests and bookings')
insert('care_request', ['request_id', 'patient_id', 'location_id', 'modality', 'window_start', 'window_end', 'specialty_code',
                        'preferred_doctor_id', 'notes', 'status', 'submitted_by', 'submitted_at'], care_requests)
# Demo for route planning (SD-003): six home visits for car 1 in the North area, 3 days after the load day,
# four in the morning block and two in the afternoon block. Fixed values, so the rest of the data is unchanged.
ROUTE_DEMO_DAY = 3
for pid, doc, t in [(2, 1, 540), (3, 2, 570), (6, 1, 630), (10, 2, 660), (11, 1, 840), (12, 2, 900)]:
    clash = [b['appointment_id'] for b in appointments if b['day'] == ROUTE_DEMO_DAY and b['status'] in ('requested', 'confirmed')
             and (b['patient_id'] == pid or ((b['doctor_id'] == doc or b['patrol_car_id'] == 1) and abs(b['t'] - t) < 30))]
    assert not clash, f'route demo visit for patient {pid} clashes with appointment(s) {clash}'
    a = dict(appointment_id=len(appointments) + 1, patient_id=pid, doctor_id=doc, patrol_car_id=1, location_id=home[pid],
             day=ROUTE_DEMO_DAY, t=t, modality='HomeVisit', status='confirmed', triage_level=3,
             spec=next(d['specialty_code'] for d in doctors if d['doctor_id'] == doc), care_request_id=None)
    appointments.append(a); A[a['appointment_id']] = a
for a in appointments:
    if a['t'] is None: continue       # the urgent consult has its own times and no slot
    a['slot_id'] = S(f"(SELECT slot_id FROM doctor_slot WHERE doctor_id = {a['doctor_id']} AND starts_at = pg_temp.ts({a['day']}, '{hm(a['t'])}'))")
    a['scheduled_start'] = T(a['day'], a['t'])
    a['scheduled_end'] = T(a['day'], a['t'] + 30)
for a in appointments:   # video-call room from the hospital system, for remote appointments only
    a['video_link'] = f"https://video.hsinchu-hospital.example/room/{sha('room', a['appointment_id'])[:10]}" if a['modality'] == 'Remote' else None
insert('appointment', ['appointment_id', 'patient_id', 'doctor_id', 'patrol_car_id', 'location_id', 'slot_id', 'care_request_id',
                       'modality', 'scheduled_start', 'scheduled_end', 'video_link', 'triage_level', 'status'], appointments)
insert('emergency_alert', ['alert_id', 'alert_type', 'patient_id', 'location_id', 'urgency_level', 'description', 'raised_by', 'reported_at', 'status',
                           'assigned_doctor_id', 'doctor_assigned_at', 'appointment_id'], alerts)
insert('dispatch', ['dispatch_id', 'alert_id', 'patrol_car_id', 'proposal_rank', 'est_minutes', 'status', 'proposed_at', 'confirmed_by', 'confirmed_at', 'acknowledged_at'], dispatches)
emit('-- car trips: pickups for hospital appointments (requested on their own page) and emergency transports to the ER')
insert('trip', ['trip_id', 'kind', 'patient_id', 'appointment_id', 'alert_id', 'pickup_location_id', 'destination_location_id', 'mobility_need', 'notes',
                'patrol_car_id', 'status', 'planned_pickup_at', 'planned_arrival_at', 'picked_up_at', 'arrived_at', 'requested_by', 'requested_at'], trips)

emit('-- routes: straight lines between stops first; replaced by real road routes below when the road network exists')
insert('route', ['route_id', 'patrol_car_id', 'route_date', 'version', 'is_active', 'reason', 'supersedes_route_id', 'computed_at'], routes)
insert('route_stop', ['route_stop_id', 'route_id', 'stop_seq', 'location_id', 'stop_type', 'appointment_id', 'trip_id', 'eta', 'delay_minutes', 'arrived_at', 'reachable'], stops)
v1, v2, c3 = route_ids['car1_v1'], route_ids['car1_v2'], route_ids['car3_v1']
emit(f"""UPDATE route r SET geom = g.line,
       distance_km = round((ST_Length(g.line::geography) * 1.3 / 1000)::numeric, 2),
       est_minutes = round((ST_Length(g.line::geography) * 1.3 / 1000 / 25 * 60)::numeric, 1)
  FROM (SELECT s.route_id, ST_MakeLine(array_agg(l.geom ORDER BY s.stop_seq)) line
          FROM route_stop s JOIN location l USING (location_id) GROUP BY s.route_id) g
 WHERE g.route_id = r.route_id;
-- car 1 version 2 bends around the road block on its 1st -> 2nd visit leg
UPDATE route SET geom = ST_AddPoint(geom, ST_SetSRID(ST_MakePoint(
         (ST_X(q.a) + ST_X(q.b)) / 2 - (ST_Y(q.b) - ST_Y(q.a)) / q.len * 0.004,
         (ST_Y(q.a) + ST_Y(q.b)) / 2 + (ST_X(q.b) - ST_X(q.a)) / q.len * 0.004), 4326), 2)
  FROM (SELECT a, b, greatest(sqrt(power(ST_X(b) - ST_X(a), 2) + power(ST_Y(b) - ST_Y(a), 2)), 1e-9) len
          FROM (SELECT ST_PointN(geom, 2) a, ST_PointN(geom, 3) b FROM route WHERE route_id = {v1}) p) q
 WHERE route_id = {v2};
""")
tev = [
    dict(traffic_event_id=1, event_type='roadblock', severity=4, is_blocked=True, cost_factor=1.0, source='manual', external_id=None,
         reported_by=crew_user[1], starts_at=NOW("- interval '50 minutes'"), ends_at=None,
         geom=S(f"(SELECT ST_Buffer(ST_LineInterpolatePoint(ST_MakeLine(ST_PointN(geom, 2), ST_PointN(geom, 3)), 0.5)::geography, 40)::geometry FROM route WHERE route_id = {v1})")),
    dict(traffic_event_id=2, event_type='congestion', severity=3, is_blocked=False, cost_factor=2.5, source='tdx', external_id='TDX-SIM-HSZ-0007',
         reported_by=None, starts_at=NOW("- interval '30 minutes'"), ends_at=NOW("+ interval '60 minutes'"),
         geom=S(f"(SELECT ST_Buffer(ST_LineInterpolatePoint(ST_MakeLine(ST_PointN(geom, 2), ST_PointN(geom, 3)), 0.5)::geography, 60)::geometry FROM route WHERE route_id = {c3})")),
    dict(traffic_event_id=3, event_type='construction', severity=2, is_blocked=False, cost_factor=1.5, source='manual', external_id=None,
         reported_by=ADMIN, starts_at=T(-9, 480), ends_at=T(-2, 1080), geom=S("ST_Buffer(ST_SetSRID(ST_MakePoint(120.995, 24.79), 4326)::geography, 80)::geometry")),
    dict(traffic_event_id=4, event_type='construction', severity=2, is_blocked=False, cost_factor=1.8, source='simulated', external_id=None,
         reported_by=ADMIN, starts_at=T(1, 420), ends_at=T(1, 960), geom=S("ST_Buffer(ST_SetSRID(ST_MakePoint(120.943, 24.78), 4326)::geography, 80)::geometry")),
    dict(traffic_event_id=5, event_type='other', severity=3, is_blocked=True, cost_factor=1.0, source='manual', external_id=None,
         reported_by=ADMIN, starts_at=T(5, 900), ends_at=T(6, 1320), geom=S("ST_Buffer(ST_SetSRID(ST_MakePoint(120.958, 24.82), 4326)::geography, 150)::geometry")),
]
insert('traffic_event', ['traffic_event_id', 'event_type', 'severity', 'is_blocked', 'cost_factor', 'geom', 'starts_at', 'ends_at', 'source', 'external_id', 'reported_by'], tev)
emit(f"""-- With the road network: real road routes (pgr_dijkstra on travel time), the road block on a real road of car 1's
-- planned route (version 2 avoids it), congestion on car 3's route, simulated live speeds and TDX section ids.
-- If anything here fails, it is skipped with a warning and the straight-line placeholders stay.
DO $$
DECLARE
  r record; s record; prev bigint; seg int; parts geometry[]; pg geometry; pd float8; ps float8;
  dist float8; secs float8; esql text; blocked bigint; congested bigint; mid bigint;
  base text := 'SELECT gid AS id, source, target, cost_s AS cost, reverse_cost_s AS reverse_cost FROM ways';
BEGIN
  IF to_regclass('public.ways') IS NULL THEN
    RAISE NOTICE 'No road network (ways): routes keep straight-line placeholder geometry.';
    RETURN;
  END IF;
  BEGIN
    FOR r IN SELECT route_id FROM route ORDER BY route_id LOOP
      esql := base || CASE WHEN r.route_id = {v2} AND blocked IS NOT NULL THEN ' WHERE gid <> ' || blocked ELSE '' END;
      parts := '{{}}'; dist := 0; secs := 0; prev := NULL; seg := 0;
      FOR s IN SELECT rs.route_stop_id,
                      (SELECT v.id FROM ways_vertices_pgr v ORDER BY v.the_geom <-> l.geom LIMIT 1) AS vid
                 FROM route_stop rs JOIN location l USING (location_id)
                WHERE rs.route_id = r.route_id ORDER BY rs.stop_seq LOOP
        IF prev IS NOT NULL AND prev <> s.vid THEN
          seg := seg + 1;
          SELECT ST_MakeLine(array_agg(CASE WHEN d.node = w.source THEN w.the_geom ELSE ST_Reverse(w.the_geom) END ORDER BY d.seq)),
                 sum(w.length_m), sum(d.cost)
            INTO pg, pd, ps
            FROM pgr_dijkstra(esql, prev, s.vid, true) d JOIN ways w ON w.gid = d.edge;
          IF pg IS NULL THEN
            UPDATE route_stop SET reachable = false WHERE route_stop_id = s.route_stop_id;
          ELSE
            parts := parts || pg; dist := dist + pd; secs := secs + ps;
            IF seg = 2 AND r.route_id IN ({v1}, {c3}) THEN   -- the 1st -> 2nd visit leg: pick its middle road segment
              SELECT x.edge INTO STRICT mid FROM (
                SELECT d.edge, row_number() OVER (ORDER BY d.seq) rn, count(*) OVER () n
                  FROM pgr_dijkstra(esql, prev, s.vid, true) d WHERE d.edge <> -1) x
               WHERE x.rn = (x.n + 1) / 2;
              IF r.route_id = {v1} THEN blocked := mid; ELSE congested := mid; END IF;
            END IF;
          END IF;
        END IF;
        prev := s.vid;
      END LOOP;
      IF array_length(parts, 1) > 0 THEN
        UPDATE route SET geom = ST_MakeLine(parts), distance_km = round((dist / 1000)::numeric, 2),
               est_minutes = round((secs / 60)::numeric, 1) WHERE route_id = r.route_id;
      END IF;
    END LOOP;
    IF blocked IS NOT NULL THEN
      UPDATE traffic_event SET geom = (SELECT ST_LineSubstring(the_geom, 0.3, 0.7) FROM ways WHERE gid = blocked) WHERE traffic_event_id = 1;
    END IF;
    IF congested IS NOT NULL THEN
      UPDATE traffic_event SET geom = (SELECT ST_LineSubstring(the_geom, 0.2, 0.8) FROM ways WHERE gid = congested) WHERE traffic_event_id = 2;
    END IF;
  EXCEPTION WHEN others THEN
    RAISE WARNING 'Road routes skipped (%); routes keep straight-line placeholder geometry.', SQLERRM;
  END;
  -- simulated live speeds and TDX section mapping for main roads (RT-001 without a TDX account)
  INSERT INTO live_edge_speed (way_gid, speed_kmh, observed_at, source)
  SELECT gid, round((maxspeed_forward * (0.45 + (gid * 37 % 50) / 100.0))::numeric, 1), now() - interval '2 minutes', 'simulated'
    FROM ways WHERE highway IN ('trunk', 'primary', 'secondary', 'tertiary') ORDER BY gid LIMIT 400;
  INSERT INTO tdx_section_map (tdx_section_id, way_gid)
  SELECT 'HSZ-SIM-' || lpad(((row_number() OVER (ORDER BY gid) + 4) / 5)::text, 4, '0'), gid
    FROM ways WHERE highway IN ('trunk', 'primary') ORDER BY gid LIMIT 200;
END $$;
""")

emit('-- notifications and plan changes')
insert('notification', ['recipient_user_id', 'appointment_id', 'kind', 'payload', 'created_at', 'read_at', 'response'], notifications)
insert('plan_change_log', ['trigger_type', 'trigger_ref', 'old_plan', 'new_plan', 'approved_by', 'changed_at'], plan_changes)

emit('-- clinical records and compliance (diagnosis.retention_until is set by the schema trigger)')
insert('notice_ack', ['patient_id', 'notice_version', 'acknowledged_at'], acks)
insert('consent', ['patient_id', 'appointment_id', 'consent_type', 'purpose_code', 'given_by_name', 'relationship', 'method', 'given_at', 'withdrawn_at'], consents)
insert('diagnosis', ['diagnosis_id', 'patient_id', 'doctor_id', 'appointment_id', 'modality', 'diagnosed_at', 'symptoms', 'icd10_code',
                     'disease_name', 'summary', 'treatment', 'status', 'identity_check_method', 'record_hash', 'signature_type',
                     'doctor_signature', 'signed_at', 'is_human_trial'], diagnoses)
insert('diagnosis_medication', ['diagnosis_id', 'drug_name', 'dose', 'frequency', 'duration_days'], meds)
insert('diagnosis_update', ['diagnosis_id', 'updated_by', 'changed_at', 'previous_status', 'new_status', 'notes'], updates)
insert('evidence_file', ['evidence_id', 'diagnosis_id', 'appointment_id', 'uploaded_by', 'file_type', 'storage_uri', 'sha256', 'size_bytes',
                         'mime_type', 'captured_at', 'stored_at', 'encryption_key_id', 'integrity_status', 'last_verified_at'], evidence)   # retention_until: set by trigger
insert('access_log', ['user_id', 'diagnosis_id', 'evidence_id', 'action', 'outcome', 'purpose_code', 'accessed_at', 'ip_address'], access)
insert('destruction_request', ['request_id', 'diagnosis_id', 'evidence_id', 'requested_by', 'requested_at', 'status', 'decided_by', 'decided_at'], destruction_requests)
insert('destruction_log', ['record_type', 'record_id', 'file_sha256', 'destroyed_at', 'approved_by', 'method'], destruction_logs)

emit('-- system logs')
auth = []
for u in users:
    if not u['is_active']: continue
    for _ in range(R.randint(1, 4)):
        d, m = -R.randint(0, 14), R.randint(420, 1260)
        auth.append(dict(username=u['username'], user_id=u['user_id'], event='login', ip_address=f'10.{R.randint(0, 50)}.{R.randint(0, 255)}.{R.randint(2, 250)}', at=T(d, m)))
        if R.random() < 0.6:
            auth.append(dict(username=u['username'], user_id=u['user_id'], event='logout', ip_address=auth[-1]['ip_address'], at=T(d, m + R.randint(10, 240))))
for k in range(3):
    auth.append(dict(username='admin', user_id=ADMIN, event='login_failed', ip_address=f'203.0.113.{40 + k}', at=NOW(f"- interval '{5 - k} hours'")))
auth.append(dict(username='root', user_id=None, event='login_failed', ip_address='198.51.100.23', at=NOW("- interval '2 days'")))
insert('auth_log', ['username', 'user_id', 'event', 'ip_address', 'at'], auth)
backups = []
for d in range(-14, 1):
    ok = d != -5
    backups.append(dict(started_at=T(d, 120), finished_at=T(d, 127) if ok else T(d, 121), status='ok' if ok else 'failed',
                        target_uri=S(f"'file:///backups/healthcare_' || to_char(pg_temp.day({d}), 'YYYYMMDD') || '.dump'"),
                        size_bytes=R.randint(40_000_000, 46_000_000) if ok else None, checksum=sha('backup', d) if ok else None))
insert('backup_log', ['started_at', 'finished_at', 'target_uri', 'size_bytes', 'checksum', 'status'], backups)
emit(f"""-- one failed graph sync event (GFR-005 demo); every other insert above queued a pending event through the triggers
INSERT INTO graph_sync_outbox (entity, entity_id, op, status, attempts, last_error, created_at)
VALUES ('appointment', '{appointments[-1]['appointment_id']}', 'upsert', 'failed', 5, 'ServiceUnavailable: could not connect to Neo4j (synthetic)', now() - interval '1 hour');

-- move every id sequence past the ids used above
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT table_name, column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND column_default LIKE 'nextval(%' LOOP
    EXECUTE format('SELECT setval(pg_get_serial_sequence(%L, %L), coalesce((SELECT max(%I) FROM %I), 0) + 1, false)',
                   c.table_name, c.column_name, c.column_name, c.table_name);
  END LOOP;
END $$;
COMMIT;

SELECT 'seed loaded' AS status, (SELECT count(*) FROM patient) AS patients, (SELECT count(*) FROM appointment) AS appointments,
       (SELECT count(*) FROM doctor_slot) AS slots, (SELECT count(*) FROM diagnosis) AS diagnoses,
       (SELECT count(*) FROM graph_sync_outbox WHERE status = 'pending') AS pending_graph_events;
""")

with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
    f.write('\n'.join(out))
print(f'wrote {OUT}: {len(appointments)} appointments, {len(trips)} trips, {len(diagnoses)} diagnoses, sick doctor {sick_doc}, '
      f'urgent doctor {URGENT_DOC}, recording consent withdrawn by patient {recording_withdrawn}')
