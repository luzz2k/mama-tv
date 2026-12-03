# Mein Fernseher – eine einfache TV-App für Mama

Eine Android-TV-App mit nur drei großen Feldern:

| Feld | Was passiert |
|---|---|
| 📺 **Fernsehen** | Liste mit 21 öffentlich-rechtlichen Sendern (Das Erste, ZDF, dritte Programme, arte, 3sat …). OK startet den Sender im Vollbild. **Pfeil hoch/runter** oder **Programm +/–** wechselt den Sender wie beim normalen Fernseher, Zifferntasten springen direkt zu Sender Nummer X. |
| 🎬 **Mediathek** | Öffnet mit einem Klick die ARD Mediathek, die ZDF Mediathek, arte oder YouTube. |
| 📰 **Neues aus …** | Der Info-Kanal: Meldungen aus Zeitung, Polizei, Internet und lokale YouTube-Videos aus dem Umkreis von 25 km, von einer KI in einfacher Sprache zusammengefasst. Blättert alle 30 Sekunden selbst weiter. **OK** liest die Meldung vor bzw. spielt das Video ab. |

Die **Zurück**-Taste führt immer zur Startseite und nie versehentlich aus der App heraus.

## So funktioniert es

```
GitHub (kostenlos)                                   Fernseher
┌──────────────────────────────────────────┐        ┌───────────────────────┐
│ alle 3 Std.: backend/info_kanal.py       │        │ App "Mein Fernseher"  │
│  · Zeitung & Polizei (RSS)               │        │                       │
│  · Google News für Ort + Umgebung        │  JSON  │ liest info.json,      │
│  · Mastodon-Hashtags                     │ ─────► │ zeigt Meldungen,      │
│  · YouTube-Videos aus der Gegend         │        │ Senderliste und       │
│  · Claude fasst zusammen                 │        │ Mediatheken           │
│  → docs/info.json (GitHub Pages)         │        └───────────────────────┘
└──────────────────────────────────────────┘
```

Alles, was sich ändern kann (Ort, Senderliste, Mediatheken, Quellen), steht in
[`einstellungen.json`](einstellungen.json). Eine Änderung dort kommt beim nächsten
Lauf auf dem Fernseher an, **ohne dass die App neu installiert werden muss**.

---

## Einrichtung (einmalig, ca. 30 Minuten)

### 1. Projekt zu GitHub bringen

1. Kostenloses Konto auf <https://github.com> anlegen.
2. Neues Repository anlegen, z. B. `mama-tv`, Sichtbarkeit **Public**
   (nötig für die kostenlose Webseite in Schritt 4; dadurch ist der Ort öffentlich sichtbar,
   aber keine persönlichen Daten).
3. Den Ordner `mama-tv` hochladen. Am einfachsten mit **GitHub Desktop**
   (<https://desktop.github.com>): *File → Add local repository* → Ordner wählen → *Publish*.
   Wichtig: der versteckte Ordner `.github` muss mit hochgeladen werden.

### 2. Ort und Quellen eintragen

In `einstellungen.json` (direkt auf github.com bearbeitbar, Stift-Symbol):

- `"ort"` und `"plz"`: z. B. `"Kirchheim unter Teck"` und `"73230"`.
- `"zeitung_rss"`: RSS-Adresse des Lokalteils der Tageszeitung (meist unter „RSS“ ganz unten auf der Zeitungsseite).
- `"polizei_rss"`: auf <https://www.presseportal.de/blaulicht> die zuständige Polizeidienststelle suchen, dort auf „RSS“.
- `"youtube_kanaele"`: Kanal-IDs von Regionalfernsehen, Stadt oder Vereinen (beginnen mit `UC…`).
- `"mastodon_hashtags"`: z. B. `["Kirchheim", "Teck"]`, falls es dort lokale Beiträge gibt.
- `"sender"`: Reihenfolge = Senderplätze 1, 2, 3 … Den eigenen dritten Sender an Platz 3 setzen, nicht benötigte Zeilen löschen.

### 3. Schlüssel hinterlegen

Im Repository: **Settings → Secrets and variables → Actions → New repository secret**

| Name | Woher | Pflicht? |
|---|---|---|
| `ANTHROPIC_API_KEY` | <https://console.anthropic.com> → API Keys | Für die KI-Zusammenfassung. Ohne Schlüssel zeigt der Info-Kanal die Schlagzeilen unbearbeitet. |
| `YOUTUBE_API_KEY` | <https://console.cloud.google.com> → „YouTube Data API v3“ aktivieren → Anmeldedaten → API-Schlüssel | Optional, für die Suche nach Videos aus der Gegend. Feste Kanäle aus `youtube_kanaele` gehen auch ohne. |

### 4. Webseite für die Daten einschalten

**Settings → Pages** → *Source: Deploy from a branch* → Branch `main`, Ordner `/docs` → *Save*.

### 5. Ersten Lauf starten

**Actions → „Info-Kanal aktualisieren“ → Run workflow.** Nach 1–2 Minuten steht in
`docs/info.json` der erste echte Info-Kanal. Danach läuft es von selbst um ca. 5, 8, 11, 14, 17 und 20 Uhr.

### 6. App bauen

**Actions → „TV-App bauen“ → Run workflow.** Nach ca. 5 Minuten liegt die App unter
**Releases**. Die feste Download-Adresse ist:

```
https://github.com/<IHR-NAME>/mama-tv/releases/latest/download/mama-tv.apk
```

### 7. App auf den Fernseher bringen

1. Am Fernseher im Google Play Store die App **„Downloader“** (von AFTVnews) installieren.
2. *Einstellungen → Apps → Sicherheit/Einschränkungen → Unbekannte Quellen*: für **Downloader** erlauben.
3. Downloader öffnen, die Adresse aus Schritt 6 eingeben, **Installieren**.
4. Auf dem Startbildschirm des Fernsehers „Mein Fernseher“ an die **erste Stelle** der Favoriten schieben
   (lange OK drücken → Verschieben).
5. ARD Mediathek, ZDF Mediathek und arte aus dem Play Store installieren, damit das Feld „Mediathek“ sie findet.

**Neue App-Version installieren:** Weil die App bei GitHub jedes Mal neu signiert wird, vorher die alte
Version deinstallieren. Es geht dabei nichts verloren, denn alle Einstellungen kommen aus `einstellungen.json`.

---

## Kosten

**Aktuell läuft alles kostenlos**: Ohne `ANTHROPIC_API_KEY` zeigt der Info-Kanal nur Meldungen, in denen
Ostrhauderfehn oder ein Nachbarort vorkommt, sortiert nach Themen, mit dem Originaltext der Zeitung.

| Posten | Kosten |
|---|---|
| GitHub (Actions, Pages, Releases) | kostenlos |
| YouTube Data API | kostenlos (Tageskontingent reicht für 6 Läufe) |
| *optional* Claude-API mit `claude-haiku-5-5` | ca. 0,4 Cent pro Lauf, rund 70 Cent im Monat (geschätzt) |
| *optional* Claude-API mit `claude-opus-5-5` | grob 10–25 Cent pro Lauf, etwa 0,60–1,50 € am Tag (geschätzt) |

Mit Claude werden die Meldungen in einfache Sprache umgeschrieben und genauer nach Nähe gefiltert. Dazu den
Schlüssel als Secret `ANTHROPIC_API_KEY` eintragen und in `einstellungen.json` das `"ki_modell"` wählen.
Bei Anthropic muss Guthaben vorab gekauft werden (mindestens 5 $).

## Was geht und was nicht

- **Facebook, Instagram, WhatsApp-Gruppen und nebenan.de** lassen sich nicht automatisch auslesen: Sie
  bieten dafür keine offene Schnittstelle, und das Abgreifen der Seiten verstößt gegen deren Nutzungsbedingungen.
  Ersatz: Lokalzeitung und Polizei per RSS, Google News, Mastodon-Hashtags und YouTube. Viele Vereine und
  Gemeinden stellen ihre Meldungen auch als RSS auf ihre Webseite; diese unter `"weitere_rss"` eintragen.
- **Normales Antennen-/Kabelfernsehen** des Fernsehers bleibt unberührt. Die App spielt die offiziellen
  Internet-Livestreams von ARD, ZDF & Co. ab, das braucht eine stabile Internetverbindung (ca. 5 MBit/s).
- **Private Sender** (RTL, Sat.1 …) bieten keine frei zugänglichen Livestreams an und fehlen deshalb.
- Die Stream-Adressen ändern die Sender gelegentlich. Fällt einer aus, zeigt die App „nicht erreichbar“;
  dann die Adresse in `einstellungen.json` ersetzen.

## Lokal ausprobieren

- Oberfläche am PC: den Ordner `android/app/src/main/assets` über einen kleinen Webserver öffnen und mit den
  Pfeiltasten, Enter und Esc bedienen.
- Info-Kanal am PC (braucht Python 3.10+):
  ```
  pip install -r backend/requirements.txt
  python backend/info_kanal.py
  ```

## Aufbau

```
einstellungen.json                Ort, Quellen, Sender, Mediatheken
backend/info_kanal.py             sammelt Meldungen, Claude fasst zusammen → docs/info.json
docs/info.json                    das, was der Fernseher liest
.github/workflows/info-kanal.yml  Zeitplan für den Info-Kanal
.github/workflows/apk-bauen.yml   baut die App und stellt sie unter Releases bereit
android/                          die TV-App (Kotlin + HTML-Oberfläche in app/src/main/assets)
```
