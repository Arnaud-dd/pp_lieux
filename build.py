# Parisien Pressé — base de lieux (restos, commerces, culture…) d'Île-de-France pour la recherche par nom.
# Source : OpenStreetMap (extrait Île-de-France de Geofabrik), © les contributeurs d'OpenStreetMap, licence ODbL.
# Sortie (dossier site/, publié sur GitHub Pages) :
#   index.json        {"v": date, "n": nombre de lieux, "k": [débuts de mots qui ont un fichier], "s": [taille de chaque fichier en Ko]}
#   p/<début>.json    [[nom, catégorie, lat, lon, adresse], …] : les lieux dont un mot du nom commence par <début>
#   c/<cat>/<x>-<y>.json  les lieux d'une catégorie dans un carré de ~2,8 km (+ cuisine pour les restos : [nom, cat, lat, lon, adresse, cuisine])
# Le téléphone charge index.json une fois, puis seulement le petit fichier des lettres tapées.
import json, os, re, sys, time, unicodedata, subprocess
from collections import defaultdict

PBF = sys.argv[1] if len(sys.argv) > 1 else "idf.osm.pbf"
OUT = "site"
IDF = (1.44, 48.12, 3.56, 49.24)
TX, TY = 0.0375, 0.025   # carrés de la recherche par catégorie (≈ 2,8 km de côté)
MAXF = 120_000          # octets : au-delà, le fichier est redécoupé (2 → 3 → 4 lettres)
STOP = set("de du des la le les l d et au aux en sur sous a the of and chez".split())

def norm(s):
    s = s.lower().replace("œ", "oe").replace("æ", "ae").replace("ß", "ss")
    s = unicodedata.normalize("NFD", s); s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()
def toks(name): return [w for w in norm(name).split() if len(w) >= 2 and w not in STOP]

# ----- catégories (OSM → code court ; l'appli met l'icône et le libellé) -----
AMENITY = {"restaurant": "resto", "fast_food": "fastfood", "food_court": "fastfood", "cafe": "cafe", "ice_cream": "glace", "bar": "bar", "pub": "bar", "biergarten": "bar",
           "nightclub": "club", "pharmacy": "pharmacie", "doctors": "sante", "dentist": "sante", "clinic": "sante", "hospital": "hopital", "veterinary": "veto",
           "bank": "banque", "post_office": "poste", "townhall": "mairie", "police": "police", "school": "ecole", "college": "ecole", "university": "ecole",
           "kindergarten": "ecole", "library": "biblio", "cinema": "cinema", "theatre": "theatre", "arts_centre": "theatre", "concert_hall": "theatre",
           "community_centre": "lieu", "social_centre": "lieu", "marketplace": "marche", "place_of_worship": "culte", "music_school": "ecole",
           "language_school": "ecole", "driving_school": "ecole", "events_venue": "lieu", "conference_centre": "lieu", "exhibition_centre": "lieu", "casino": "lieu",
           "coworking_space": "lieu", "courthouse": "admin", "embassy": "admin", "public_building": "admin", "prison": "admin", "fire_station": "admin", "swimming_pool": "piscine"}
LEISURE = {"park": "parc", "garden": "parc", "nature_reserve": "parc", "sports_centre": "sport", "fitness_centre": "sport", "stadium": "sport", "swimming_pool": "piscine",
           "water_park": "piscine", "ice_rink": "sport", "bowling_alley": "loisir", "escape_game": "loisir", "amusement_arcade": "loisir", "dance": "loisir",
           "golf_course": "sport", "climbing": "sport", "sports_hall": "sport", "trampoline_park": "loisir", "miniature_golf": "loisir", "dog_park": "parc"}
TOURISM = {"museum": "musee", "gallery": "musee", "attraction": "visite", "zoo": "visite", "aquarium": "visite", "theme_park": "visite", "viewpoint": "visite",
           "hotel": "hotel", "hostel": "hotel", "guest_house": "hotel", "motel": "hotel", "apartment": None, "camp_site": "hotel"}
SHOP = {"supermarket": "supermarche", "convenience": "superette", "bakery": "boulangerie", "pastry": "boulangerie", "butcher": "alim", "greengrocer": "alim",
        "cheese": "alim", "deli": "alim", "wine": "alim", "alcohol": "alim", "frozen_food": "alim", "confectionery": "alim", "chocolate": "alim", "coffee": "alim",
        "tea": "alim", "seafood": "alim", "organic": "alim", "farm": "alim", "beverages": "alim", "spices": "alim", "health_food": "alim",
        "clothes": "mode", "shoes": "mode", "boutique": "mode", "fashion_accessories": "mode", "bag": "mode", "jewelry": "mode", "watches": "mode",
        "books": "livres", "stationery": "livres", "newsagent": "livres", "hairdresser": "beaute", "beauty": "beaute", "cosmetics": "beaute", "perfumery": "beaute",
        "optician": "opticien", "chemist": "beaute", "mall": "centre", "department_store": "centre", "electronics": "tech", "mobile_phone": "tech", "computer": "tech",
        "furniture": "maison", "doityourself": "maison", "hardware": "maison", "garden_centre": "maison", "florist": "fleurs", "sports": "sportshop",
        "bicycle": "velo", "toys": "jouets", "music": "tech", "games": "jouets", "pet": "animaux", "laundry": "service", "dry_cleaning": "service",
        "car": "auto", "car_repair": "auto", "tobacco": "tabac", "e-cigarette": "tabac", "travel_agency": "service", "copyshop": "service"}
DROP_SHOP = {"vacant", "yes", "no"}

def cat_of(t):
    a = t.get("amenity")
    if a in AMENITY: return AMENITY[a]
    if a: return None                                     # parking, distributeur, Vélib', bancs, toilettes… : non
    l = t.get("leisure")
    if l in LEISURE: return LEISURE[l]
    tr = t.get("tourism")
    if tr in TOURISM: return TOURISM[tr]
    s = t.get("shop")
    if s and s not in DROP_SHOP: return SHOP.get(s, "boutique")
    if t.get("healthcare") in ("doctor", "dentist", "clinic", "hospital", "physiotherapist", "laboratory", "centre", "psychotherapist"): return "sante"
    return None

def addr_of(t):
    hn, st = t.get("addr:housenumber"), t.get("addr:street")
    pc, city = t.get("addr:postcode") or "", t.get("addr:city") or ""
    a = (f"{hn} {st}" if hn and st else st or "")
    if re.fullmatch(r"750\d\d", pc): c = f"Paris {int(pc[3:])}e".replace("Paris 1e", "Paris 1er")
    else: c = city
    return ", ".join(x for x in (a, c) if x)

def main():
    import osmium
    t0 = time.time(); places = []
    class H(osmium.SimpleHandler):
        def _add(self, tags, lon, lat):
            n = tags.get("name")
            if not n or not (IDF[0] <= lon <= IDF[2] and IDF[1] <= lat <= IDF[3]): return
            t = {k: v for k, v in tags}
            c = cat_of(t)
            if not c: return
            p = [n.strip(), c, round(lat, 5), round(lon, 5), addr_of(t)]
            cu = (t.get("cuisine") or "").lower().split(";")[0].strip()
            if cu and c in ("resto", "fastfood"): p.append(cu)          # pizza, sushi, burger… (recherche « pizza près de moi »)
            places.append(p)
        def node(self, n):
            if n.tags and n.location.valid(): self._add(n.tags, n.location.lon, n.location.lat)
        def way(self, w):
            if not w.tags or not w.nodes or "name" not in w.tags: return
            try:
                ls = [nd.location for nd in w.nodes if nd.location.valid()]
                if ls: self._add(w.tags, sum(l.lon for l in ls) / len(ls), sum(l.lat for l in ls) / len(ls))
            except Exception: pass
    H().apply_file(PBF, locations=True)
    # doublons (le même lieu en point et en contour, ou saisi deux fois) : même nom, même catégorie, à moins de ~60 m
    seen = {}; keep = []
    for p in places:
        k = (norm(p[0]), p[1], round(p[2] / .0006), round(p[3] / .0009))
        if k in seen:
            q = seen[k]
            if not q[4] and p[4]: q[4] = p[4]
            continue
        seen[k] = p; keep.append(p)
    places = keep
    print(f"{len(places)} lieux ({time.time()-t0:.0f} s)")
    # découpage : un fichier par début de mot ; trop gros → on rallonge le début
    def size(L): return len(json.dumps(L, ensure_ascii=False, separators=(",", ":")).encode())
    files = {}
    def split(prefix, items, n):
        if size(items) <= MAXF or n >= 5: files[prefix] = items; return
        sub = defaultdict(list)
        for w, p in items: sub[w[:n + 1] if len(w) > n else w].append((w, p))
        for k, v in sub.items(): split(k, v, n + 1)
    by = defaultdict(list)
    for p in places:
        for w in set(toks(p[0])): by[w[:2]].append((w, p))
    for k, items in by.items(): split(k, items, 2)
    os.makedirs(f"{OUT}/p", exist_ok=True)
    tot = 0; sz = {}
    for k, items in files.items():
        uniq = []; ids = set()
        for w, p in items:
            if id(p) in ids: continue
            ids.add(id(p)); uniq.append(p)
        s = json.dumps([p[:5] for p in uniq], ensure_ascii=False, separators=(",", ":")); tot += len(s.encode()); sz[k] = len(s.encode())
        open(f"{OUT}/p/{k}.json", "w", encoding="utf-8").write(s)
    # recherche par catégorie (« boulangerie », « pizza » près d'un point) : un fichier par catégorie et par carré de ~2,8 × 2,8 km
    #   c/<catégorie>/<x>-<y>.json, x = (lon - 1.44) / 0.0375, y = (lat - 48.12) / 0.025 (arrondis vers le bas)
    cat = defaultdict(list)
    for p in places: cat[(p[1], int((p[3] - IDF[0]) / TX), int((p[2] - IDF[1]) / TY))].append(p)
    ctot = 0; cbig = []
    for (c, x, y), L in cat.items():
        os.makedirs(f"{OUT}/c/{c}", exist_ok=True)
        s = json.dumps(L, ensure_ascii=False, separators=(",", ":")); ctot += len(s.encode()); cbig.append((len(s.encode()), f"{c}/{x}-{y}"))
        open(f"{OUT}/c/{c}/{x}-{y}.json", "w", encoding="utf-8").write(s)
    cbig = sorted(cbig, reverse=True)[:3]
    print(f"catégories : {len(cat)} fichiers, {ctot/1e6:.1f} Mo ; plus gros : " + ", ".join(f"{k} {s/1e3:.0f} Ko" for s, k in cbig))
    # "s" : taille de chaque fichier en Ko, pour que l'appli charge le mot le moins lourd (« école jules ferry » → « jules »)
    idx = {"v": time.strftime("%Y-%m-%d"), "n": len(places), "k": sorted(files), "s": [-(-sz[k] // 1000) for k in sorted(files)], "t": [TX, TY]}
    json.dump(idx, open(f"{OUT}/index.json", "w"), separators=(",", ":"))
    open(f"{OUT}/index.html", "w", encoding="utf-8").write(
        "<!doctype html><meta charset=utf-8><title>Lieux d'Île-de-France</title>"
        f"<p>{len(places)} lieux d'Île-de-France pour la recherche de Parisien Pressé, mis à jour le {idx['v']}.</p>"
        "<p>Données © les contributeurs d'<a href=https://www.openstreetmap.org/copyright>OpenStreetMap</a>, "
        "disponibles sous licence <a href=https://opendatacommons.org/licenses/odbl/>ODbL</a>. Cette base dérivée est publiée sous la même licence.</p>")
    big = sorted(((size(v), k) for k, v in files.items()), reverse=True)[:5]
    print(f"{len(files)} fichiers, {tot/1e6:.1f} Mo ; plus gros : " + ", ".join(f"{k} {s/1e3:.0f} Ko" for s, k in big))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(f"### Lieux publiés\n{len(places)} lieux · {len(files)} fichiers · {tot/1e6:.1f} Mo · plus gros : "
                                                           + ", ".join(f"« {k} » {s/1e3:.0f} Ko" for s, k in big) + "\n"
                                                           + f"\nCatégories : {len(cat)} fichiers · {ctot/1e6:.1f} Mo · plus gros : " + ", ".join(f"{k} {s/1e3:.0f} Ko" for s, k in cbig) + "\n")

if __name__ == "__main__":
    main()
