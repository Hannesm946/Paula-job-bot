#!/usr/bin/env python3
"""
Paula Job-Bot
-------------
Sucht regelmäßig neue Stellenanzeigen in der Jobbörse der Bundesagentur für
Arbeit (öffentliche Schnittstelle v6, kein Account nötig), filtert sie nach den
Kriterien in config.json und schickt jede neue Anzeige als Link in die
Telegram-Gruppe.

Benötigte Umgebungsvariablen (in GitHub als "Secrets" hinterlegt):
    TELEGRAM_TOKEN    – Token von @BotFather
    TELEGRAM_CHAT_ID  – ID der Gruppe (z. B. -5597604506)

Aufruf:
    python3 job_bot.py            # normal: suchen, senden, merken
    python3 job_bot.py --dry-run  # nur anzeigen, nichts senden, nichts speichern

Nur Python-Standardbibliothek – keine Installation nötig.
"""

import html
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

BASIS = Path(__file__).resolve().parent
CONFIG_DATEI = BASIS / "config.json"
GESEHEN_DATEI = BASIS / "seen.json"

BA_ENDPUNKT = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs"
BA_HEADER = {
    "X-API-Key": "jobboerse-jobsuche",
    "Accept": "application/json",
    "User-Agent": "paula-job-bot/1.1 (privater Job-Alert)",
}
BA_DETAIL_LINK = "https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}"

SEITENGROESSE = 100          # größte Seitengröße, die v6 liefert
MAX_SEITEN = 3
PAUSE_ZWISCHEN_ANFRAGEN = 1.0
GESEHEN_BEHALTEN_TAGE = 120
PAUSE_ZWISCHEN_NACHRICHTEN = 3.2  # Telegram erlaubt ca. 20 Nachrichten/Minute in Gruppen


# ---------------------------------------------------------------- Hilfen ----

def log(*teile):
    print(datetime.now().strftime("%H:%M:%S"), *teile, flush=True)


def lade_json(pfad, standard):
    try:
        return json.loads(pfad.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return standard


def http_get_json(url, header, timeout=30):
    req = urllib.request.Request(url, headers=header)
    with urllib.request.urlopen(req, timeout=timeout) as antwort:
        return json.loads(antwort.read().decode("utf-8"))


def fehlertext(e):
    try:
        return e.read().decode("utf-8", "replace")[:300]
    except Exception:
        return ""


# ------------------------------------------------- Arbeitsagentur-Suche ----

def baue_parameter(cfg, suchbegriff, ort, arbeitszeit, seite):
    p = {
        "was": suchbegriff,
        "wo": ort,
        "umkreis": cfg.get("umkreis_km", 10),
        "angebotsart": cfg.get("angebotsart", 1),
        "veroeffentlichtseit": cfg.get("veroeffentlicht_seit_tagen", 7),
        "page": seite,
        "size": SEITENGROESSE,
    }
    if arbeitszeit:
        p["arbeitszeit"] = arbeitszeit
    if cfg.get("nur_unbefristet"):
        p["befristung"] = 2
    if not cfg.get("zeitarbeit_einschliessen", True):
        p["zeitarbeit"] = "false"
    if not cfg.get("private_arbeitsvermittlung_einschliessen", True):
        p["pav"] = "false"
    return p


def hole_seite(url, versuche=3):
    """Eine Anfrage; bei Verbindungsabbrüchen, 403/429/5xx mit wachsender Pause wiederholen."""
    for versuch in range(1, versuche + 1):
        try:
            return http_get_json(url, BA_HEADER)
        except urllib.error.HTTPError as e:
            text = fehlertext(e)
            if versuch < versuche and (e.code in (403, 429) or e.code >= 500):
                time.sleep(5 * versuch)
                continue
            raise RuntimeError(f"HTTP {e.code} {text}".strip())
        except (OSError, http.client.HTTPException, ValueError) as e:
            # z. B. "Remote end closed connection", Timeout, kaputte Antwort
            if versuch < versuche:
                time.sleep(5 * versuch)
                continue
            raise RuntimeError(f"{type(e).__name__}: {e}")


def ba_suche(cfg, suchbegriff, ort, arbeitszeit):
    """Liefert die Rohdaten aller Treffer für eine Kombination."""
    treffer = []
    for seite in range(1, MAX_SEITEN + 1):
        query = urllib.parse.urlencode(baue_parameter(cfg, suchbegriff, ort, arbeitszeit, seite))
        daten = hole_seite(f"{BA_ENDPUNKT}?{query}")
        time.sleep(PAUSE_ZWISCHEN_ANFRAGEN)
        stellen = (daten or {}).get("ergebnisliste") or (daten or {}).get("stellenangebote") or []
        if not isinstance(stellen, list):
            stellen = []
        treffer.extend(stellen)
        if len(stellen) < SEITENGROESSE:
            break
    return treffer


def text_feld(d, *namen):
    for n in namen:
        wert = d.get(n) if isinstance(d, dict) else None
        if isinstance(wert, str) and wert.strip():
            return wert.strip()
    return ""


def normalisiere(roh):
    """Macht aus einem Treffer der Schnittstelle ein einheitliches Dict."""
    if not isinstance(roh, dict):
        return None
    refnr = text_feld(roh, "referenznummer", "refnr")
    if not refnr:
        return None

    # Ort: v6 = stellenlokationen[0].adresse, v4 = arbeitsort
    adresse = {}
    lok = roh.get("stellenlokationen")
    if isinstance(lok, list) and lok and isinstance(lok[0], dict):
        adresse = lok[0].get("adresse") or {}
    if not adresse:
        adresse = roh.get("arbeitsort") or {}
    ort = " ".join(x for x in (text_feld(adresse, "plz", "postleitzahl"), text_feld(adresse, "ort")) if x)

    zeitraum = roh.get("veroeffentlichungszeitraum") or {}
    datum = (text_feld(zeitraum, "von") or text_feld(roh, "datumErsteVeroeffentlichung",
             "aktuelleVeroeffentlichungsdatum"))[:10]

    return {
        "refnr": refnr,
        "titel": text_feld(roh, "stellenangebotsTitel", "titel", "hauptberuf", "beruf") or "(ohne Titel)",
        "beruf": text_feld(roh, "hauptberuf", "beruf"),
        "arbeitgeber": text_feld(roh, "firma", "arbeitgeber"),
        "ort": ort,
        "datum": datum,
        "homeoffice": roh.get("homeofficemoeglich") is True,
        "link": BA_DETAIL_LINK.format(refnr=urllib.parse.quote(refnr, safe="")),
    }


def passt(job, cfg):
    text = f"{job['titel']} {job['beruf']} {job['arbeitgeber']}".lower()
    if any(w.lower() in text for w in cfg.get("ausschluss_woerter", [])):
        return False
    pflicht = cfg.get("titel_muss_eins_enthalten", [])
    if pflicht and not any(w.lower() in text for w in pflicht):
        return False
    return True


# -------------------------------------------------------------- Telegram ----

def nachricht_text(job):
    e = html.escape
    zeilen = [f"🏠 <b>{e(job['titel'])}</b>"]
    if job["arbeitgeber"]:
        zeilen.append(f"🏢 {e(job['arbeitgeber'])}")
    if job["ort"]:
        zeilen.append(f"📍 {e(job['ort'])}")
    if job.get("homeoffice"):
        zeilen.append("💻 Homeoffice möglich")
    if job["datum"]:
        try:
            zeilen.append("📅 veröffentlicht am " + datetime.strptime(job["datum"], "%Y-%m-%d").strftime("%d.%m.%Y"))
        except ValueError:
            pass
    zeilen.append(f'🔗 <a href="{e(job["link"])}">Zur Anzeige</a>')
    return "\n".join(zeilen)


def telegram_senden(token, chat_id, text, versuche=3):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    daten = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": json.dumps({"is_disabled": True}),
    }).encode()
    for _ in range(versuche):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=daten), timeout=30) as r:
                return json.loads(r.read().decode()).get("ok", False)
        except urllib.error.HTTPError as e:
            antwort = json.loads(e.read().decode() or "{}")
            warten = antwort.get("parameters", {}).get("retry_after")
            if e.code == 429 and warten:
                log(f"Telegram bremst – warte {warten}s")
                time.sleep(int(warten) + 1)
                continue
            log(f"Telegram-Fehler {e.code}: {antwort.get('description')}")
            return False
        except (OSError, http.client.HTTPException, ValueError) as e:
            log(f"Telegram nicht erreichbar: {e}")
            time.sleep(5)
    return False


# ------------------------------------------------------------ Hauptablauf ----

def main():
    trocken = "--dry-run" in sys.argv
    cfg = lade_json(CONFIG_DATEI, None)
    if cfg is None:
        sys.exit("config.json fehlt.")

    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not trocken and not (token and chat_id):
        sys.exit("TELEGRAM_TOKEN und TELEGRAM_CHAT_ID müssen gesetzt sein.")

    erster_lauf = not GESEHEN_DATEI.exists()
    gesehen = lade_json(GESEHEN_DATEI, {})
    regeln = cfg.get("arbeitszeit_regeln") or [{"arbeitszeit": "", "nur_mit_homeoffice": False}]

    # 1) Suchen
    alle, fehler, anfragen = {}, 0, 0
    for begriff in cfg["suchbegriffe"]:
        for ort in cfg["orte"]:
            for regel in regeln:
                anfragen += 1
                az = regel.get("arbeitszeit", "")
                try:
                    for roh in ba_suche(cfg, begriff, ort, az):
                        job = normalisiere(roh)
                        if not job:
                            continue
                        if regel.get("nur_mit_homeoffice") and not job["homeoffice"]:
                            continue
                        alle.setdefault(job["refnr"], job)
                except Exception as e:  # eine fehlgeschlagene Suche soll nie den ganzen Lauf stoppen
                    fehler += 1
                    log(f"Suche '{begriff}' in {ort} ({az or 'alle'}) fehlgeschlagen: {e}")
    log(f"{len(alle)} passende Anzeigen gefunden ({anfragen} Suchanfragen, {fehler} fehlgeschlagen)")
    if fehler == anfragen:
        sys.exit("Alle Suchanfragen sind fehlgeschlagen – Schnittstelle prüfen.")

    # 2) Filtern und Neue bestimmen (älteste zuerst)
    neu = [j for r, j in alle.items() if r not in gesehen and passt(j, cfg)]
    neu.sort(key=lambda j: j["datum"])
    jetzt_senden = neu[:cfg.get("max_nachrichten_pro_lauf", 20)]
    log(f"{len(neu)} neu, davon {len(jetzt_senden)} in diesem Lauf")

    if trocken:
        for job in jetzt_senden:
            print("-" * 40)
            print(nachricht_text(job))
        return

    # 3) Senden
    if erster_lauf:
        telegram_senden(token, chat_id,
                        "👋 Der Job-Bot ist gestartet. Ich schicke ab jetzt jede neue passende "
                        f"Anzeige hierher. Aktuell gefunden: {len(neu)}.")
        time.sleep(PAUSE_ZWISCHEN_NACHRICHTEN)

    heute = date.today().isoformat()
    gesendet = 0
    for job in jetzt_senden:
        if telegram_senden(token, chat_id, nachricht_text(job)):
            gesehen[job["refnr"]] = heute
            gesendet += 1
        time.sleep(PAUSE_ZWISCHEN_NACHRICHTEN)

    # 4) Alte Einträge aufräumen und speichern
    grenze = (date.today() - timedelta(days=GESEHEN_BEHALTEN_TAGE)).isoformat()
    gesehen = {r: d for r, d in gesehen.items() if d >= grenze}
    GESEHEN_DATEI.write_text(json.dumps(gesehen, indent=0, sort_keys=True), encoding="utf-8")
    log(f"{gesendet} Nachricht(en) gesendet.")


if __name__ == "__main__":
    main()
