# Converts the MOI village boundary shapefile (data.gov.tw dataset 7438, 村里界圖(TWD97經緯度)) to a simplified
# GeoJSON for one county, used by the map tab (data/hsinchu_villages.geojson). Standard library only.
# usage: python3 -I tools/shp2geojson.py <downloaded zip> VILLAGE_NLSC_<version> 新竹市 data/hsinchu_villages.geojson
import json, struct, sys, zipfile, io

zpath, base, county, out = sys.argv[1:5]
z = zipfile.ZipFile(zpath)
def member(ext):
    for i in z.infolist():
        if i.filename.lower() == (base + ext).lower():
            return z.read(i)
    raise SystemExit('missing ' + base + ext)
enc = member('.cpg').decode('ascii').strip() if any(i.filename.lower() == (base + '.cpg').lower() for i in z.infolist()) else 'utf-8'
enc = {'UTF-8': 'utf-8', '65001': 'utf-8', 'BIG5': 'big5'}.get(enc.upper(), enc)
print('prj:', member('.prj').decode('ascii', 'replace')[:80])

# --- dBASE
dbf = member('.dbf')
nrec, hlen, rlen = struct.unpack('<IHH', dbf[4:12])
fields, pos = [], 32
while dbf[pos] != 0x0D:
    name = dbf[pos:pos + 11].split(b'\0')[0].decode('ascii')
    flen = dbf[pos + 16]
    fields.append((name, flen)); pos += 32
records = []
for r in range(nrec):
    off = hlen + r * rlen + 1
    rec = {}
    for name, flen in fields:
        rec[name] = dbf[off:off + flen].decode(enc, 'replace').strip(); off += flen
    records.append(rec)
print('fields:', [f[0] for f in fields], 'records:', nrec)

# --- shapefile (via .shx offsets)
shp, shx = member('.shp'), member('.shx')
def polygon(i):
    off = struct.unpack('>I', shx[100 + i * 8:104 + i * 8])[0] * 2
    stype = struct.unpack('<i', shp[off + 8:off + 12])[0]
    if stype == 0: return []
    assert stype in (5, 15, 25), stype
    nparts, npts = struct.unpack('<ii', shp[off + 44:off + 52])
    parts = list(struct.unpack('<%di' % nparts, shp[off + 52:off + 52 + 4 * nparts])) + [npts]
    p0 = off + 52 + 4 * nparts
    pts = [struct.unpack('<dd', shp[p0 + 16 * k:p0 + 16 * k + 16]) for k in range(npts)]
    return [pts[parts[j]:parts[j + 1]] for j in range(nparts)]

def dp(points, eps):
    if len(points) < 5: return points
    stack, keep = [(0, len(points) - 1)], {0, len(points) - 1}
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = points[a], points[b]
        dx, dy = x2 - x1, y2 - y1; L2 = dx * dx + dy * dy
        best, idx = 0, None
        for k in range(a + 1, b):
            x, y = points[k]
            if L2 == 0: d = (x - x1) ** 2 + (y - y1) ** 2
            else:
                t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / L2))
                d = (x - x1 - t * dx) ** 2 + (y - y1 - t * dy) ** 2
            if d > best: best, idx = d, k
        if idx is not None and best > eps * eps:
            keep.add(idx); stack += [(a, idx), (idx, b)]
    return [points[k] for k in sorted(keep)]

EPS = 0.00003   # ~3 m
feats = []
for i, rec in enumerate(records):
    if rec.get('COUNTYNAME') != county: continue
    rings = []
    for ring in polygon(i):
        s = dp(ring, EPS)
        if len(s) >= 4: rings.append([[round(x, 6), round(y, 6)] for x, y in s])
    # Shapefile rings: clockwise = outer, counter-clockwise = hole. Group holes under the preceding outer ring.
    polys = []
    for ring in rings:
        area = sum(ring[k][0] * ring[k + 1][1] - ring[k + 1][0] * ring[k][1] for k in range(len(ring) - 1))
        if area < 0 or not polys: polys.append([ring])
        else: polys[-1].append(ring)
    feats.append({'type': 'Feature', 'properties': {'town': rec['TOWNNAME'], 'village': rec['VILLNAME'], 'code': rec.get('VILLCODE', '')},
                  'geometry': {'type': 'MultiPolygon', 'coordinates': polys}})
feats.sort(key=lambda f: (f['properties']['town'], f['properties']['code']))
fc = {'type': 'FeatureCollection', 'source': '內政部國土測繪中心 村里界圖(TWD97經緯度) ' + base, 'features': feats}
open(out, 'w', encoding='utf-8').write(json.dumps(fc, ensure_ascii=False, separators=(',', ':')))
from collections import Counter
print('features:', len(feats), Counter(f['properties']['town'] for f in feats))
print('empty village names:', sum(1 for f in feats if not f['properties']['village']))
