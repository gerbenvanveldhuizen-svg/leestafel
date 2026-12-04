# De Leestafel

Gerbens eigen krant als web-app voor telefoon, tablet en Boox. Nieuws uit het Reformatorisch Dagblad, Nederlands Dagblad, Dag aan Dag, NOS, NU.nl, AI Report, nieuwsbrieven (Cowork Operator, Redeeming Productivity, Ernst-Jan Pfauth) en de vakbladen (tab Vak). Werkt offline zodra de app één keer geopend is.

## Hoe het werkt

1. **GitHub ververst.** De taak in `.github/workflows/ververs.yml` draait elk uur tussen 6 en 23 uur (GitHub vertraagt geplande runs soms, daarom zo vaak). Hij draait `bouw.py`, dat de feeds en artikelteksten ophaalt via `haal_feeds.py`.
2. **Versleuteld.** `bouw.py` versleutelt de editie (AES-256-GCM, sleutel afgeleid van een wachtwoord van vijf woorden) en schrijft `site/data/nieuws.json`. De site is openbaar, de artikelen niet: zonder wachtwoord is het bestand onleesbaar.
3. **De app** (`site/`) ontsleutelt op het apparaat zelf, bewaart de laatste editie voor offline lezen, en onthoudt per apparaat wat je gelezen, aangestreept of weggeklikt hebt.

## Een apparaat koppelen

Open de geheime link (staat in `geheim/link.txt`, nooit op GitHub) één keer op het apparaat. Daarna "Toevoegen aan startscherm" in Chrome. Zonder link kun je ook het wachtwoord typen.

## Wat de app per bron laat lezen

| Bron | In de app |
|---|---|
| Reformatorisch Dagblad | Openbare deel; de rest via "Open bij RD" met je eigen abonnement |
| Nederlands Dagblad | Openbare deel; de rest via "Open bij ND" |
| Dag aan Dag | Volledig of het openbare deel |
| NOS | Volledige tekst |
| NU.nl | Alleen de intro |
| AI Report | Nieuwsbrieven volledig, artikelen het openbare deel; podcast en masterclass als link |
| Substack (Cowork Operator) | Volledige tekst uit de feed |
| Vak: AGF.nl, GroentenNieuws, Biojournaal, HortiDaily, Nieuwe Oogst, De Fruitteeltkrant | Alleen wat door de vakfilter komt; volledige tekst waar het blad die openbaar heeft |

## Tab Vak (vervangt de vakpunten van de weekbrief)

Dezelfde bladen en dezelfde selectie als de oude mail "Weekbrief vak en AI": oogstbescherming (hagelnet, overkapping,
folie, tunnels), weer en schade, fruitmarkt en afzet, regels en subsidies, nieuwe landen en markten. Gewoon groente-,
glas- en veehouderijnieuws valt af. De woordenlijsten staan in `VAK_THEMAS`, `VAK_FRUIT` en `VAK_NIET` in
`haal_feeds.py`; vanaf `VAK_DREMPEL` punten komt een bericht erin. De feeds tonen maar een dag of twee, daarom bewaart
`uit/vak_archief.json` alles van de laatste acht dagen. Een los artikel dat er toch bij moet: zet de URL in `vak_extra.txt`.
AI Report heeft al een eigen tab, dus het AI-deel van de weekbrief zat er al in.

BNR zit er niet in: BNR weigert verzoeken van GitHub-servers (foutcode 403, botcontrole). Dat wordt niet omzeild.

## Beheer

- **Nu verversen:** op GitHub onder Actions, "Leestafel verversen", knop "Run workflow".
- **Bron toevoegen:** een regel in `FEEDS` in `haal_feeds.py`, en zo nodig een tabblad in `SOURCES` in `site/app.js`.
- **Wachtwoord wijzigen:** nieuw wachtwoord in `geheim/sleutel.txt` en in het GitHub-geheim `LEESTAFEL_SLEUTEL`; daarna elk apparaat opnieuw koppelen.
- **App aangepast?** Verhoog `VERSIE` in `site/sw.js`, anders blijven apparaten de oude versie tonen.
- GitHub zet geplande taken stil na 60 dagen zonder activiteit. De taak maakt daarom elke eerste van de maand een lege commit.

Lokaal testen: `python bouw.py` (gebruikt `geheim/sleutel.txt`), dan `python -m http.server` in `site/`.
