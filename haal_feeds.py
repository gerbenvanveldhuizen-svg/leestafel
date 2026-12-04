"""Haalt de bronnen voor De Leestafel op en schrijft per bron een JSON-document.

Gebruik:  python haal_feeds.py
Uitvoer:  map `uit/` naast dit script, met feeds_<bron>.json per bron en status.json.
Alleen standaardbibliotheek plus curl (staat standaard op Windows 11).
Nieuwsbrieven komen uit de RSS-feeds van Substack, inclusief volledige tekst.
"""
import os, json, re, html, hashlib, urllib.request, urllib.parse, gzip, io, datetime, email.utils, subprocess, time
import xml.etree.ElementTree as ET
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128 Safari/537.36"
HIER = Path(__file__).resolve().parent
UIT = Path(os.environ.get("LEESTAFEL_UIT", HIER / "uit"))

# (bron-id, bronnaam, url, rubriek, max items)
FEEDS = [
    ("rd",  "Reformatorisch Dagblad", "https://www.rd.nl/rss-feed?slug=laatste-nieuws",   "Laatste nieuws", 25),
    ("rd",  "Reformatorisch Dagblad", "https://www.rd.nl/rss-feed?slug=kerk-and-religie", "Kerk & religie", 10),
    ("rd",  "Reformatorisch Dagblad", "https://www.rd.nl/rss-feed?slug=meditatie",        "Meditatie", 3),
    ("nos", "NOS",                    "https://feeds.nos.nl/nosnieuwsalgemeen",           "NOS", 25),
    ("nd",  "Nederlands Dagblad",     "https://www.nd.nl/rss",                            "Nederlands Dagblad", 20),
    ("nu",  "NU.nl",                  "https://www.nu.nl/rss/Algemeen",                   "Algemeen", 15),
    ("nu",  "NU.nl",                  "https://www.nu.nl/rss/Economie",                   "Economie", 8),
    ("dagaandag", "Dag aan Dag",      "https://dagaandag.com/rss",                        "Dag aan Dag", 20),
    ("nieuwsbrieven", "Cowork Operator", "https://www.coworkoperator.com/feed",          "Substack", 8),
    ("nieuwsbrieven", "Redeeming Productivity", "https://redeemingproductivity.com/feed/", "Nieuwsbrief", 6),
    ("nieuwsbrieven", "Ernst-Jan Pfauth", "https://lettership.pfauth.com/feed",          "Nieuwsbrief", 4),
    ("aireport", "AI Report",         "https://www.aireport.nl/feed",                     "AI Report", 20),
    # Vakbladen: dezelfde bronnen als de oude weekbrief. Alleen wat door de vakfilter komt (zie VAK_THEMAS).
    ("vak", "AGF.nl",             "https://www.agf.nl/rss.xml",           "AGF.nl", 80),
    ("vak", "GroentenNieuws",     "https://www.groentennieuws.nl/rss.xml", "GroentenNieuws", 80),
    ("vak", "Biojournaal",        "https://www.biojournaal.nl/rss.xml",   "Biojournaal", 80),
    ("vak", "HortiDaily",         "https://www.hortidaily.com/rss.xml",   "HortiDaily", 80),
    ("vak", "Nieuwe Oogst",       "https://www.nieuweoogst.nu/sector/akker-en-tuinbouw/fruitteelt/feed.xml", "Nieuwe Oogst", 40),
    ("vak", "Nieuwe Oogst",       "https://www.nieuweoogst.nu/index.xml", "Nieuwe Oogst", 40),
    ("vak", "De Fruitteeltkrant", "https://www.defruitteeltkrant.nl/feed/", "De Fruitteeltkrant", 20),
]
BRONNAMEN = {"rd": "Reformatorisch Dagblad", "nos": "NOS", "nd": "Nederlands Dagblad", "bnr": "BNR Nieuwsradio", "nu": "NU.nl",
             "dagaandag": "Dag aan Dag", "aireport": "AI Report", "nieuwsbrieven": "Nieuwsbrieven", "vak": "Vakbladen"}  # dagaandag.com, reformatorisch platform


def fetch(url: str, wachttijden=(0, 5, 20, 60)) -> bytes:
    """Via curl (BNR weigert Pythons urllib). Feeds krijgen vier pogingen, losse artikelen twee."""
    laatste = None
    for poging, wacht in enumerate(wachttijden):
        if wacht:
            time.sleep(wacht)
        try:
            r = subprocess.run(["curl", "-s", "-L", "--compressed", "--max-time", "25", "-A", UA,
                                "-H", "Accept: */*", "-H", "Accept-Language: nl-NL,nl;q=0.9",
                                "-H", "Cache-Control: no-cache", "-w", "\n%{http_code}", url],
                               capture_output=True, check=True,
                               creationflags=0x08000000 if os.name == "nt" else 0)  # geen vensters op Windows
            data, _, code = r.stdout.rpartition(b"\n")
            if not code.isdigit() or int(code) >= 400:
                raise RuntimeError(f"HTTP {code.decode(errors='ignore')}")
            break
        except Exception as e:
            laatste = e
    else:
        raise RuntimeError(f"ophalen mislukt na {len(wachttijden)} pogingen ({laatste}): {url}") from laatste
    if data[:2] == bytes([31, 139]):  # gzip-magic
        data = gzip.GzipFile(fileobj=io.BytesIO(data)).read()
    return data



def strip_html(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def parse_date(s: str) -> str:
    if not s:
        return ""
    try:
        dt = email.utils.parsedate_to_datetime(s)
    except Exception:
        try:
            dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def text(el, *names):
    for n in names:
        found = el.find(n)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return ""


NS = {"media": "http://search.yahoo.com/mrss/", "itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"}
ITUNES_SUMMARY = "{http://www.itunes.com/dtds/podcast-1.0.dtd}summary"
DC_DATE = "{http://purl.org/dc/elements/1.1/}date"
CONTENT_ENCODED = "{http://purl.org/rss/1.0/modules/content/}encoded"

RUIS = re.compile(r"^(?:(?:AFP|ANP|Reuters)\s+)?NOS (?:Nieuws|Sport)\s*•|Zie meer zoekresultaten|^beeld:|^Foto:|Wilt u via de|Lees ook:|^Lees meer", re.I)


def _paras_uit_html(h, min_len=30):
    h = re.sub(r"<(script|style|noscript|svg|nav|header|footer|aside|form)[^>]*>.*?</\1>", " ", h, flags=re.S | re.I)
    m = re.search(r"<article[^>]*>(.*?)</article>", h, re.S | re.I)
    body = m.group(1) if m else h
    out = []
    for p in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S | re.I):
        t = strip_html(p)
        if len(t) >= min_len and not RUIS.search(t):
            out.append(t)
    return out


def rubriek_aireport(link):
    for deel, naam in (("/podcast", "Podcast"), ("/masterclass", "Masterclass"), ("/nieuwsbrief", "Nieuwsbrief")):
        if deel in link:
            return naam
    return "Artikel"


def parse_feed(bron, naam, url, rubriek, maxn):
    root = ET.fromstring(fetch(url))
    items = []
    for it in root.iter("item"):
        link = text(it, "link")
        title = strip_html(text(it, "title"))
        desc = strip_html(text(it, "description", ITUNES_SUMMARY))
        pub = parse_date(text(it, "pubDate", DC_DATE))
        img = ""
        m = it.find("media:content", NS)
        if m is None:
            m = it.find("media:thumbnail", NS)
        if m is not None:
            img = m.get("url", "")
        else:
            enc = it.find("enclosure")
            if enc is not None and (enc.get("type") or "").startswith("image"):
                img = enc.get("url", "")
        if not title or not link:
            continue
        cat = strip_html(text(it, "category"))
        body = []
        encoded = text(it, CONTENT_ENCODED)
        if encoded and bron == "nieuwsbrieven":
            body = _paras_uit_html("<article>" + encoded + "</article>", min_len=2)[:200]
        items.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:16], "source": bron, "sourceName": naam,
            "section": rubriek_aireport(link) if bron == "aireport" else (cat if (cat and rubriek == naam) else ("" if rubriek == naam else rubriek)), "title": title, "summary": desc[:400], "url": link, "image": img,
            "published": pub,
            **({"body": body, "bodyStatus": "full"} if body else {}),
        })
        if len(items) >= maxn:
            break
    return items



# ---------- Vakbladen (vervangt de vakkant van de oude weekbrief) ----------
# Zelfde selectie als de weekbrief: wat Gerben raakt in oogstbescherming (hagelnet, overkapping, folie, tunnels),
# weer en schade, fruitmarkt en afzet, regels en subsidies, nieuwe landen en markten. Gewoon groente-,
# glas- en veehouderijnieuws valt af. Elk thema geeft punten; vanaf VAK_DREMPEL komt een bericht erin.
# Het thema met de meeste punten wordt de rubriek in de app.
VAK_THEMAS = [
    ("Bescherming en folie", 4, r"hagelnet|hagel ?net|\bnetten\b|insectengaas|insectennet|vlaknet|regenkap|overkap|\btunnels?\b|tunnelteelt|"
                                r"\bfolie|foliekas|plastic overkapping|afdekking|schaduwnet|windscherm|windbreek|agrivolta|zonnepanelen boven|"
                                r"anti-?hail|hail ?net|netting|rain ?cover|polytunnel|high tunnel|plastic cover|crop protection net|shade net|greenhouse film"),
    ("Weer en schade",       2, r"\bhagel|\bstorm|nachtvorst|\bvorst|hittestress|\bhitte|droogte|wateroverlast|noodweer|extreem weer|weersextre|"
                                r"klimaatverander|\bschade\b|oogstschade|\bhail\b|\bfrost\b|heatwave|drought|extreme weather|weather damage"),
    ("Nieuwe markten",       2, r"importverbod|exportverbod|markttoegang|nieuwe markt|exportmarkt|handelsakkoord|mercosur|"
                                r"interpoma|fruit logistica|macfrut|fruit attraction|\btsw\b|asia fruit logistica|"
                                r"market access|import ban|new market"),
    ("Regels en subsidie",   2, r"subsidie|regeling|gewasbescherming|regelgeving|\bwetgeving|\bwet\b|omnibus|\bglb\b|convenant|europees parlement|"
                                r"terbeschikkingstelling|uitzendbureau|seizoenarbeid|arbeidsmigrant|subsidy|regulation"),
    ("Fruitmarkt",           1, r"oogstraming|prijzen|\bprijs|afzet|\bexport|\bimport|oogst|verkoopseizoen|bewaring|"
                                r"\bprices?\b|harvest|forecast"),
]
VAK_FRUIT = (r"\bappel|\bperen\b|\bpeer\b|\bkers(?:en|teelt|\b)|\bpruim|aardbei|framboz|framboos|\bbessen|blauwe bes|\bdruif|\bdruiven|\bkiwi|"
             r"fruitteel|fruitteler|boomgaard|hardfruit|zacht fruit|kleinfruit|steenfruit|\bfruit\b|"
             r"\bapples?\b|\bpears?\b|cherr|berr|orchard|\bgrapes?\b|\bfruit growers?\b")
VAK_NIET = (r"\buien\b|\bui\b|aardappel|\bmelk|varken|pluimvee|\bkippen|\beieren|eiermarkt|\brund|\bkalveren|\bmais\b|"
            r"tomat|paprika|komkommer|\bsla\b|bloemkool|spruit|\bprei|champignon|cannabis|\bbloemen|potplant|sierteelt|"
            r"benoemd|treedt .* in dienst|nieuwe directeur|wordt .* manager|vacature|kerstpakket")
VAK_DREMPEL = 4
VAK_DAGEN = 8          # zo lang blijft een vakbericht in de app staan
VAK_ARCHIEF = UIT / "vak_archief.json"
VAK_EXTRA = HIER / "vak_extra.txt"   # losse artikel-URL's die er met de hand bij moeten (één per regel)


def vak_score(item):
    t = (item.get("title", "") + " " + item.get("summary", "")).lower()
    punten, beste, besteNaam = 0, 0, ""
    for naam, gewicht, patroon in VAK_THEMAS:
        n = len(set(m.group(0) for m in re.finditer(patroon, t)))
        if n:
            p = gewicht * min(n, 2)
            punten += p
            if p > beste:
                beste, besteNaam = p, naam
    fruit = bool(re.search(VAK_FRUIT, t))
    if fruit:
        punten += 2
    if re.search(VAK_NIET, t) and not re.search(VAK_THEMAS[0][2], t):
        punten -= 3
    if not fruit and besteNaam in ("Fruitmarkt", "Weer en schade"):
        punten -= 2          # weer of prijzen zonder fruit is groente- of akkerbouwnieuws
    return punten, besteNaam or "Fruitmarkt"


def _titel_sleutel(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()[:80]


def artikel_datum(h):
    m = (re.search(r'<time[^>]*datetime="([^"]+)"[^>]*itemprop="datePublished"', h)
         or re.search(r'itemprop="datePublished"[^>]*datetime="([^"]+)"', h)
         or re.search(r'property="article:published_time"\s+content="([^"]+)"', h)
         or re.search(r'"datePublished"\s*:\s*"([^"]+)"', h))
    if not m:
        return ""
    s = m.group(1).strip()
    s = re.sub(r"\.\d+", "", s)                    # .0000000 weg
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return ""
    if dt.tzinfo is None:                          # AGF-sites geven Nederlandse tijd zonder zone
        dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=1)))
    return dt.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def vak_extra_items(bekend):
    """Artikelen uit vak_extra.txt: titel, intro en datum van de pagina zelf. Bekende URL's slaat hij over."""
    if not VAK_EXTRA.exists():
        return []
    uit = []
    for regel in VAK_EXTRA.read_text(encoding="utf-8").splitlines():
        url = regel.split("#")[0].strip()
        if not url.startswith("http") or hashlib.sha1(url.encode()).hexdigest()[:16] in bekend:
            continue
        try:
            h = fetch(url, (0, 4)).decode("utf-8", "ignore")
        except Exception:
            continue
        time.sleep(0.5)
        tm = re.search(r'property="og:title"\s+content="([^"]+)"', h) or re.search(r"<h1[^>]*>(.*?)</h1>", h, re.S)
        dm = re.search(r'property="og:description"\s+content="([^"]+)"', h)
        im = re.search(r'property="og:image"\s+content="([^"]+)"', h)
        if not tm:
            continue
        host = re.sub(r"^www\.", "", urllib.parse.urlparse(url).netloc)
        naam = {"agf.nl": "AGF.nl", "groentennieuws.nl": "GroentenNieuws", "biojournaal.nl": "Biojournaal",
                "hortidaily.com": "HortiDaily", "nieuweoogst.nl": "Nieuwe Oogst", "defruitteeltkrant.nl": "De Fruitteeltkrant"}.get(host, host)
        item = {"id": hashlib.sha1(url.encode()).hexdigest()[:16], "source": "vak", "sourceName": naam,
                "title": strip_html(tm.group(1)), "summary": strip_html(dm.group(1) if dm else "")[:400], "url": url,
                "image": im.group(1) if im else "", "published": artikel_datum(h)}
        if item["published"]:      # zonder datum valt hij toch meteen buiten de week
            uit.append(item)
    return uit


def vak_bijwerken(nieuwe):
    """Filtert de vakberichten en voegt ze samen met wat al eerder binnenkwam (feeds tonen maar een dag of twee)."""
    archief = {}
    if VAK_ARCHIEF.exists():
        try:
            archief = json.loads(VAK_ARCHIEF.read_text(encoding="utf-8"))
        except Exception:
            archief = {}
    gezien = {_titel_sleutel(i["title"]) for i in archief.values()}
    for item in list(nieuwe.values()) + vak_extra_items(archief):
        if item["id"] in archief:
            continue
        punten, thema = vak_score(item)
        extra = item["id"] not in nieuwe          # met de hand toegevoegd: altijd mee
        if punten < VAK_DREMPEL and not extra:
            continue
        sleutel = _titel_sleutel(item["title"])
        if sleutel in gezien:          # AGF.nl en GroentenNieuws plaatsen hetzelfde stuk soms allebei
            continue
        gezien.add(sleutel)
        item["section"] = thema
        item["vakScore"] = punten
        item.setdefault("firstSeen", datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        archief[item["id"]] = item
    grens = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=VAK_DAGEN)).isoformat(timespec="seconds")
    archief = {k: v for k, v in archief.items() if (v.get("published") or v.get("firstSeen", "")) >= grens}
    return archief


def vak_opslaan(archief):
    VAK_ARCHIEF.write_text(json.dumps(archief, ensure_ascii=False), encoding="utf-8")


# ---------- Volledige artikeltekst ----------
CACHE = UIT / "tekst_cache.json"
MAX_NIEUW_PER_RUN = 90
MAX_TEKST = 12000




def _bnr_elementen(ce):
    out = []
    for el in ce or []:
        if not isinstance(el, dict):
            continue
        soort = str(el.get("@c", ""))
        if soort.endswith("Paragraph") or soort.endswith("Heading"):
            t = strip_html(" ".join(str(i.get("value", "")) for i in el.get("items", []) if isinstance(i, dict)))
            if t:
                out.append(t)
    return out


def _bnr(h):
    """BNR: oude paginavorm (__NEXT_DATA__) of nieuwe (Next.js-stroom met self.__next_f)."""
    out = []
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', h, re.S)
    if m:
        art = json.loads(m.group(1)).get("props", {}).get("pageProps", {}).get("article", {}) or {}
        intro = strip_html(art.get("intro") or "")
        ce = art.get("contentElements")
        if isinstance(ce, str):
            try:
                ce = json.loads(ce)
            except Exception:
                ce = []
        out = ([intro] if intro else []) + _bnr_elementen(ce)
    else:
        delen = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', h, re.S)
        rsc = ""
        for d in delen:
            try:
                rsc += json.loads('"' + d + '"')
            except Exception:
                pass
        mi = re.search(r'"contentElements":"\$([0-9a-f]+)"[^{}]*?"intro":"((?:[^"\\]|\\.)*)"', rsc)
        ref = re.search(r'"contentElements":"\$([0-9a-f]+)"', rsc)
        if mi:
            try:
                out.append(strip_html(json.loads('"' + mi.group(2) + '"')))
            except Exception:
                pass
        if ref:
            j = rsc.find("\n" + ref.group(1) + ":")
            if j >= 0:
                k = rsc.find("[", j)
                try:
                    ce, _ = json.JSONDecoder().raw_decode(rsc, k)
                    out += _bnr_elementen(ce)
                except Exception:
                    pass
    out = [x for x in out if x]
    return (out, "full") if len(out) >= 2 else (_paras_uit_html(h), "full")


def artikel_tekst(bron, url):
    """Geeft (alinea's, status). status: full | partial | none."""
    if bron == "nu":
        return [], "none", ""      # DPG-privacygate, geen tekst zonder browser
    h = fetch(url, (0, 4)).decode("utf-8", "ignore")
    time.sleep(0.5)  # rustig tempo richting de nieuwssites
    if bron == "vak":
        paras = _paras_uit_html(h)
        return _kap(paras), ("full" if len(paras) >= 4 else "partial") if paras else "none", artikel_datum(h)
    if bron == "bnr":
        paras, status = _bnr(h)
    else:
        paras = _paras_uit_html(h)
        status = "partial" if bron == "rd" else ("full" if len(paras) >= 4 else "partial")
    if not paras:
        return [], "none", ""
    return _kap(paras), status, ""


def _kap(paras):
    tekst, uit = 0, []
    for p in paras:
        if tekst + len(p) > MAX_TEKST:
            break
        uit.append(p); tekst += len(p)
    return uit


def vul_teksten(per_bron):
    cache = {}
    if CACHE.exists():
        try:
            cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    nu_ts = time.time()
    cache = {k: v for k, v in cache.items() if nu_ts - v.get("ts", 0) < 4 * 86400}
    nieuw = 0
    # Eerst de bronnen met volledige tekst, dan het RD (alleen openbaar deel).
    volgorde = sorted(per_bron.items(), key=lambda kv: {"nos": 0, "bnr": 0, "nieuwsbrieven": 1, "dagaandag": 1, "aireport": 1, "vak": 1, "nd": 2, "rd": 3}.get(kv[0], 3))
    for bron, d in volgorde:
        for item in d.values():
            if item.get("body"):
                continue
            c = cache.get(item["id"])
            if c is None and nieuw < MAX_NIEUW_PER_RUN and bron != "nu":
                try:
                    body, status, datum = artikel_tekst(bron, item["url"])
                except Exception:
                    body, status, datum = [], "none", ""
                c = {"body": body, "bodyStatus": status, "ts": nu_ts, **({"datum": datum} if datum else {})}
                if body or bron == "nu":
                    cache[item["id"]] = c   # mislukte ophaalpoging niet onthouden, volgende keer opnieuw
                nieuw += 1
            if c:
                item["body"] = c["body"]; item["bodyStatus"] = c["bodyStatus"]
                if c.get("datum"):
                    item["published"] = c["datum"]   # AGF-sites zetten in de feed bij elk bericht dezelfde tijd
            else:
                item["body"] = []; item["bodyStatus"] = "none"
    CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return nieuw


def main():
    UIT.mkdir(exist_ok=True)
    nu = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    per_bron, fouten = {}, []
    for bron, naam, url, rubriek, maxn in FEEDS:
        try:
            for item in parse_feed(bron, naam, url, rubriek, maxn):
                per_bron.setdefault(bron, {})
                per_bron[bron].setdefault(item["id"], item)
        except Exception as e:
            fouten.append({"bron": bron, "url": url, "fout": str(e)[:200]})

    vak = vak_bijwerken(per_bron.get("vak", {}))
    if vak:
        per_bron["vak"] = vak
    nieuw = vul_teksten(per_bron)
    if vak:
        vak_opslaan(per_bron["vak"])
    telling = {}
    for bron, d in per_bron.items():
        items = list(d.values())
        items.sort(key=lambda x: x["published"], reverse=True)
        doc = {"source": bron, "sourceName": BRONNAMEN.get(bron, bron), "updatedAt": nu, "items": items}
        (UIT / f"feeds_{bron}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        telling[bron] = len(items)
    (UIT / "status.json").write_text(json.dumps({"updatedAt": nu, "counts": telling, "errors": fouten},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    print("klaar", nu, telling, "| teksten opgehaald:", nieuw)
    for f in fouten:
        print("FOUT", f["bron"], f["fout"])


if __name__ == "__main__":
    main()
