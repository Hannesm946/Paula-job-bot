# Paula Job-Bot

Sucht alle 15 Minuten neue Stellenanzeigen in der **Jobbörse der Arbeitsagentur**
und schickt jede neue, passende Anzeige als Link in die Telegram-Gruppe
„Paula and Jobanzeigen“. Kein Account auf Jobportalen nötig.

## Aktuelle Suche (`config.json`)

| Einstellung | Wert | Bedeutung |
|---|---|---|
| `suchbegriffe` | Immobilienmakler, Immobilienkaufmann, Immobilienkauffrau | Wird jeweils einzeln gesucht |
| `orte` | Köln, Düsseldorf, Essen | |
| `umkreis_km` | 10 | Umkreis um jeden Ort |
| `angebotsart` | 1 | 1 = Arbeit/Festanstellung (2 = Selbstständigkeit, 4 = Ausbildung, 34 = Praktikum) |
| `arbeitszeit_regeln` | Teilzeit (alle) + Vollzeit (nur mit Homeoffice) | Je Regel eine Suche. `arbeitszeit`: `tz` = Teilzeit, `vz` = Vollzeit, `mj` = Minijob, `snw` = Schicht/Wochenende. `nur_mit_homeoffice: true` behält nur Anzeigen mit „Homeoffice möglich“ |
| `nur_unbefristet` | false | `true` = nur unbefristete Stellen |
| `zeitarbeit_einschliessen` | true | `false` = Zeitarbeitsfirmen ausblenden |
| `private_arbeitsvermittlung_einschliessen` | true | `false` = private Vermittler ausblenden |
| `veroeffentlicht_seit_tagen` | 7 | Wie weit zurück gesucht wird |
| `ausschluss_woerter` | – | z. B. `["Senior", "Leitung"]` – Anzeigen mit diesen Wörtern fliegen raus |
| `titel_muss_eins_enthalten` | – | z. B. `["immobil", "makler"]` – nur Anzeigen, die eins davon enthalten |
| `max_nachrichten_pro_lauf` | 20 | Rest kommt beim nächsten Lauf |

Ändern: In GitHub auf `config.json` klicken → Stift-Symbol → ändern → „Commit changes“.
Beim nächsten Lauf gilt die neue Suche.

## Einrichtung auf GitHub (einmalig, ca. 10 Minuten, am besten am Rechner)

1. **Repository anlegen:** github.com → „+“ → „New repository“ → Name `paula-job-bot`
   → **Public** auswählen → „Create repository“.
   *(Public = automatische Läufe kostenlos und unbegrenzt. Der Token bleibt trotzdem geheim.
   Bei Private reicht das Gratis-Kontingent nicht für alle 15 Minuten – dann in der
   Workflow-Datei `*/15` durch `*/30` ersetzen.)*
2. **Dateien hochladen:** Im neuen Repo auf „uploading an existing file“ klicken und
   `job_bot.py`, `config.json` und `README.md` hineinziehen → „Commit changes“.
3. **Workflow anlegen:** „Add file“ → „Create new file“. Als Dateiname genau
   `.github/workflows/job-bot.yml` eintippen (die Schrägstriche legen die Ordner an),
   den Inhalt der Datei `job-bot.yml` hineinkopieren → „Commit changes“.
4. **Secrets hinterlegen:** Settings → Secrets and variables → Actions →
   „New repository secret“:
   - `TELEGRAM_TOKEN` = Token von @BotFather
   - `TELEGRAM_CHAT_ID` = `-5597604506`
5. **Erster Test:** Tab „Actions“ → links „Job-Bot“ → „Run workflow“. Nach ca. einer Minute
   sollte in der Gruppe die Startnachricht kommen, danach die aktuellen Anzeigen.
   Ab dann läuft der Bot alle 15 Minuten von selbst.

## Wenn etwas nicht klappt

- **Lauf rot in „Actions“:** Lauf anklicken → „suchen“ → die Ausgabe zeigt den Fehler.
  GitHub schickt bei fehlgeschlagenen Läufen außerdem eine Mail.
- **Startnachricht kommt nicht:** Secrets prüfen (Name exakt, keine Leerzeichen).
- **Bot postet plötzlich nichts mehr:** Evtl. hat Telegram die Gruppe umgestellt und die
  Chat-ID geändert → `getUpdates` erneut aufrufen und Secret anpassen.
- **Zu viele unpassende Anzeigen:** `ausschluss_woerter` oder `titel_muss_eins_enthalten` füllen.
- GitHub pausiert geplante Läufe, wenn ein öffentliches Repo 60 Tage keine Änderungen hat.
  Da der Bot bei neuen Anzeigen `seen.json` speichert, passiert das im Normalfall nicht.
