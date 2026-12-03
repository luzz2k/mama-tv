"""
Info-Kanal fuer Mamas Fernseher.

Sammelt lokale Meldungen (Zeitung, Polizei, Google News, Mastodon, YouTube)
fuer einen Ort und den Umkreis, laesst sie von Claude in einfacher Sprache
zusammenfassen und schreibt das Ergebnis nach docs/info.json.
Die TV-App liest genau diese Datei.

Laeuft per GitHub Actions alle paar Stunden. Lokal testen:
    pip install -r backend/requirements.txt
    set ANTHROPIC_API_KEY=...        (optional, sonst ohne KI)
    set YOUTUBE_API_KEY=...          (optional)
    python backend/info_kanal.py
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus
from zoneinfo import ZoneInfo

import feedparser
import requests

WURZEL = Path(__file__).resolve().parent.parent
EINSTELLUNGEN = WURZEL / "einstellungen.json"
AUSGABE = WURZEL / "docs" / "info.json"
ORTE_CACHE = WURZEL / "backend" / "orte_cache.json"

# Generischer Name, keine persoenlichen Daten (Nominatim/Overpass verlangen einen User-Agent).
HTTP = requests.Session()
HTTP.headers["User-Agent"] = "mama-tv-info-kanal/1.0 (private, non-commercial)"

JETZT = datetime.now(timezone.utc)
WOCHENTAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]


def log(text: str) -> None:
    print(text, flush=True)


def ohne_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def gekuerzt(text: str, laenge: int) -> str:
    return text if len(text) <= laenge else text[: laenge - 1].rsplit(" ", 1)[0] + "…"


# ---------------------------------------------------------------- Ort & Umgebung


def koordinaten(cfg: dict) -> tuple[float, float]:
    if cfg.get("breitengrad") and cfg.get("laengengrad"):
        return float(cfg["breitengrad"]), float(cfg["laengengrad"])
    suche = f"{cfg.get('plz', '')} {cfg['ort']}, Deutschland".strip()
    r = HTTP.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": suche, "format": "json", "limit": 1},
        timeout=30,
    )
    r.raise_for_status()
    treffer = r.json()
    if not treffer:
        raise SystemExit(f"Ort nicht gefunden: {suche}")
    return float(treffer[0]["lat"]), float(treffer[0]["lon"])


def orte_im_umkreis(cfg: dict, lat: float, lon: float) -> list[str]:
    """Staedte (25 km) und Doerfer (8 km) aus OpenStreetMap, zwischengespeichert."""
    schluessel = f"{lat:.3f},{lon:.3f},{cfg['umkreis_km']}"
    if ORTE_CACHE.exists():
        cache = json.loads(ORTE_CACHE.read_text(encoding="utf-8"))
        if cache.get("schluessel") == schluessel:
            return cache["orte"]

    radius = int(cfg["umkreis_km"]) * 1000
    abfrage = f"""
    [out:json][timeout:60];
    (
      node["place"~"^(city|town)$"](around:{radius},{lat},{lon});
      node["place"="village"](around:8000,{lat},{lon});
    );
    out tags;
    """
    try:
        r = HTTP.post("https://overpass-api.de/api/interpreter", data={"data": abfrage}, timeout=90)
        r.raise_for_status()
        elemente = r.json().get("elements", [])
    except requests.RequestException as fehler:
        log(f"Overpass nicht erreichbar ({fehler}), nur Hauptort wird gesucht.")
        return [cfg["ort"]]

    def einwohner(e: dict) -> int:
        try:
            return int(str(e["tags"].get("population", "0")).replace(".", ""))
        except ValueError:
            return 0

    elemente.sort(key=einwohner, reverse=True)
    orte: list[str] = [cfg["ort"]]
    for e in elemente:
        name = e.get("tags", {}).get("name")
        if name and name not in orte:
            orte.append(name)
    orte = orte[:30]
    ORTE_CACHE.write_text(
        json.dumps({"schluessel": schluessel, "orte": orte}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    return orte


# ---------------------------------------------------------------- Quellen


def datum_aus_feed(eintrag) -> datetime | None:
    for feld in ("published_parsed", "updated_parsed"):
        wert = eintrag.get(feld)
        if wert:
            return datetime.fromtimestamp(time.mktime(wert), tz=timezone.utc)
    return None


def lies_rss(url: str, quelle: str, art: str, grenze: datetime) -> list[dict]:
    try:
        r = HTTP.get(url, timeout=30)
        r.raise_for_status()
    except requests.RequestException as fehler:
        log(f"  ! {quelle}: {fehler}")
        return []
    feed = feedparser.parse(r.content)
    ergebnis = []
    for e in feed.entries[:40]:
        zeit = datum_aus_feed(e)
        if zeit and zeit < grenze:
            continue
        titel = ohne_html(e.get("title", ""))
        name = quelle
        # Google News haengt die Zeitung an den Titel an: "Titel - Zeitung"
        if (art == "google" or "news.google." in url) and " - " in titel:
            titel, name = titel.rsplit(" - ", 1)
        eintrag = {
            "art": art,
            "quelle": name,
            "titel": titel,
            "text": gekuerzt(ohne_html(e.get("summary", "")), 600),
            "link": e.get("link", ""),
            "zeit": zeit.isoformat() if zeit else None,
        }
        if e.get("yt_videoid"):
            eintrag["art"] = "video"
            eintrag["video_id"] = e["yt_videoid"]
            bilder = e.get("media_thumbnail") or []
            if bilder:
                eintrag["bild"] = bilder[0].get("url")
        ergebnis.append(eintrag)
    log(f"  {quelle}: {len(ergebnis)}")
    return ergebnis


def google_news(orte: list[str], tage: int, grenze: datetime) -> list[dict]:
    ergebnis = []
    for i in range(0, min(len(orte), 24), 6):
        gruppe = " OR ".join(f'"{o}"' for o in orte[i : i + 6])
        url = (
            "https://news.google.com/rss/search?q="
            + quote_plus(f"({gruppe}) when:{tage}d")
            + "&hl=de&gl=DE&ceid=DE:de"
        )
        ergebnis += lies_rss(url, "Google News", "google", grenze)
    return ergebnis


def mastodon(cfg: dict, grenze: datetime) -> list[dict]:
    ergebnis = []
    server = cfg.get("mastodon_server", "https://mastodon.social").rstrip("/")
    for tag in cfg.get("mastodon_hashtags", []):
        tag = tag.lstrip("#")
        try:
            r = HTTP.get(f"{server}/api/v1/timelines/tag/{quote_plus(tag)}", params={"limit": 30}, timeout=30)
            r.raise_for_status()
        except requests.RequestException as fehler:
            log(f"  ! Mastodon #{tag}: {fehler}")
            continue
        for post in r.json():
            zeit = datetime.fromisoformat(post["created_at"].replace("Z", "+00:00"))
            if zeit < grenze:
                continue
            text = ohne_html(post.get("content", ""))
            if len(text) < 40:
                continue
            ergebnis.append(
                {
                    "art": "social",
                    "quelle": f"Mastodon ({post['account'].get('display_name') or post['account']['acct']})",
                    "titel": gekuerzt(text, 90),
                    "text": gekuerzt(text, 600),
                    "link": post.get("url", ""),
                    "zeit": zeit.isoformat(),
                }
            )
    log(f"  Mastodon: {len(ergebnis)}")
    return ergebnis


def youtube_suche(orte: list[str], grenze: datetime) -> list[dict]:
    schluessel = os.environ.get("YOUTUBE_API_KEY")
    if not schluessel:
        log("  YouTube-Suche übersprungen (kein YOUTUBE_API_KEY).")
        return []
    ergebnis = []
    # Jede Suche kostet 100 von 10.000 Tagespunkten: hoechstens 3 Suchen pro Lauf.
    for i in range(0, min(len(orte), 12), 4):
        anfrage = "|".join(orte[i : i + 4])
        try:
            r = HTTP.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "type": "video",
                    "q": anfrage,
                    "publishedAfter": grenze.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "regionCode": "DE",
                    "relevanceLanguage": "de",
                    "order": "date",
                    "maxResults": 15,
                    "key": schluessel,
                },
                timeout=30,
            )
            r.raise_for_status()
        except requests.RequestException as fehler:
            log(f"  ! YouTube-Suche: {fehler}")
            continue
        for v in r.json().get("items", []):
            s = v["snippet"]
            ergebnis.append(
                {
                    "art": "video",
                    "quelle": f"YouTube ({ohne_html(s.get('channelTitle', ''))})",
                    "titel": ohne_html(s.get("title", "")),
                    "text": gekuerzt(ohne_html(s.get("description", "")), 600),
                    "link": f"https://www.youtube.com/watch?v={v['id']['videoId']}",
                    "zeit": s.get("publishedAt"),
                    "video_id": v["id"]["videoId"],
                    "bild": (s.get("thumbnails", {}).get("high") or {}).get("url"),
                }
            )
    log(f"  YouTube-Suche: {len(ergebnis)}")
    return ergebnis


def sammeln(cfg: dict, orte: list[str]) -> list[dict]:
    tage = int(cfg.get("max_alter_tage", 3))
    grenze = JETZT - timedelta(days=tage)
    roh: list[dict] = []
    for gruppe, art in (("zeitung_rss", "zeitung"), ("polizei_rss", "polizei"), ("weitere_rss", "sonstiges")):
        for f in cfg.get(gruppe, []):
            if f.get("url"):
                roh += lies_rss(f["url"], f.get("name") or art, art, grenze)
    roh += google_news(orte, tage, grenze)
    roh += mastodon(cfg, grenze)
    for k in cfg.get("youtube_kanaele", []):
        if k.get("kanal_id"):
            url = f"https://www.youtube.com/feeds/videos.xml?channel_id={k['kanal_id']}"
            roh += lies_rss(url, f"YouTube ({k.get('name') or k['kanal_id']})", "video", grenze)
    if cfg.get("youtube_suche", True):
        roh += youtube_suche(orte, grenze)

    # Doppelte (gleicher Link oder fast gleicher Titel) entfernen
    gesehen: set[str] = set()
    eindeutig = []
    for e in sorted(roh, key=lambda x: x.get("zeit") or "", reverse=True):
        kennung = re.sub(r"\W+", "", e["titel"].lower())[:60]
        if not e["titel"] or kennung in gesehen or e["link"] in gesehen:
            continue
        gesehen.update({kennung, e["link"]})
        eindeutig.append(e)
    for i, e in enumerate(eindeutig[:200], start=1):
        e["id"] = f"q{i}"
    return eindeutig[:200]


# ---------------------------------------------------------------- Zusammenfassen mit Claude

KATEGORIEN = ["Nachrichten", "Polizei & Feuerwehr", "Veranstaltungen", "Verkehr", "Vereine & Sport", "Wetter", "Video"]

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["ueberblick", "beitraege"],
    "properties": {
        "ueberblick": {"type": "string"},
        "beitraege": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["titel", "text", "kategorie", "ort", "wichtigkeit", "quellen_ids"],
                "properties": {
                    "titel": {"type": "string"},
                    "text": {"type": "string"},
                    "kategorie": {"type": "string", "enum": KATEGORIEN},
                    "ort": {"type": "string"},
                    "wichtigkeit": {"type": "integer", "enum": [1, 2, 3]},
                    "quellen_ids": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
    },
}

SYSTEM = """Du schreibst den lokalen Info-Kanal für den Fernseher einer 80-jährigen Frau.
Sie liest die Texte auf dem Bildschirm oder lässt sie sich vorlesen.

So schreibst du:
- Einfaches, warmes Deutsch. Kurze Sätze. Keine Fremdwörter, keine Abkürzungen, kein Englisch.
- Titel: höchstens 8 Wörter, sagt klar, worum es geht.
- Text: 2 bis 4 Sätze. Was ist passiert, wo, wann, was bedeutet es für jemanden aus der Gegend.
- Ruhig und sachlich. Keine reißerischen Wörter, keine grausamen Einzelheiten. Bei Unfällen oder
  Straftaten nur das Nötige, ohne Namen von Privatpersonen.
- Datumsangaben als Wochentag oder "gestern", "heute", nicht als Zahlenformat.

So wählst du aus:
- Nur Meldungen, die wirklich den Ort oder die Orte der Umgebung betreffen. Meldungen über
  gleichnamige Orte woanders, bundesweite Politik oder Werbung lässt du weg. Manche Quellen
  (Polizei, Zeitung) decken ein großes Gebiet ab: Prüfe bei jeder Meldung, ob der genannte Ort
  wirklich in der Umgebung liegt. Ortsnamen, die auch gewöhnliche Wörter sind (z. B. "Leer"),
  zählen nur, wenn wirklich der Ort gemeint ist.
- Doppelte Meldungen zu einem Thema fasst du zu einem Beitrag zusammen (alle quellen_ids angeben).
- Videos (art "video") bekommen die Kategorie "Video", wenn sie lokal sind. Fasse aus Titel und
  Beschreibung zusammen, was man im Video sieht. Je Beitrag höchstens eine Video-Quelle.
- Termine in der Zukunft (Feste, Märkte, Konzerte, Gottesdienste) sind besonders willkommen.
- wichtigkeit 3: betrifft viele direkt (Straßensperrung, Warnung, großes Ereignis);
  2: interessant; 1: Kleinigkeit.
- Sortiere die Beiträge nach Wichtigkeit, dann nach Aktualität.

ueberblick: 3 bis 5 Sätze, was heute in der Gegend wichtig ist, wie ein freundlicher Nachbar es
erzählen würde. Ohne Begrüßung."""


def mit_claude(cfg: dict, orte: list[str], quellen: list[dict]) -> dict | None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        log("Kein ANTHROPIC_API_KEY: kostenloser Modus (Ortsfilter, keine KI).")
        return None
    import anthropic

    ortszeit = JETZT.astimezone(ZoneInfo("Europe/Berlin"))
    eingabe = [
        {k: q.get(k) for k in ("id", "art", "quelle", "titel", "text", "zeit")} for q in quellen
    ]
    nachricht = (
        f"Heute ist {WOCHENTAGE[ortszeit.weekday()]}, {ortszeit.strftime('%d.%m.%Y, %H:%M')} Uhr "
        "(die Zeitstempel in den Quellen sind UTC).\n"
        f"Hauptort: {cfg['ort']}. Umkreis {cfg['umkreis_km']} km mit u. a.: {', '.join(orte[1:])}.\n"
        f"Wähle höchstens {cfg.get('max_beitraege', 25)} Beiträge.\n\n"
        f"Quellen:\n{json.dumps(eingabe, ensure_ascii=False)}"
    )
    client = anthropic.Anthropic()
    try:
        antwort = client.beta.messages.create(
            model=cfg.get("ki_modell", "claude-opus-5-5"),
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM,
            messages=[{"role": "user", "content": nachricht}],
        )
    except anthropic.APIStatusError as fehler:
        log(f"Claude-Fehler {fehler.status_code}: {fehler.message}")
        return None
    except anthropic.APIConnectionError:
        log("Claude nicht erreichbar.")
        return None

    if antwort.stop_reason in ("refusal", "max_tokens"):
        log(f"Claude hat nicht fertig geantwortet ({antwort.stop_reason}).")
        return None
    text = next((b.text for b in antwort.content if b.type == "text"), "")
    log(f"Claude: {antwort.usage.input_tokens} Eingabe-, {antwort.usage.output_tokens} Ausgabe-Token.")
    return json.loads(text)


# ---------------------------------------------------------------- Ausgabe


# ---------------------------------------------------------------- Ohne KI (kostenlos)

THEMEN = [
    ("Polizei & Feuerwehr", r"Polizei|Feuerwehr|Unfall|Brand|Einbruch|Diebstahl|Betrug|Betrüger|verletzt|Rettung|Promille|Flucht"),
    ("Verkehr", r"Straße|Sperrung|gesperrt|Baustelle|Umleitung|Verkehr|Bus|Bahn|Brücke|Radweg|Ampel"),
    ("Veranstaltungen", r"Konzert|markt|Fest|Feier|Ausstellung|Gottesdienst|Basar|Lesung|Theater|Veranstaltung|Advent|Nikolaus|Kino|Führung|Weihnacht|Sterne|Termin"),
    ("Vereine & Sport", r"Verein|Fußball|Kreisliga|Bezirksliga|Landesliga|Turnier|Sport|Handball|Schützen|Germania|Meisterschaft|Trainer|Blau-Weiß|Spieltag"),
    ("Wetter", r"Wetter|Sturm|Glätte|Schnee|Frost|Hochwasser|Gewitter|Regen"),
]
VORSPANN = re.compile(r"^(POL-[A-Z]+|FW-[A-Z]+|GA-Newsticker|OZ-Newsticker|Newsticker)\s*:\s*", re.I)


def thema(q: dict) -> str:
    if q["art"] == "video":
        return "Video"
    if q["art"] == "polizei":
        return "Polizei & Feuerwehr"
    text = f"{q['titel']} {q['text']}"
    for name, muster in THEMEN:
        if re.search(rf"\b(?:{muster})", text, re.I):
            return name
    return "Nachrichten"


def saubere_meldung(q: dict) -> tuple[str, str]:
    titel = VORSPANN.sub("", q["titel"]).strip()
    text = q["text"]
    # Tagesberichte der Polizei: "Pressemitteilung ... (ots) - ++ Unfall A ++ Einbruch B ++ ..."
    if titel.lower().startswith("pressemitteilung") and "++" in text:
        punkte = [p.strip(" .-") for p in text.split("++")]
        punkte = [p for p in punkte if len(p) > 5 and "(ots)" not in p]
        if punkte:
            titel = "Polizeibericht: " + punkte[0]
            text = ("Außerdem: " + ", ".join(punkte[1:6]) + ".") if len(punkte) > 1 else ""
    text = re.sub(r"^[^()]{0,60}\(ots\)\s*-\s*", "", text)  # "Papenburg (ots) - " am Anfang
    if q["quelle"] and text.endswith(q["quelle"]):
        text = text[: -len(q["quelle"])].strip()
    nur = lambda s: re.sub(r"\W+", "", s.lower())  # noqa: E731
    if nur(text).startswith(nur(q["titel"])[:40]) or nur(text) in nur(q["titel"]):
        text = ""  # Google News wiederholt nur die Schlagzeile
    if len(text) > 450:
        schnitt = text[:450]
        ende = max(schnitt.rfind(". "), schnitt.rfind("! "), schnitt.rfind("? "))
        text = schnitt[: ende + 1] if ende > 150 else gekuerzt(text, 450)
    if not text:
        text = f"Ausführlich steht es bei {q['quelle']}."
    return titel, text


def ohne_ki(quellen: list[dict], orte: list[str], cfg: dict) -> tuple[str, list[dict]]:
    """Nur Meldungen, in denen der Ort oder ein Nachbarort vorkommt (Gross-/Kleinschreibung zaehlt,
    damit das Wort "leer" nicht als Stadt Leer gilt)."""
    muster = [(o, re.compile(rf"(?<![\wÄÖÜäöüß]){re.escape(o)}(?![\wÄÖÜäöüß])")) for o in orte]
    liste = []
    schon_da: set[frozenset] = set()
    for q in quellen:
        inhalt = f"{q['titel']} {q['text']}"
        ort = next((o for o, m in muster if m.search(inhalt)), None)
        if not ort:
            continue
        # Gleiche Meldung aus zwei Zeitungen (Woerter in anderer Reihenfolge) nur einmal
        woerter = frozenset(w for w in re.findall(r"\w{4,}", q["titel"].lower()))
        if any(len(woerter & alt) >= 0.7 * max(1, min(len(woerter), len(alt))) for alt in schon_da):
            continue
        schon_da.add(woerter)
        titel, text = saubere_meldung(q)
        liste.append(
            {
                "titel": titel,
                "text": text,
                "kategorie": thema(q),
                "ort": ort,
                "wichtigkeit": 2,
                "quelle": q["quelle"],
                "zeit": q.get("zeit"),
                "video_id": q.get("video_id"),
                "bild": q.get("bild"),
            }
        )
        if len(liste) >= cfg.get("max_beitraege", 25):
            break

    if not liste:
        return "", []
    anzahl: dict[str, int] = {}
    for b in liste:
        anzahl[b["kategorie"]] = anzahl.get(b["kategorie"], 0) + 1
    wie = {
        "Polizei & Feuerwehr": "von Polizei und Feuerwehr", "Veranstaltungen": "über Veranstaltungen",
        "Verkehr": "zum Verkehr", "Vereine & Sport": "aus Vereinen und Sport", "Wetter": "zum Wetter",
        "Video": "als Video", "Nachrichten": "allgemeine Nachrichten",
    }
    teile = [f"{n} {wie.get(k, k)}" for k, n in sorted(anzahl.items(), key=lambda x: -x[1])]
    aufzaehlung = teile[0] if len(teile) == 1 else ", ".join(teile[:-1]) + " und " + teile[-1]
    haeufig: dict[str, int] = {}
    for b in liste:
        haeufig[b["ort"]] = haeufig.get(b["ort"], 0) + 1
    orte_oft = [o for o, _ in sorted(haeufig.items(), key=lambda x: -x[1])[:3]]
    ueberblick = (
        f"Es gibt {len(liste)} neue Meldungen aus {cfg['ort']} und Umgebung: {aufzaehlung}. "
        f"Am meisten wird berichtet aus {', '.join(orte_oft[:-1]) + ' und ' + orte_oft[-1] if len(orte_oft) > 1 else orte_oft[0]}. "
        "Mit den Pfeiltasten können Sie blättern."
    )
    return ueberblick, liste


def beitraege_bauen(ki: dict | None, quellen: list[dict], cfg: dict, orte: list[str]) -> tuple[str, list[dict]]:
    nach_id = {q["id"]: q for q in quellen}
    if ki is None:
        return ohne_ki(quellen, orte, cfg)

    liste = []
    for b in ki["beitraege"]:
        belege = [nach_id[i] for i in b["quellen_ids"] if i in nach_id]
        if not belege:
            continue
        video = next((q for q in belege if q.get("video_id")), None)
        zeiten = [q["zeit"] for q in belege if q.get("zeit")]
        liste.append(
            {
                "titel": b["titel"],
                "text": b["text"],
                "kategorie": b["kategorie"],
                "ort": b["ort"],
                "wichtigkeit": b["wichtigkeit"],
                "quelle": ", ".join(dict.fromkeys(q["quelle"] for q in belege)),
                "zeit": max(zeiten) if zeiten else None,
                "video_id": video.get("video_id") if video else None,
                "bild": video.get("bild") if video else None,
            }
        )
    return ki["ueberblick"], liste


def main() -> None:
    cfg = json.loads(EINSTELLUNGEN.read_text(encoding="utf-8"))
    if "EINTRAGEN" in cfg["ort"]:
        sys.exit("Bitte zuerst in einstellungen.json den Ort eintragen.")

    lat, lon = koordinaten(cfg)
    orte = orte_im_umkreis(cfg, lat, lon)
    log(f"Ort {cfg['ort']} ({lat:.3f}, {lon:.3f}), Umgebung: {', '.join(orte[1:12])} …")

    log("Quellen:")
    quellen = sammeln(cfg, orte)
    log(f"{len(quellen)} Meldungen gesammelt.")

    ki = mit_claude(cfg, orte, quellen) if quellen else None
    ueberblick, beitraege = beitraege_bauen(ki, quellen, cfg, orte)

    ausgabe = {
        "erstellt": JETZT.isoformat(),
        "ort": cfg["ort"],
        "umkreis_km": cfg["umkreis_km"],
        "ueberblick": ueberblick,
        "beitraege": beitraege,
        "sender": cfg.get("sender", []),
        "mediatheken": cfg.get("mediatheken", []),
    }
    AUSGABE.parent.mkdir(parents=True, exist_ok=True)
    AUSGABE.write_text(json.dumps(ausgabe, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"Geschrieben: {AUSGABE} ({len(beitraege)} Beiträge)")


if __name__ == "__main__":
    main()
