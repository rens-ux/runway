# Runway

Runway is een klein programma dat op je eigen computer draait. Je app praat met Runway in plaats van rechtstreeks met het AI-bedrijf. Runway stuurt het verzoek door en probeert ervoor te zorgen dat het antwoord **compleet** terugkomt.

> **Status: vroege prototype (MVP).** Het werkt, maar het is nog niet bewezen dat het echt helpt bij echte antwoorden. Zie [Wat het niet doet](#wat-het-niet-doet).

> English version: [README.md](README.md)

---

## Het probleem, in gewone woorden

Als je via code een vraag stelt aan een AI, stel je een limiet in die `max_tokens` heet. Een token is ongeveer een kort woord of een deel van een woord. Als de AI die limiet bereikt, **stopt hij midden in een zin**. Je app krijgt een half antwoord en weet niet dat het is afgekapt, tenzij die het veld `stop_reason` controleert.

Runway probeert dat op te lossen: de AI moet een compleet antwoord schrijven dat binnen de limiet past.

## Wat Runway doet

Zie het als een tussenpersoon:

```
Je app  --->  Runway (op je computer, poort 8787)  --->  Het AI-bedrijf
Je app  <---  Runway                               <---  Het AI-bedrijf
```

1. Runway vertelt de AI: "het hele antwoord moet in N tokens passen, dus plan het en wees beknopt."
2. Het vraagt het eerste deel van het antwoord, met ongeveer de helft van N.
3. Als het antwoord af is, krijg je het terug. Klaar.
4. Als het antwoord is afgekapt, stuurt Runway de AI zijn eigen tekst tot nu toe, plus: "je hebt nog X tokens, maak het antwoord af en kort wat nog komt in."
5. Dit herhaalt Runway een paar keer als dat nodig is, steeds met minder tokens over.
6. Als het antwoord na het opmaken van het budget nog niet af is, krijg je een foutmelding in plaats van een afgekapt antwoord.

**Het totaal aan output is nooit meer dan de limiet die je hebt ingesteld.** Runway gebruikt nooit meer tokens dan je `max_tokens`.

## Wat Runway NIET doet

- **Het bespaart geen geld.** De AI schrijft nog steeds hetzelfde soort antwoord. Runway voegt extra verzoeken toe, en die kunnen meer input-tokens kosten.
- **Het maakt antwoorden niet vanzelf korter.** Het werkt alleen als de AI de instructie om beknopt te zijn opvolgt. Bij onze eerste tests lukte dat bij lange antwoorden nog niet.
- **Het verandert je app niet.** Je past alleen één adres aan (zie hieronder).

Wanneer is het nuttig? Als een afgekapt antwoord slechter is dan een korter, compleet antwoord: een klein chatvenster, een spraakantwoord, een sms, of een plek met heel weinig ruimte.

---

## Voordat je begint: wat je nodig hebt

- **Windows, macOS of Linux** met **Python 3.10 of nieuwer**. Controleer met `python --version` in een terminal.
- **Git**, om het project te downloaden. Controleer met `git --version`.
- **Een Anthropic API-key.** Die haal je uit de Anthropic-console. Hij ziet eruit als `sk-ant-...`. Behandel hem als een wachtwoord: deel hem nooit en zet hem nooit in git.

Een **terminal** is het programma waarin je commando's typt. Op Windows gebruik je PowerShell. Alles hieronder typ je in de terminal.

---

## Stap 1: download Runway

```powershell
git clone https://github.com/rens-ux/runway.git
cd runway
```

`git clone` kopieert het project naar je computer. `cd runway` gaat de map `runway` in. Alle volgende commando's draai je **in de map `runway`**.

## Stap 2: installeer Runway

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -e .
```

- `python -m venv .venv` maakt een eigen "doos" voor dit project, zodat het andere programma's niet in de weg zit.
- `.\.venv\Scripts\activate` zet die doos aan. Je ziet `(.venv)` aan het begin van de regel. Doe dit opnieuw elke keer dat je een nieuwe terminal opent.
- `pip install -e .` installeert Runway in die doos.

Op macOS of Linux gebruik je `source .venv/bin/activate`.

## Stap 3: zet je API-key in een bestand

Maak een bestand met de naam `.env` in de map `runway`. Zet er één regel in:

```
ANTHROPIC_API_KEY=sk-ant-jouw-key-hier
```

Vervang `sk-ant-jouw-key-hier` door je echte key. Runway leest dit bestand bij het starten. Het bestand staat in `.gitignore`, dus git uploadt het niet.

> **Let op:** Runway leest `.env`. Je eigen scripts (zoals het testscript hieronder) lezen `.env` **niet** automatisch. Zet de key daarvoor in de terminal: `$env:ANTHROPIC_API_KEY = "sk-ant-jouw-key-hier"`.

## Stap 4: start Runway

```powershell
runway start
```

Je zou dit moeten zien:

```
Runway listening on http://127.0.0.1:8787  (Ctrl+C to stop)
```

**Laat deze terminal open.** Runway draait zolang dit venster open is. Stop het met **Ctrl+C**.

Om te controleren of het werkt, open je in een browser `http://127.0.0.1:8787/`. Je ziet dan `{"ok":true,"service":"runway",...}`.

## Stap 5: stuur je app naar Runway

Je app moet zijn verzoeken naar Runway sturen in plaats van naar het AI-bedrijf. Dat doe je door het **basisadres** (base URL) aan te passen. Je API-key blijft hetzelfde.

Open een **tweede** terminal:

```powershell
$env:ANTHROPIC_BASE_URL = "http://127.0.0.1:8787"
```

Voor apps die het OpenAI-formaat gebruiken:

```powershell
$env:OPENAI_BASE_URL = "http://127.0.0.1:8787/v1"
```

Apps die vanuit deze terminal worden gestart, sturen hun verzoeken nu via Runway. Apps die ergens anders starten, doen dat niet.

## Stap 6: probeer het met een klein script

Sla dit op als `test_runway.py` in de map `runway`:

```python
import anthropic

client = anthropic.Anthropic(base_url="http://127.0.0.1:8787")

msg = client.messages.create(
    model="claude-haiku-5-5",
    max_tokens=200,
    messages=[{"role": "user", "content": "Explain how a hash map handles collisions."}],
)

print("stop_reason:", msg.stop_reason)
print("output_tokens:", msg.usage.output_tokens)
print(msg.content[0].text)
```

Draai het in de tweede terminal, met je key ingesteld in die terminal:

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-jouw-key-hier"
python test_runway.py
```

Je krijgt een van twee resultaten:

- **Een compleet antwoord**, met `stop_reason: end_turn`. Runway heeft zijn werk gedaan.
- **Een fout** die zegt `max_tokens=200 is too short for a complete answer`. De AI kon het antwoord niet in 200 tokens passen, dus Runway stuurde geen afgekapt antwoord. Probeer een hoger getal, zoals 400.

## Het logboek lezen

Runway schrijft per verzoek één regel naar `runway.log.jsonl`, in de map `runway`. Open het met:

```powershell
Get-Content runway.log.jsonl -Tail 1
```

Belangrijke velden:

| Veld | Betekenis |
|---|---|
| `budget` | De `max_tokens` die je app vroeg |
| `strategy` | `none` = in één deel af. `chunked` = er waren meer delen nodig. `failed` = binnen het budget niet af gekregen. `passthrough` = ongewijzigd doorgestuurd (bijvoorbeeld een tool-aanroep) |
| `complete` | `true` als het antwoord af is |
| `calls` | Hoeveel verzoeken Runway naar de AI stuurde |
| `output_tokens` | Totaal aantal tokens dat de AI schreef, over alle delen. Nooit meer dan `budget` |
| `extra_output_tokens` | Tokens die na het eerste deel zijn gebruikt |

## De benchmark draaien

De benchmark vergelijkt dezelfde vragen rechtstreeks en via Runway. Die beantwoordt drie dingen:

1. Hoe vaak is het antwoord afgekapt?
2. Hoe vaak geeft Runway op (de 400-fout)?
3. Vindt een beoordelende AI dat het hoofdpunt er in staat?

Met Runway draaiend in één terminal, en je key in `.env`, draai je dit in een andere:

```powershell
runway bench --max-tokens 200 --limit 10
```

Het toont een korte samenvatting en schrijft details naar `bench-results.json`. Elke run kost een beetje geld, omdat er echte verzoeken worden gestuurd.

Gebruik `--max-tokens 800` om te zien hoe het gedraagt als antwoorden genoeg ruimte hebben om af te maken.

## Instellingen

Je kunt het gedrag van Runway veranderen zonder de code aan te raken. Maak een bestand `runway.yaml` in de map `runway` (zie `runway.example.yaml`), of zet een omgevingsvariabele.

| Instelling | Standaard | Wat het doet |
|---|---|---|
| `finish` | `true` | Zet de delen-logica aan. `false` maakt Runway een gewone doorgeefluik |
| `first_share_percent` | `50` | Hoeveel van het budget het eerste deel mag gebruiken |
| `max_steps` | `4` | Maximaal aantal delen per verzoek |
| `log_file` | `runway.log.jsonl` | Waar het logboek wordt geschreven. Leeg = geen logboek |

Omgevingsvariabelen gebruiken het voorvoegsel `RUNWAY_`, bijvoorbeeld `RUNWAY_MAX_STEPS=3`.

## Problemen oplossen

**"Could not resolve authentication method" of `401`**
Je key staat niet ingesteld in de terminal waar het script draait. Zet hem met `$env:ANTHROPIC_API_KEY = "..."`, of controleer je `.env`-bestand.

**`400` met "is too short for a complete answer"**
Dit is bedoeld. Het antwoord paste niet in je `max_tokens`, dus Runway gaf een fout in plaats van een afgekapt antwoord. Verhoog `max_tokens`, of vraag de AI om een korter antwoord.

**`502` met "could not reach the upstream API"**
Runway kan Anthropic niet bereiken. Controleer je internetverbinding en of een firewall of proxy het blokkeert.

**`runway` wordt niet herkend**
Je virtuele omgeving is niet actief. Voer `.\.venv\Scripts\activate` uit in die terminal en probeer opnieuw.

**Het voorvoegsel `(.venv)` ontbreekt**
Activeer de omgeving opnieuw (stap 2). Dat is elke keer nodig als je een nieuwe terminal opent.

## Wat het niet doet

- Het is **geen** hulpmiddel om geld te besparen op AI.
- Het streamt antwoorden **nog niet** woord voor woord. Het hele antwoord komt in één keer.
- Het bewijst **nog niet** dat de AI betrouwbaar korter schrijft. De benchmark is hoe je dat controleert.
- Het werkt alleen met **tekstantwoorden**. Verzoeken met tools gaan ongewijzigd door.
- Het ondersteunt alleen **Anthropic Messages** en **OpenAI Chat Completions**.

## Projectbestanden

| Bestand | Wat het is |
|---|---|
| `src/runway/server.py` | De lokale webserver die de verzoeken van je app ontvangt |
| `src/runway/pipeline.py` | De logica: het antwoord in delen splitsen en het budget bewaken |
| `src/runway/providers.py` | Weet hoe de Anthropic- en OpenAI-formaten eruitzien |
| `src/runway/prompts.py` | De instructies die Runway naar de AI stuurt |
| `src/runway/bench.py` | De benchmark |
| `tests/` | Automatische tests. Draai ze met `pytest` |

## Ontwikkelen

```powershell
pip install -e ".[dev]"
pytest
```

Alle tests zouden moeten slagen. Ze gebruiken een nep-AI, dus ze kosten niets.

## Licentie

MIT
