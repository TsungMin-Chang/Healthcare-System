#!/usr/bin/env python3
"""Build the Hsinchu City road network for pgRouting from OpenStreetMap.

    python3 osm_to_pgrouting.py                       # download Hsinchu City roads, write hsinchu_roads.sql
    python3 osm_to_pgrouting.py --osm my_area.osm     # use an .osm file you already have

Python standard library only (no osm2pgrouting needed). Output: a SQL file that creates
    ways_vertices_pgr (id, osm_id, lon, lat, the_geom)   road junctions and dead ends
    ways (gid, osm_id, name, highway, source, target, length_m, cost, reverse_cost,
          cost_s, reverse_cost_s, maxspeed_forward, maxspeed_backward, oneway, x1, y1, x2, y2, the_geom)
Column names follow osm2pgrouting, so standard pgRouting examples work:
    SELECT * FROM pgr_dijkstra('SELECT gid AS id, source, target, cost_s AS cost, reverse_cost_s AS reverse_cost FROM ways', 1, 2);
cost / reverse_cost are metres, cost_s / reverse_cost_s are seconds; -1 means "no travel in that direction" (one-way).
Only the largest connected part of the network is kept, so every vertex can reach the others.

Load it with psql (COPY needs psql; pgAdmin's Query Tool and the Supabase SQL editor can't run it).
Map data (c) OpenStreetMap contributors, ODbL: credit "OpenStreetMap contributors" on your map and poster.
"""
import argparse, math, os, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

# Hsinchu City (East, North, Xiangshan districts) plus a small margin: south, west, north, east
BBOX = (24.715, 120.86, 24.86, 121.04)
DEFAULT_SPEED = {  # km/h when the road has no maxspeed tag
    'motorway': 100, 'motorway_link': 60, 'trunk': 70, 'trunk_link': 50, 'primary': 50, 'primary_link': 40,
    'secondary': 50, 'secondary_link': 40, 'tertiary': 40, 'tertiary_link': 30, 'unclassified': 30,
    'residential': 30, 'living_street': 10, 'service': 15,
}
OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter']


def download(path):
    s, w, n, e = BBOX
    kinds = '|'.join(DEFAULT_SPEED)
    q = f'[out:xml][timeout:300];(way["highway"~"^({kinds})$"]({s},{w},{n},{e}););(._;>;);out body;'
    print(f'Downloading Hsinchu City roads from Overpass (1-3 minutes)...', file=sys.stderr)
    for url in OVERPASS:
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({'data': q}).encode(),
                                         headers={'User-Agent': 'adb-homecare-student-project/1.0'})
            with urllib.request.urlopen(req, timeout=600) as r, open(path + '.part', 'wb') as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            os.replace(path + '.part', path)
            break
        except Exception as e:
            print(f'  {url} failed: {e}', file=sys.stderr)
    else:
        sys.exit('Download failed. Wait a few minutes and try again (the free map server limits busy times).')
    print(f'Saved {path} ({os.path.getsize(path) / 1e6:.1f} MB)', file=sys.stderr)


def speed_of(tags):
    v = tags.get('maxspeed', '')
    num = ''.join(ch for ch in v.split(';')[0] if ch.isdigit() or ch == '.')
    try:
        sp = float(num)
        return sp * 1.609 if 'mph' in v else sp
    except ValueError:
        return float(DEFAULT_SPEED[tags['highway']])


def haversine(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(h))


def esc(v):
    if v is None: return r'\N'
    return str(v).replace('\\', '\\\\').replace('\t', '\\t').replace('\n', '\\n').replace('\r', '\\r')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument('--osm', help='existing .osm (XML) file; default: download to hsinchu.osm')
    ap.add_argument('--out', default=os.path.join(here, 'hsinchu_roads.sql'))
    a = ap.parse_args()
    osm = a.osm or os.path.join(here, 'hsinchu.osm')
    if not a.osm and not os.path.exists(osm):
        download(osm)

    nodes, ways = {}, []
    for _, el in ET.iterparse(osm, events=('end',)):
        if el.tag == 'node':
            nodes[int(el.get('id'))] = (float(el.get('lon')), float(el.get('lat')))
            el.clear()
        elif el.tag == 'way':
            tags = {t.get('k'): t.get('v') for t in el.findall('tag')}
            if tags.get('highway') in DEFAULT_SPEED and tags.get('access') not in ('no', 'private') and tags.get('area') != 'yes':
                ways.append((int(el.get('id')), [int(n.get('ref')) for n in el.findall('nd')], tags))
            el.clear()
    if not ways:
        sys.exit('No roads found in the OSM file.')

    uses = {}
    for _, refs, _ in ways:
        for r in refs:
            uses[r] = uses.get(r, 0) + 1

    segs = []  # (osm_id, name, highway, [node ids], oneway_fwd_only, speed)
    for wid, refs, tags in ways:
        refs = [r for r in refs if r in nodes]
        ow = tags.get('oneway', '')
        backward = ow in ('-1', 'reverse')
        oneway = backward or ow in ('yes', 'true', '1') or tags.get('junction') in ('roundabout', 'circular') or \
            (tags['highway'] == 'motorway' and ow != 'no')
        if backward: refs = refs[::-1]
        sp = speed_of(tags)
        start = 0
        for i in range(1, len(refs)):
            if i == len(refs) - 1 or uses[refs[i]] > 1:
                part = refs[start:i + 1]
                if part[0] != part[-1] or len(part) > 2:
                    segs.append((wid, tags.get('name:en') or tags.get('name'), tags['highway'], part, oneway, sp))
                start = i

    # keep the largest connected component
    parent = {}
    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for s in segs:
        ra, rb = find(s[3][0]), find(s[3][-1])
        if ra != rb: parent[ra] = rb
    size = {}
    for s in segs:
        r = find(s[3][0]); size[r] = size.get(r, 0) + 1
    main_root = max(size, key=size.get)
    segs = [s for s in segs if find(s[3][0]) == main_root]

    vid = {}
    for s in segs:
        for n in (s[3][0], s[3][-1]):
            vid.setdefault(n, len(vid) + 1)

    with open(a.out, 'w', encoding='utf-8', newline='\n') as f:
        f.write('-- Hsinchu City road network for pgRouting. GENERATED by osm_to_pgrouting.py from OpenStreetMap data.\n'
                '-- Map data (c) OpenStreetMap contributors, ODbL. Load with psql (uses COPY ... FROM stdin).\n'
                "SET client_encoding = 'UTF8';\nBEGIN;\n"
                'DROP TABLE IF EXISTS ways CASCADE;\nDROP TABLE IF EXISTS ways_vertices_pgr CASCADE;\n'
                'CREATE TABLE ways_vertices_pgr (\n  id BIGINT PRIMARY KEY,\n  osm_id BIGINT,\n  lon DOUBLE PRECISION,\n'
                '  lat DOUBLE PRECISION,\n  the_geom geometry(Point,4326) NOT NULL\n);\n'
                'CREATE TABLE ways (\n  gid BIGINT PRIMARY KEY,\n  osm_id BIGINT,\n  name TEXT,\n  highway TEXT NOT NULL,\n'
                '  source BIGINT NOT NULL REFERENCES ways_vertices_pgr,\n  target BIGINT NOT NULL REFERENCES ways_vertices_pgr,\n'
                '  length_m DOUBLE PRECISION NOT NULL,\n  cost DOUBLE PRECISION NOT NULL,\n  reverse_cost DOUBLE PRECISION NOT NULL,\n'
                '  cost_s DOUBLE PRECISION NOT NULL,\n  reverse_cost_s DOUBLE PRECISION NOT NULL,\n'
                '  maxspeed_forward DOUBLE PRECISION,\n  maxspeed_backward DOUBLE PRECISION,\n  oneway BOOLEAN NOT NULL,\n'
                '  x1 DOUBLE PRECISION, y1 DOUBLE PRECISION, x2 DOUBLE PRECISION, y2 DOUBLE PRECISION,\n'
                '  the_geom geometry(LineString,4326) NOT NULL\n);\n')
        f.write('COPY ways_vertices_pgr (id, osm_id, lon, lat, the_geom) FROM stdin;\n')
        for n, i in vid.items():
            lon, lat = nodes[n]
            f.write(f'{i}\t{n}\t{lon}\t{lat}\tSRID=4326;POINT({lon} {lat})\n')
        f.write('\\.\n')
        f.write('COPY ways (gid, osm_id, name, highway, source, target, length_m, cost, reverse_cost, cost_s, reverse_cost_s, '
                'maxspeed_forward, maxspeed_backward, oneway, x1, y1, x2, y2, the_geom) FROM stdin;\n')
        for gid, (wid, name, hw, part, oneway, sp) in enumerate(segs, 1):
            pts = [nodes[n] for n in part]
            length = sum(haversine(pts[k], pts[k + 1]) for k in range(len(pts) - 1)) or 0.01
            secs = length / (sp / 3.6)
            line = 'SRID=4326;LINESTRING(' + ','.join(f'{x} {y}' for x, y in pts) + ')'
            row = [gid, wid, name, hw, vid[part[0]], vid[part[-1]], round(length, 2), round(length, 2),
                   -1 if oneway else round(length, 2), round(secs, 2), -1 if oneway else round(secs, 2),
                   round(sp, 1), None if oneway else round(sp, 1), 't' if oneway else 'f',
                   pts[0][0], pts[0][1], pts[-1][0], pts[-1][1], line]
            f.write('\t'.join(esc(v) for v in row) + '\n')
        f.write('\\.\n'
                'CREATE INDEX ways_geom_idx ON ways USING gist (the_geom);\n'
                'CREATE INDEX ways_source_idx ON ways (source);\nCREATE INDEX ways_target_idx ON ways (target);\n'
                'CREATE INDEX ways_vertices_geom_idx ON ways_vertices_pgr USING gist (the_geom);\n'
                'COMMIT;\nANALYZE ways;\nANALYZE ways_vertices_pgr;\n'
                f"SELECT 'roads loaded' AS status, (SELECT count(*) FROM ways) AS road_segments, (SELECT count(*) FROM ways_vertices_pgr) AS junctions;\n")
    print(f'Wrote {a.out}: {len(segs)} road segments, {len(vid)} junctions', file=sys.stderr)


if __name__ == '__main__':
    main()
