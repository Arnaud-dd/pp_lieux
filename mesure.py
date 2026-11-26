# Parisien Pressé — mesure des bases de lieux (restos, commerces…) pour la recherche « par nom »
# Lancé par GitHub Actions (workflow « Mesure lieux »). Rien n'est publié : on mesure seulement
# la taille, le nombre de lieux et la qualité, pour choisir la source et le périmètre.
#   Sources : Overture Maps (lieux) et OpenStreetMap (extrait Île-de-France de Geofabrik).
#   Sortie : rapport.md (aussi affiché dans le résumé du workflow) + echantillons.json
import json, gzip, math, os, re, subprocess, sys, time, unicodedata
from collections import Counter, defaultdict

IDF = (1.44, 48.12, 3.56, 49.24)            # Île-de-France (lon min, lat min, lon max, lat max)
PARIS_PC = (2.15, 48.75, 2.55, 48.95)       # Paris + petite couronne (à peu près)
PARIS = (2.224, 48.815, 2.47, 48.902)
P11 = (2.363, 48.850, 2.398, 48.871)        # 11e arrondissement (à peu près)
TESTS = ["big mamma", "monoprix", "franprix", "carrefour city", "pharmacie", "boulangerie", "le perchoir", "bataclan", "cirque d'hiver",
         "picard", "decathlon", "fnac", "ikea", "mcdonald", "starbucks", "basic-fit", "la poste", "piscine", "cinema", "musee"]

def fr(n): return f"{n:,}".replace(",", "\u202f")
def inb(b, lon, lat): return b[0] <= lon <= b[2] and b[1] <= lat <= b[3]
def norm(s):
    s = unicodedata.normalize("NFD", s.lower()); s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

# catégories regroupées comme dans l'appli (utile pour filtrer)
GROUPES = [("resto", r"restaurant|food|pizza|sushi|burger|bistro|brasserie|kebab|fast_food|creperie"),
           ("cafe_bar", r"cafe|coffee|bar|pub|wine|beer|cocktail|biergarten|nightclub|night_club"),
           ("courses", r"supermarket|grocery|convenience|bakery|boulangerie|butcher|greengrocer|market|deli|cheese|wine_shop|alcohol|confectionery|pastry"),
           ("sante", r"pharmacy|doctor|dentist|hospital|clinic|medical|health|optician|physiotherap"),
           ("culture", r"museum|cinema|theatre|theater|gallery|library|concert|music_venue|arts_centre|attraction|monument|landmark"),
           ("sport", r"gym|fitness|sport|swimming|stadium|pitch|climbing|yoga|dance"),
           ("shopping", r"shop|store|clothes|clothing|shoe|book|electronics|furniture|hardware|department|mall|florist|jewel|cosmetic|beauty|hairdresser|toy|gift|bicycle"),
           ("services", r"bank|atm|post|laundry|police|town_hall|townhall|government|school|university|college|kindergarten|place_of_worship|church|mosque|synagogue|hotel|hostel|car_rental|fuel|charging|parking")]
def groupe(cat):
    c = (cat or "").lower()
    for g, rx in GROUPES:
        if re.search(rx, c): return g
    return "autre"

def shards(rows, b):
    """découpe comme sur GitHub Pages : un fichier par début de mot (2 lettres), chaque lieu = [nom, catégorie, lat, lon]"""
    by = defaultdict(list); n = 0
    for name, cat, lon, lat in rows:
        if not inb(b, lon, lat): continue
        n += 1; rec = [name, groupe(cat), round(lat, 5), round(lon, 5)]
        for k in {w[:2] for w in norm(name).split() if len(w) >= 2}: by[k].append(rec)
    sizes = {k: len(json.dumps(v, ensure_ascii=False, separators=(",", ":")).encode()) for k, v in by.items()}
    gz = {k: len(gzip.compress(json.dumps(by[k], ensure_ascii=False, separators=(",", ":")).encode())) for k in sorted(sizes, key=sizes.get, reverse=True)[:5]}
    tot = sum(sizes.values()); big = sorted(sizes.items(), key=lambda x: -x[1])[:5]
    return n, len(sizes), tot, big, gz

def report_source(nom, rows, out, ech):
    out.append(f"\n## {nom}\n")
    if not rows: out.append("Aucune donnée (échec du téléchargement, voir le journal).\n"); return
    for lab, b in [("Île-de-France", IDF), ("Paris + petite couronne", PARIS_PC), ("Paris", PARIS), ("11e", P11)]:
        n, nf, tot, big, gz = shards(rows, b)
        out.append(f"- **{lab}** : {fr(n)} lieux nommés · {nf} fichiers · {tot/1e6:.1f} Mo au total (non compressé) · plus gros : "
                   + ", ".join(f"« {k} » {v/1e3:.0f} Ko ({gz.get(k,0)/1e3:.0f} Ko compressé)" for k, v in big[:3]) + "\n")
    g = Counter(groupe(c) for _, c, lon, lat in rows if inb(PARIS_PC, lon, lat))
    out.append("\nRépartition (Paris + petite couronne) : " + " · ".join(f"{k} {fr(v)}" for k, v in g.most_common()) + "\n")
    names = [(norm(n), n, c, lon, lat) for n, c, lon, lat in rows if inb(PARIS_PC, lon, lat)]
    out.append("\nNoms connus trouvés (Paris + petite couronne) :\n")
    for t in TESTS:
        hits = [x for x in names if t in x[0]]
        out.append(f"- « {t} » : {len(hits)}" + (" — ex. " + " ; ".join(f"{h[1]} ({h[2]})" for h in hits[:3]) if hits else "") + "\n")
    p11 = [(n, c, round(lat, 5), round(lon, 5)) for n, c, lon, lat in rows if inb(P11, lon, lat)]
    ech[nom] = p11[:400]
    out.append(f"\nÉchantillon du 11e ({len(p11)} lieux ; 25 au hasard) :\n")
    step = max(1, len(p11) // 25)
    for n, c, lat, lon in p11[::step][:25]: out.append(f"- {n} — {c}\n")

def overture():
    t = time.time(); f = "overture_idf.parquet"
    try:
        subprocess.run(["overturemaps", "download", f"--bbox={IDF[0]},{IDF[1]},{IDF[2]},{IDF[3]}", "-f", "geoparquet", "--type=place", "-o", f], check=True, timeout=3000)
        import duckdb
        con = duckdb.connect()
        q = f"""SELECT names.primary AS n, categories.primary AS c, (bbox.xmin+bbox.xmax)/2 AS lon, (bbox.ymin+bbox.ymax)/2 AS lat, confidence AS conf
                FROM read_parquet('{f}') WHERE names.primary IS NOT NULL"""
        all_ = con.execute(q).fetchall()
        conf = Counter(("≥0,8" if (r[4] or 0) >= .8 else "0,5–0,8" if (r[4] or 0) >= .5 else "<0,5") for r in all_)
        rows = [(r[0], r[1], r[2], r[3]) for r in all_ if (r[4] or 0) >= .5]
        print(f"Overture : {len(all_)} lieux, {len(rows)} avec confiance ≥ 0,5, {time.time()-t:.0f} s, fichier {os.path.getsize(f)/1e6:.0f} Mo")
        return rows, conf
    except Exception as e:
        print("Overture : échec", e); return [], Counter()

def osm():
    import osmium
    t = time.time(); f = "idf.osm.pbf"
    try:
        subprocess.run(["curl", "-sSfL", "-o", f, "https://download.geofabrik.de/europe/france/ile-de-france-latest.osm.pbf"], check=True, timeout=1800)
        KEYS = ("amenity", "shop", "tourism", "leisure", "craft", "office", "healthcare", "sport")
        rows = []
        class H(osmium.SimpleHandler):
            def _add(self, tags, lon, lat):
                n = tags.get("name")
                if not n: return
                for k in KEYS:
                    v = tags.get(k)
                    if v and v not in ("yes", "parking_space", "bench", "waste_basket", "bicycle_parking", "vending_machine", "recycling", "toilets"):
                        rows.append((n, f"{k}={v}", lon, lat)); return
            def node(self, n):
                if n.tags and n.location.valid(): self._add(n.tags, n.location.lon, n.location.lat)
            def way(self, w):
                if not w.tags or not w.nodes: return
                try:
                    ls = [nd.location for nd in w.nodes if nd.location.valid()]
                    if ls: self._add(w.tags, sum(l.lon for l in ls) / len(ls), sum(l.lat for l in ls) / len(ls))
                except Exception: pass
        H().apply_file(f, locations=True)
        print(f"OSM : {len(rows)} lieux, {time.time()-t:.0f} s, fichier {os.path.getsize(f)/1e6:.0f} Mo")
        return rows
    except Exception as e:
        print("OSM : échec", e); return []

if __name__ == "__main__":
    out = ["# Mesure des bases de lieux (Île-de-France)\n",
           "Tailles = ce que GitHub Pages servirait : un petit fichier par début de mot (2 lettres), un lieu = [nom, catégorie, lat, lon]. "
           "Le téléphone ne télécharge que le fichier des lettres tapées.\n"]
    ech = {}
    rows, conf = overture()
    report_source("Overture Maps (confiance ≥ 0,5)", rows, out, ech)
    if conf: out.append("\nConfiance Overture (tous les lieux) : " + " · ".join(f"{k} {fr(v)}" for k, v in conf.most_common()) + "\n")
    report_source("OpenStreetMap", osm(), out, ech)
    txt = "".join(out); open("rapport.md", "w").write(txt)
    json.dump(ech, open("echantillons.json", "w"), ensure_ascii=False)
    if os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a").write(txt)
    print(txt)
