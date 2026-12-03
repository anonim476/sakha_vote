# Границы 15 территорий Якутска для карты сайта (frontend/data/districts.geojson).
# 10 — официальные границы из OpenStreetMap (admin_level 9: 8 округов, Марха, Кангалассы).
# 5 пригородов без границ в OSM — приблизительно: остаток городского округа делится по ближайшему селу.
#
# Как обновить:
#   1) скачать геометрию из Overpass API в geom.json:
#      curl --data-urlencode 'data=[out:json][timeout:180];rel(id:1444344,18417246,18417593,18417693,18417755,18434806,18434862,18434918,18435015,18435037,18435102);out geom;' https://overpass-api.de/api/interpreter -o geom.json
#   2) pip install shapely
#   3) python tools/build_districts.py geom.json frontend/data/districts.geojson
# Данные © участники OpenStreetMap, лицензия ODbL.
import json, sys, os
sys.stdout.reconfigure(encoding="utf-8")
from shapely.geometry import LineString, Point, MultiPoint, mapping, shape
from shapely.ops import polygonize, unary_union, voronoi_diagram

data = json.load(open(sys.argv[1], encoding="utf-8"))

OSM = {  # id relation -> наш код округа
    18434918: "avtodorozhny", 18417593: "gagarinsky", 18417693: "gubinsky", 18417755: "oktyabrsky",
    18434862: "promyshlenny", 18434806: "saisarsky", 18435015: "stroitelny", 18435037: "tsentralny",
    18435102: "kangalassy", 18417246: "markha",
}
CITY = 1444344
# сёла пригородных территорий (координаты — узлы place=village в OSM)
SETTLEMENTS = {
    "magan": [(129.5326, 62.1025)],
    "prigorodny": [(129.7031, 61.9859)],
    "tabaga": [(129.5992, 61.8549), (129.6455, 61.8146)],
    "tulagino-kildyamsky": [(129.8758, 62.2513), (129.8208, 62.2805), (129.8439, 62.2286)],
    "khatassky": [(129.6369, 61.9070)],
}


def polygon_of(rel):
    lines = []
    for m in rel["members"]:
        if m["type"] == "way" and m.get("role") in ("outer", "") and m.get("geometry"):
            lines.append(LineString([(p["lon"], p["lat"]) for p in m["geometry"]]))
    polys = list(polygonize(unary_union(lines)))
    inner = [LineString([(p["lon"], p["lat"]) for p in m["geometry"]]) for m in rel["members"]
             if m["type"] == "way" and m.get("role") == "inner" and m.get("geometry")]
    geom = unary_union(polys)
    for hole in polygonize(unary_union(inner)) if inner else []:
        geom = geom.difference(hole)
    return geom.buffer(0)


rels = {e["id"]: e for e in data["elements"] if e["type"] == "relation"}
missing = [r for r in list(OSM) + [CITY] if r not in rels]
assert not missing, missing
shapes = {code: polygon_of(rels[rid]) for rid, code in OSM.items()}
city = polygon_of(rels[CITY])
for code, g in shapes.items():
    print(f"{code:22s} valid={g.is_valid} area={g.area:.5f} inside_city={g.difference(city).area / g.area:.3f}")

rest = city.difference(unary_union(list(shapes.values()))).buffer(0)
pts, owner = [], []
for code, lst in SETTLEMENTS.items():
    for lon, lat in lst:
        assert rest.contains(Point(lon, lat)) or rest.distance(Point(lon, lat)) < 0.02, (code, lon, lat)
        pts.append(Point(lon, lat)); owner.append(code)
cells = voronoi_diagram(MultiPoint(pts), envelope=city.envelope.buffer(0.5))
parts = {code: [] for code in SETTLEMENTS}
for cell in cells.geoms:
    i = next(k for k, p in enumerate(pts) if cell.contains(p))
    parts[owner[i]].append(cell)
for code, cl in parts.items():
    g = unary_union(cl).intersection(rest).buffer(0)
    # мелкие обрезки (островки, щели между границами) не нужны
    if g.geom_type == "MultiPolygon":
        g = unary_union([p for p in g.geoms if p.area > 2e-5])
    shapes[code] = g
    print(f"{code:22s} approx area={g.area:.5f}")

APPROX = set(SETTLEMENTS)
features = []
for code, g in shapes.items():
    tol = 0.0004 if code not in APPROX else 0.0015
    s = g.simplify(tol, preserve_topology=True)
    geo = json.loads(json.dumps(mapping(s)), parse_float=lambda x: round(float(x), 5))
    features.append({"type": "Feature", "properties": {"id": code, "approx": code in APPROX}, "geometry": geo})
out = {"type": "FeatureCollection",
       "source": "OpenStreetMap contributors, ODbL (admin_level 9); 5 пригородов — приблизительно",
       "features": features}
dst = sys.argv[2]
text = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
open(dst, "w", encoding="utf-8").write(text)
print("written", dst, len(text) // 1024, "KB")
