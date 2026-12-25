# Utility logging

Docker-diensten voor elektriciteit, gas en water op een Raspberry Pi.
MariaDB en de MQTT-broker draaien elders. Dit project bevat uitsluitend
de uitvoerbare diensten, hun containerconfiguratie en dit installatieblad.
SQL voor het aanmaken van de MariaDB-tabellen en de eenmalige migratie wordt
door de beheerder zelf uitgevoerd. De uitbreiding voor GoodWe-dagstanden
staat verderop in dit installatieblad.

Alle ruwe meettijdstippen worden in UTC opgeslagen; de website kan die
naar de gewenste tijdzone omzetten. `usage_date` en `usage_month` zijn
kalenderlabels voor de Nederlandse dag of maand, geen tijdstippen. Hun
grenzen worden uit UTC-metingen in `Europe/Amsterdam` berekend, zodat
zomer- en wintertijd de dagtotalen niet een uur verschuiven.

## Wat draait er?

| Dienst | Taak |
| --- | --- |
| `p1` | Leest één P1-seriële poort en bewaart elk geldig telegram eerst in lokale SQLite. |
| `water` | Telt geaccepteerde pulsen op GPIO17 direct in lokale SQLite en schrijft nulmetingen. |
| `p1-sync` | Stuurt alleen P1-events naar MariaDB en herhaalt veilig na een storing. |
| `water-sync` | Stuurt alleen waterevents naar MariaDB en herhaalt veilig na een storing. |
| `aggregate` | Berekent gesloten dagen en maanden voor grafieken, met onbekende waarden bij meetgaten. |
| `maintenance` | Ruimt oude ruwe NAS-metingen in kleine porties op na de historische import. |
| `publisher` | Publiceert actueel vermogen, waterdebiet en variabele kosten naar MQTT. |
| `tariffs` | Beheert contracten, afrekenperioden, tariefregels en de verwachte nota via een lokale webpagina. |
| `nota-web` | Toont alleen de verwachte nota via een apart webadres op de Pi. |
| `dashboard` | Toont de nieuwe grafiekenpagina via een apart webadres op de Pi; leest MariaDB alleen. |
| `costs` | Berekent geschatte dagkosten per onderdeel uit dagverbruik en actieve tarieven. |
| `pv-probe` | Leest eenmalig een GoodWe SEMS+-station zonder data op te slaan. |
| `pv` | Vraagt SEMS+ periodiek uit en bewaart cumulatieve standen, dagopbrengst en actueel vermogen in SQLite. |
| `pv-sync` | Stuurt PV-metingen en GoodWe-dagstanden onafhankelijk naar MariaDB en herhaalt na NAS-uitval. |

De eenmalige historische importer is ook in de standaardimage opgenomen.
Hij draait niet als achtergrondservice en begint zonder `--apply` in
alleen-lezen proefmodus.

De MQTT-instellingen voor de definitieve opzet zijn
`MQTT_PREFIX=sensors` en een lege `MQTT_COMPAT_PREFIX`. Daarmee verschijnen
de berichten uitsluitend op `sensors/dsmr/electricity`,
`sensors/dsmr/kosten`, `sensors/dsmr/gas`, `sensors/water` en `sensors/pv`.
Vul `MQTT_COMPAT_PREFIX` alleen wanneer je bewust tegelijk een tweede
reeks onderwerpen wilt publiceren. Na een wijziging van deze instellingen
moeten zowel `publisher` als `pv` opnieuw worden aangemaakt. De MQTT-kosten zijn
**variabele afnamekosten**. De aparte dienst `costs` berekent dagregels
voor vaste levering, belastingvermindering en netbeheer. De pagina
**Verwachte nota** gebruikt die rekenregels voor een schatting van het
contractjaar, inclusief een geraamde verrekening van zonnepanelen.

De dienst `publisher` maakt uit `nuts_v2` dezelfde JSON-berichten voor
P1-stroom (`dsmr/electricity`), stroomkosten (`dsmr/kosten`), gasdebiet
en gaskosten (`dsmr/gas`) en waterdebiet en waterkosten (`water`). De
oude `usage.py` en het losse waterscript zijn daarvoor niet meer nodig.
De PV-container publiceert `pac` en `eDag` direct op `sensors/pv`.
Bij een daggrens vóór de P1-omschakeling gebruikt de gasberekening de
geïmporteerde P1-tijd als benadering voor de oude gasstand; nieuwe
gasstanden gebruiken de eigen DSMR-gastijd.

Het P1-bericht bevat naast `gebruik.hv` (netafname in W) en `gebruik.hl`
(teruglevering in W) nu ook `gebruik.pvW` en `gebruik.huisW`.
De laatste waarde is `max(0, pvW + hv - hl)`: rechtstreeks PV-verbruik in
huis plus afname van het net. De laatst ontvangen PV-meting mag maximaal
tien minuten oud zijn; de P1-meting maximaal twee minuten. Als PV te oud
is, blijven beide nieuwe velden leeg (`null`); als alleen P1 te oud is,
blijft `huisW` leeg.
De PV-waarde komt uit SEMS+ en kan ongeveer twee minuten achterlopen.

## Watermeter controleren

Open via de bestaande SSH-tunnel voor tarievenbeheer
[Watermeter](http://127.0.0.1:8765/watermeter). Lees de fysieke meter af
terwijl er geen water loopt. Voer m³ zonder duizendtallenpunt in, bijvoorbeeld
`1284,637` voor 1284 m³ en 637 liter. Controleer het verschil en bevestig.
Een gewijzigde pulsteller tijdens de bevestiging vereist een nieuwe aflezing.

Actueel telt de nieuwe liters uit de lokale SQLite-teller bij de laatste
geldige meterstand met pulsteller op. Alleen die stand kan worden
ingetrokken. De vorige met pulsteller geldt dan weer. Water toont de
laatste twaalf standen op afleesdatum, het beheer de volledige historie
en de privétoelichtingen. Oudere standen met alleen een lokale datum
staan in dezelfde tabel en hebben geen invloed op de actuele berekening.
Verbruiksreeksen, kosten en MQTT blijven ongewijzigd.

Beide webdiensten lezen de lokale waterbuffer alleen-lezen. Bij een
vervangen buffer of een teller onder de bewaarde waarde is een nieuwe
beginstand nodig. Na tien minuten zonder puls of nulmeting verdwijnt de
stand tijdelijk. De NAS-synchronisatie hoeft niet bij te zijn.

Voeg voor de migratie in `nuts_v2.water_meter_readings` een unieke,
optionele kolom `reading_date` (DATE) toe. Alleen voor standen zonder
tijdstip blijven `measured_at_utc`, `counter_id` en `pulses_total` NULL.
Het account uit `DB_USER` heeft SELECT, INSERT en UPDATE op de kolom
`withdrawn_at_utc` nodig. Geef `NOTA_DB_USER` alleen SELECT op de tabel.
Werk ook `water-sync` bij. Deze maakt bij het openen een blijvende
telleridentificatie aan. De GPIO-lezer kan blijven draaien.

## Grafiekenpagina

De tegel Actueel vermogen toont het actieve P1-telwerk uit
`meter_tariff_code` (1 dal, 2 normaal). Na twee minuten zonder nieuwe
P1-meting of bij een onbekende code verschijnt ‘Tarief onbekend’.

De nieuwe grafiekenpagina draait los van tarievenbeheer op poort `8767` en
gebruikt het alleen-lezen account `NOTA_DB_USER`. Ze toont actueel vermogen,
geschatte kosten van de laatste gesloten dag, 24 uur aan vermogensmetingen,
31 gesloten dagen, 13 voltooide maanden en een vergelijking van vijf
kalenderjaren. Wateruren zonder ontvangen event, onbekende dagen en maanden
blijven leeg in plaats van als nul te verschijnen. De actuele huiswaarde
volgt dezelfde formule als MQTT: PV + netafname − teruglevering.

Het leesaccount heeft naast de bestaande notatabellen `SELECT` nodig op
`p1_reading`, `water_event`, `pv_reading`, `pv_day_observation` en
`daily_cost_line`. Voer die
rechten zelf op de NAS in via phpMyAdmin; de SQL staat bewust niet in deze
repository. Start daarna op de Pi:

```sh
cd /home/utility-logging
docker compose --profile dashboard build dashboard
docker compose --profile dashboard up -d dashboard
curl -f http://127.0.0.1:8767/api/dashboard >/dev/null
```

Open de pagina op `http://<Pi-adres>:8767/`. `DASHBOARD_WEB_BIND_ADDRESS`
en `DASHBOARD_WEB_PORT` in `.env` bepalen het adres en de poort op de Pi.
De notapagina op poort `8766` en het afgeschermde tarievenbeheer op
poort `8765` blijven aparte diensten.

Bij een HTTPS-proxy voor het dashboard moet dezelfde proxyhost ook een
**Custom Location** `/nota` hebben. Laat die locatie via **HTTP** doorsturen
naar het Pi-adres op poort `8766`; de proxy verzorgt HTTPS voor de browser.
De dashboardlink blijft dan op dezelfde publieke host, bijvoorbeeld
`https://nuts.famhes.party/nota`. Bij rechtstreeks bezoek aan de Pi op
poort `8767` verwijst de link naar poort `8766` van de Pi.

`water.rate` is het gemiddelde aantal liters per minuut over de laatste
drie minuten. Na drie minuten zonder puls wordt het nul, mits een
waterheartbeat in de laatste tien minuten bevestigt dat de lezer nog
werkt. Zonder zo'n heartbeat wordt het `null`. Bij zeer langzame pulsen
kan deze recente gemiddelde waarde afwisselend nul en positief zijn;
het is geen meting van een continu stromend debiet.

## Voorbereiden op de Pi

Gebruik de Docker Compose-plugin met een spatie: `docker compose`. Dit
project gebruikt Compose-profielen. De oude Python-versie `docker-compose`
met koppelteken is hiervoor niet ondersteund; die kan `services:` als een
servicenaam lezen en dan ten onrechte een interpolatiefout melden. Controleer
eerst `docker compose version`. Als Compose ontbreekt, installeer op
Raspberry Pi OS de pakketnaam `docker-compose-plugin` uit de Docker-pakketten.
Dat kan, als de Docker-pakketbron al is ingesteld, met:

```sh
sudo apt-get update
sudo apt-get install docker-compose-plugin
docker compose version
```

Als `apt` geen pakketkandidaat vindt maar Docker Engine al werkt, kan de
Compose-plugin [handmatig voor alleen deze gebruiker worden geïnstalleerd](https://docs.docker.com/compose/install/linux/#install-the-plugin-manually).
Controleer eerst `dpkg --print-architecture` en `uname -m`. Voor een
32-bit Pi 4 met `armhf` en `armv7l` gebruikt de onderstaande proef de
officiële ARMv7-release. De checksum komt uit de
[Docker-imagebouw](https://github.com/docker-library/repo-info/blob/master/repos/docker/remote/dind-rootless.md).
De bestaande Docker Engine wordt hierbij niet vervangen.

```sh
mkdir -p /home/pi/.docker/cli-plugins
curl -fL https://github.com/docker/compose/releases/download/v5.6.1/docker-compose-linux-armv7 -o /home/pi/.docker/cli-plugins/docker-compose
printf '%s  %s\n' 'e2ed79b41693f5e6473eb9c1005bd4cbb83844d8220ac72fe5c6a6cc5e0bfee8' '/home/pi/.docker/cli-plugins/docker-compose' | sha256sum -c -
chmod +x /home/pi/.docker/cli-plugins/docker-compose
docker compose version
```

Voer `chmod` alleen uit als de checksum `OK` meldt. Een handmatig
geïnstalleerde plugin wordt niet automatisch bijgewerkt. Gebruik op een
latere 64-bit installatie bij voorkeur de
[officiële Docker-pakketbron](https://docs.docker.com/engine/install/debian/)
en `docker-compose-plugin` via `apt`.

Op deze Pi staat de repository in `/home/utility-logging`.
`DATA_DIR=./data` bewaart de SQLite-buffers
naast de repository; die map is uitgesloten van Git. Gebruik dezelfde
`data/`-map wanneer je later de Pi of het besturingssysteem vervangt.
Het Dockerfile heeft geen vastgelegde CPU-architectuur: Docker kiest op de
32-bit Pi 4 de ARMv7-image en op een 64-bit Pi de ARM64-image.

1. Maak eerst de aparte MariaDB-database `nuts_v2` met de los aangeleverde
   phpMyAdmin-SQL. Zet de benodigde tariefregels in die database. De oude
   databases blijven bestaan.
2. Haal deze repository op de Pi op met `git clone`; `git init` is niet
   nodig. Vul een eigen `.env` in met [`.env.example`](.env.example) als
   voorbeeld. Bewaar `.env` en de map `data/` buiten Git. Zet `DATA_DIR`
   op een blijvende locatie op de Pi.
3. Bouw de image met `docker compose build`. Controleer de lokale
   configuratie met `docker compose config --quiet`. Test daarna de
   NAS-verbinding en schrijfrechten zonder meetapparaten te openen:

   ```sh
   docker compose run --rm --no-deps p1-sync python -m nuts.dbcheck
   ```

   Deze proef schrijft met de containergebruiker één P1- en één waterrecord
   binnen een InnoDB-transactie en draait die terug. Verwacht een `OK`-regel.
   Vul eerst de echte NAS-gegevens in `.env` in; deel dat bestand nooit.
   De melding dat Buildx ontbreekt is bij een native build op de Pi alleen
   een waarschuwing zolang beide images met `Successfully built` eindigen.
   Controleer daarna de volledige weg van tijdelijke SQLite-buffers via de
   synchronisatiecode naar MariaDB. Ook deze proef draait de MariaDB-rijen
   terug; de tijdelijke SQLite-bestanden worden na afloop verwijderd:

   ```sh
   docker compose run --rm --no-deps p1-sync python -m nuts.sync_check
   ```
4. Start de twee onafhankelijke synchronisatoren met
   `docker compose up -d p1-sync water-sync`. Start voor een MQTT-proef
   `docker compose --profile publish up -d publisher`; controleer de
   onderwerpen onder de ingestelde `MQTT_PREFIX`.
5. Stop **eerst** de oude P1-lezer. Start pas daarna
   `docker compose --profile p1 up -d p1`. Controleer SQLite, MariaDB en
   de MQTT-onderwerpen.
6. Stop **eerst** de oude GPIO-lezer. Start pas daarna
   `docker compose --profile water up -d water`. Controleer pulsen tegen
   de fysieke watermeter.
7. Start na de historische import de dag- en maandberekening met
   `docker compose --profile aggregate up -d aggregate`.

Voor de P1-poort kies je in `.env` het apparaat op de host. Een stabiel pad
onder `/dev/serial/by-id/` heeft de voorkeur wanneer dat bestaat. De
container ziet het altijd als `/dev/p1`.
De P1-lezer bewaart standaard één geldig telegram per 30 seconden in SQLite
en daarna in MariaDB. De meter mag elke seconde blijven zenden. Met
`P1_CAPTURE_SECONDS` in `.env` kun je dit interval aanpassen. Een interval
van 30 seconden houdt de metingen rond de Nederlandse daggrens ruim binnen
de grens van tien minuten voor de dagberekening. Een meetverschil dat binnen
die grens over middernacht valt, wordt over beide dagen verdeeld. Zo'n dag
heeft de kwaliteit `complete`: de meterstanden zijn gemeten en de verdeling
is nauwkeurig genoeg voor het dagoverzicht. Een groter gat rond middernacht
maakt de betrokken dag `unknown`. Voor gas en PV geldt een grens van vijftien
minuten vanwege hun tragere updates. Voor PV worden tijdelijke nulstanden
van de cumulatieve GoodWe-teller genegeerd. Als de omvormer 's nachts geen
stand doorgeeft, kan de dagopbrengst uit de laatste geldige stand van twee
opeenvolgende Nederlandse kalenderdagen worden berekend; die krijgt de
kwaliteit `estimated`. Als de cumulatieve teller ontbreekt maar het aparte
GoodWe-dagrapport beschikbaar is, wordt dat als `goodwe_daily` gebruikt. Een
dagtotaal dat na afloop van de Nederlandse kalenderdag is opgehaald, krijgt
`complete`; een waarde die tijdens de dag is opgehaald, blijft `estimated`.
Een bestaande complete tellerberekening heeft voorrang op het dagrapport.
Ontbreken beide bronnen én een bruikbare stand na de
middag, dan blijft de dag `unknown`. Dagkosten blijven een raming tot de
afrekening, ook wanneer het dagverbruik `complete` is.

Voor de watermeter kies je in `.env` de GPIO-chip met de pinnen van de
40-pins header. Op de Pi 4 is dat meestal `/dev/gpiochip0`; op de Pi 5
kan het afhankelijk van de kernel `/dev/gpiochip0` of `/dev/gpiochip4`
zijn. `gpiodetect` toont de chip met `pinctrl` in het label. Compose koppelt
de gekozen chip binnen de container altijd aan `/dev/gpiochip0`; de code
opent die chip expliciet. De device-tree wordt alleen-lezen gekoppeld zodat
GPIO Zero de BCM-pinnummers kan herkennen. Voor deze instellingen is geen
andere Python-code of Dockerfile nodig bij een overstap naar 64-bit of Pi 5.

```sh
git clone https://github.com/arjan-io/utility-logging.git /home/utility-logging
cd /home/utility-logging
cp .env.example .env
# Vul .env met de eigen serveradressen, gebruikers en wachtwoorden.
docker compose version
docker compose config --quiet
docker compose build
docker compose up -d p1-sync water-sync
```

De profielen voor P1 en water voorkomen dat een gewone `docker compose up`
dezelfde poort of pin tegelijk met de oude scripts opent. P1 en water
hebben ieder een eigen containerpaar en een eigen SQLite-map. Een storing
in de ene meetbuffer stopt de andere synchronisator niet. Een SQLite-buffer
helpt bij NAS-uitval; een uitgeschakelde Pi kan geen waterpulsen tellen.

## GoodWe SEMS+ controleren

De oude SEMS Classic-uitlezing werkt niet meer. De zakelijke
[GoodWe OpenAPI](https://openapi.goodwe.com/#/api/doc-10a00bfcb2c270)
vereist een afzonderlijke Client ID en Client Secret. Voor een bestaande
SEMS+-login gebruikt de `pv-probe` een Python-bibliotheek voor de
SEMS+-webinterface. Die interface is niet officieel gedocumenteerd en kan
veranderen. De proef leest alleen en schrijft niets naar MariaDB of MQTT.

Vul `GOODWE_STATION_ID`, `GOODWE_ACCOUNT` en `GOODWE_PASSWORD` uitsluitend
in de lokale `.env` op de Pi in. De station-ID staat in de URL van de
SEMS+-stationpagina; een eerder Classic-stationnummer kan na migratie ook
werken. Deel de `.env` en ruwe API-antwoorden niet. Voer dan uit:

```sh
cd /home/utility-logging
docker compose --profile pv build pv-probe
docker compose --profile pv run --rm --no-deps pv-probe
```

Verwacht één JSON-regel met alleen numerieke velden voor huidig PV-vermogen
en opgewekte energie. Ontbrekende velden krijgen `null`;
`energy_counters_available=false` betekent dat SEMS+ bij die opvraag geen
bruikbare cumulatieve stand leverde. De proef vraagt ook de afzonderlijke
dagopbrengst van het station op onder `station_day_fallback`, met een korte
`fallback_status`. Herhaal de proef later als ook die ontbreekt. De collector
bewaart een bruikbaar actueel vermogen ook zonder cumulatieve tellerstand;
de afzonderlijke dagopbrengst wordt daarna via het dagrapport opgehaald.
De PV-proef heeft
een eigen Python 3.12-image, omdat `pygoodwe` dat vereist. De officiële
image ondersteunt ARMv7 op de huidige 32-bit Pi en ARM64 op een latere Pi.
`pv-probe` blijft na afloop niet draaien en opent geen seriële of GPIO-poort.

Bij een geslaagde proef kunnen de getallen zonder eenheid uit de cloud komen.
Vergelijk `station_day_generation` en `station_total_generation` met dezelfde
waarden op de SEMS+-stationpagina. Voeg **pas daarna**
`GOODWE_TOTAL_UNIT=kWh` of `GOODWE_TOTAL_UNIT=MWh` toe aan de bestaande
lokale `.env`. De PV-dienst weigert te starten als deze
eenheid ontbreekt. Expliciete eenheden in de API-uitvoer worden altijd zelf
omgerekend. Het huidige vermogen uit `powerflow.pv` wordt als watt gelezen;
als dit veld ontbreekt, blijft `current_w` leeg. De oude `inverter_*`-velden
zijn voor dit omvormermodel niet nodig.

### GoodWe-dagrapport bij ontbrekende totaalstand

De aparte dagopbrengst van SEMS+ blijft beschikbaar wanneer de cumulatieve
teller ontbreekt. Voer op een bestaande `nuts_v2`-database eerst deze
eenmalige uitbreiding uit in phpMyAdmin. De SQL wijzigt geen oude metingen:

```sql
USE nuts_v2;
CREATE TABLE IF NOT EXISTS pv_day_observation (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  event_id CHAR(36) CHARACTER SET ascii NOT NULL,
  measured_at_utc DATETIME(3) NOT NULL,
  usage_date DATE NOT NULL,
  generated_kwh DECIMAL(14,3) NULL,
  current_w INT UNSIGNED NULL,
  UNIQUE KEY uq_pv_day_event (event_id),
  KEY ix_pv_day_date_time (usage_date, measured_at_utc),
  KEY ix_pv_day_measured_at (measured_at_utc),
  CHECK (generated_kwh >= 0),
  CHECK (generated_kwh IS NOT NULL OR current_w IS NOT NULL)
) ENGINE=InnoDB;
ALTER TABLE daily_usage
  MODIFY pv_source ENUM('meter_derived', 'goodwe_daily', 'legacy_import', 'not_available') NOT NULL;
```

Geef het bestaande dashboardleesaccount (`NOTA_DB_USER`) daarna `SELECT` op
`nuts_v2.pv_day_observation`. Het account van `maintenance` (`DB_USER`)
heeft op deze nieuwe tabel ook `DELETE` nodig om oude vermogensmetingen op
te ruimen. Gebruik dezelfde hostgebonden accounts als bij de bestaande
tabellen; de SQL hierboven maakt geen nieuwe databasegebruikers aan.

Na deze uitbreiding halen `pv` en `pv-sync` de GoodWe-dagstanden via hun
gezamenlijke SQLite-buffer op. De collector kijkt bij opstarten ook veertien
dagen terug, één datum per minuut; vandaag en gisteren komen eerst. Een datum
zonder bruikbaar antwoord probeert hij in dezelfde ronde nog tweemaal opnieuw,
nadat de overige datums aan de beurt zijn geweest. Daarna ververst hij vandaag
en gisteren ongeveer elk uur. `aggregate` gebruikt een
geldige cumulatieve teller rond middernacht eerst. Een GoodWe-dagstand van een
afgesloten Nederlandse kalenderdag krijgt `complete`; tijdens die dag blijft
de stand `estimated`. De collector bewaart het dagtotaal ook opnieuw na
middernacht als de waarde gelijk is gebleven: die tweede waarneming bevestigt
dat de dag is afgesloten. Actueel vermogen zonder cumulatieve stand gaat
eveneens via de buffer, zodat `publisher` en `dashboard` het kunnen gebruiken.

Werk op een bestaande Pi na de SQL-uitbreiding de betrokken diensten bij:

```sh
cd /home/utility-logging
git pull --ff-only
docker compose build pv pv-sync aggregate publisher dashboard maintenance
docker compose run --rm --no-deps pv-sync python -m nuts.sync_check
docker compose --profile pv --profile aggregate --profile publish --profile dashboard \
  --profile maintenance up -d --no-deps pv pv-sync aggregate publisher dashboard maintenance
```

Controleer na enkele minuten of de dagstanden uit de lokale buffer zijn
doorgezet. De historische dagen worden bij opstarten één voor één opgehaald;
19 november 2026 is de derde datum in de reeks als je op 21 november start.
De dagberekening loopt elk uur en verwerkt de laatste veertien dagen opnieuw.

```sh
docker compose exec -T pv-sync python -c 'import sqlite3; c=sqlite3.connect("file:/var/lib/nuts/pv.sqlite?mode=ro",uri=True); print("PV-dagbuffer wachtend:", c.execute("SELECT COUNT(*) FROM pv_day_outbox WHERE delivered_at_utc IS NULL").fetchone()[0])'
docker compose --profile aggregate run --rm --no-deps aggregate python -m nuts.aggregate_probe 2026-11-19
```

De tweede opdracht leest alleen MariaDB. Verwacht bij de eerder bevestigde
GoodWe-dagopbrengst voor 19 november `pv_generated_kwh: "1.700"`,
`pv_quality: "complete"` en `pv_source: "goodwe_daily"`. Na de eerstvolgende
dagberekening staat dat ook in `daily_usage`. Voor 17 november kan de
gefilterde cumulatieve teller 0,900 kWh als `complete` opleveren; de
losse nulstanden worden niet als tellerreset gezien. Voor 18 november
kan de dag op basis van de opeenvolgende eindstanden op 1,400 kWh
`estimated` uitkomen.

De PV-dienst gebruikt het ophaaltijdstip als meettijd. SEMS+ geeft hier geen
betrouwbare bron-tijdstempel terug. Na bevestiging van de eenheid kun je de
PV-buffer en synchronisatie apart starten, zonder de P1- of waterlezer te
stoppen:

```sh
cd /home/utility-logging
git pull --ff-only
docker compose build pv pv-sync
docker compose run --rm --no-deps pv-sync python -m nuts.sync_check
docker compose --profile pv up -d pv pv-sync
docker compose ps pv pv-sync
docker compose logs --tail=30 pv pv-sync
```

De synchronisatieproef gebruikt tijdelijke SQLite-bestanden en draait de
testrecords in MariaDB terug. `pv` en `pv-sync` delen alleen hun eigen
persistente map `data/pv/`. Bij een cloudfout blijft de dienst draaien en
probeert hij na het ingestelde interval opnieuw. Bij een NAS-storing blijft
de PV-uitlezing in SQLite staan tot `pv-sync` deze kan afleveren.

`pv` publiceert na iedere bruikbare SEMS+-uitlezing ook naar
`sensors/pv` (of `<MQTT_PREFIX>/pv`). De velden `pac` (watt) en
`eDag` (kWh) staan direct in het JSON-bericht. De oude omhulling met een
lijst `pv[0]` is verwijderd. Pas in openHAB eventuele JSONPATH-selecties
aan van `$.pv[0].pac` naar `$.pac` en van `$.pv[0].eDag` naar `$.eDag`.
`measuredAtUtc` is het ophaaltijdstip, niet de onbekende meettijd in de
cloud. Als de dagteller tijdelijk ontbreekt, blijft de laatst ontvangen
dagwaarde voor dezelfde lokale dag beschikbaar en wordt
`dayGenerationFresh=false`. Als de cumulatieve teller ontbreekt maar het
huidige vermogen wel aanwezig is, verschijnt het vermogen op MQTT én gaat
het via de PV-buffer naar MariaDB. Bij een MQTT-storing blijft de
SQLite-opslag werken.

Met `GOODWE_POLL_SECONDS=60` begint een nieuwe opvraag ongeveer iedere
minuut. Duurt een cloudopvraag langer dan een minuut, dan begint de
volgende meteen na afloop. Het interval beschrijft de opvragen; de cloud
kan dezelfde meetwaarde meermaals teruggeven.

## Tarieven invoeren

De pagina gebruikt de bestaande tabellen `contract`, `settlement_period`,
`tariff_source` en `tariff_rule` in `nuts_v2`. Stroom, gas en water hebben
ieder een eigen contractlijn. Een nieuw contract sluit het vorige contract
voor dezelfde nutssoort op zijn ingangsdatum. Een tariefregel met dezelfde
herkenningsnaam en bron sluit bij activering de vorige regel op zijn
ingangsdatum. De einddatum is steeds exclusief. Netbeheer en overheid
hebben eigen bronnen buiten de leveringscontracten; jaarlijkse regels
kunnen bijvoorbeeld op 1 januari ingaan.
Dezelfde tabellen kunnen later door een nieuwe Node-website worden gelezen;
deze beheerpagina is een tijdelijke, zelfstandige invoerroute voor de
migratie.
De webdienst kan meerdere aanvragen tegelijk verwerken. Als een pagina meer
dan een halve seconde duurt, vermeldt de containerlog apart de tijd voor
MariaDB verbinden en voor laden/verzenden. Gebruik bij traagheid
`docker compose logs --since=10m tariffs` om de vertraging te lokaliseren.

Zet `TARIFF_ADMIN_USER` en een eigen sterk `TARIFF_ADMIN_PASSWORD` in
de lokale `.env`. Start vervolgens de aparte dienst:

```sh
cd /home/utility-logging
docker compose --profile tariffs build tariffs
docker compose --profile tariffs up -d tariffs
```

De poort is op de Pi alleen aan `127.0.0.1` gekoppeld. Open vanaf een
andere computer een SSH-tunnel met het eigen Pi-adres of de hostname:

```sh
ssh -L 8765:127.0.0.1:8765 pi@utilityPi.localdomain
```

Open daarna `http://127.0.0.1:8765/` in de browser en meld je aan met
de ingevoerde beheernaam en het wachtwoord. Kies vervolgens **Stroom**,
**Gas** of **Water**. Elke pagina toont alleen de tarieven van die nutssoort;
afgelopen, ingetrokken, verworpen en vervangen regels staan in een apart
archief. Contracten, bronnen en voor stroom de afrekenwijze voeg je op de
betreffende pagina toe. Het oude volledige overzicht blijft bereikbaar via
`/setup` voor uitzonderingen. De pagina kan draaien terwijl
de oude P1- en waterlezers actief blijven; ze gebruikt geen GPIO of
seriële poort.

Kies op de tarievenpagina **Bedrag invoeren**. Kies vervolgens de regel die
op de tariefkaart staat, bijvoorbeeld "Gas per m³" of "Vaste
terugleverkosten per maand". Vul bron, bedrag, eenheid (waar nodig), btw en
ingangsdatum in. Bij vaste terugleverkosten kun je ook een kWh-band
opgeven. De pagina vult onderdeel, richting en telwerk zelf in en slaat de
regel meteen actief op. Het uitgebreide formulier blijft beschikbaar voor
uitzonderingen.

Voer bedragen in met hun **oorspronkelijke eenheid**. Een leverancier kan
€5,99 per maand vragen, een netbeheerder €266,63 per jaar en de
belastingvermindering kan als negatief jaarbedrag zijn opgegeven. De
pagina toont ter controle het dagbedrag voor de huidige kalenderdag;
de opslag blijft per maand of jaar. Btw wordt alleen toegevoegd wanneer
een ingevoerd bedrag exclusief btw is.

Voor drinkwater zijn er aparte keuzes voor verbruik per m³, vastrecht en
belasting op leidingwater. Dunea is de leverancier voor verbruik en
vastrecht; de belasting krijgt een waterbron van de overheid. Bij water
staat de invoer standaard op exclusief 9% btw, zoals op de gedeelde oude
factuur. Controleer bij elke nieuwe tariefkaart opnieuw of het bedrag
inclusief of exclusief btw is.

De groene tariefkaart dient als invoercontrole: stroom normaal bestaat
uit €0,15010 levering plus €0,11085 belasting = €0,26095/kWh;
stroom dal uit €0,14768 plus €0,11085 = €0,25853/kWh; gas uit
€0,71510 plus €0,72680 = €1,44190/m³. Voer die totaaltarieven niet
nogmaals als aparte regel in. Maak eerst een contract of bron, dan de
tariefregels met de eenvoudige route. Controleer daarbij bedrag, btw,
eenheid en datum. Regels met een verbruiksband en de afrekening van
saldering staan afzonderlijk; het eenvoudige overzicht telt die niet
bij de actuele variabele afnametarieven op.

Een fout concept kun je met **Concept verwerpen** buiten gebruik stellen.
Een verkeerd actief tarief kun je via **Intrekken** met bevestiging buiten
gebruik stellen en opnieuw invoeren. Beide regels blijven in het archief
staan; ingetrokken regels tellen niet meer mee. Een normaal opvolgend tarief
kun je meteen invoeren met zijn eigen ingangsdatum.

Voor **Teruglevering boven verbruik (geen btw)** kies je op de stroompagina
**Bedrag invoeren** en daarna de passende terugleververgoeding. Kies de
stroomleverancier, vul de vergoeding als negatief bedrag
per kWh in en geef de geldigheidsperiode op. Onderdeel, richting en 0% btw
worden automatisch ingevuld. Deze vergoeding voor netto overschot na
salderen verschijnt pas in de afrekening, niet als gewone dagopbrengst.

Voor **vaste terugleverkosten per maand** staat er een tweede kort formulier.
Dit is een positieve kost met richting `Vast bedrag`, ook al ontstaat hij
door teruglevering. Vul bij een verbruiksband de ondergrens en de exclusieve
bovengrens in; voor 751 t/m 1000 kWh dus 751 en 1001. Zolang de
terugleverband van de afrekenperiode niet bekend is, boekt de
dagberekening deze bandkosten niet als een zeker bedrag.

De `publisher` gebruikt actieve leverings- en belastingregels voor zijn
huidige variabele MQTT-kosten. De aparte dagberekening schrijft vaste
levering en netbeheer ook naar `daily_cost_line`. De databasegebruiker
heeft hiervoor naast zijn bestaande rechten `DELETE` op alleen
`daily_cost_line` nodig: de dienst vervangt oude schattingen na een
tariefwijziging. Start de berekening nadat `aggregate` loopt en de
tarieven zijn ingevoerd:

Controleer vooraf de ingevoerde tarieven en de rekenregels zonder bestaande
daggegevens. De onderstaande opdracht leest alleen uit MariaDB. Ze rekent
met duidelijk gemarkeerd fictief verbruik: 4 kWh normaal, 2 kWh dal,
1 m³ gas, 0,1 m³ water en 1 kWh teruglevering. Gebruik twee datums om
de overgang op 1 januari 2027 te zien. Het resultaat toont ook welke
afrekenbanden niet als zekere dagkosten kunnen worden geboekt:

```sh
docker compose build costs
docker compose run --rm --no-deps costs python -m nuts.tariff_check \
  --day 2026-11-07 --day 2027-01-01
```

Start daarna, wanneer echte dagtotalen beschikbaar zijn:

```sh
docker compose --profile costs up -d costs
```

Een controle van één lokale dag schrijft niets:

```sh
docker compose run --rm --no-deps costs python -m nuts.costs --check-day 2026-11-05
```

De dienst herberekent standaard de laatste 35 gesloten Nederlandse
kalenderdagen. De kostenregels onderscheiden variabele levering, energiebelasting, vaste
levering, belastingvermindering en netbeheer. Een overzicht van kosten
zonder netbeheer kan daardoor dat onderdeel eenvoudig weglaten. Bedragen
per maand of jaar worden per echte kalenderdag verdeeld; vaste kosten
blijven bestaan als de meter die dag niets registreert. Ontbrekend
verbruik levert geen verzonnen variabele kosten op. Saldering en
verbruiksafhankelijke terugleverkosten blijven schattingen tot de
afrekening; regels met een onbekende afrekenband worden niet als nul
geboekt.

## Voorschotten

Voer eerst de apart aangeleverde phpMyAdmin-SQL voor `advance_schedule` en
`advance_schedule_contract` uit. Daarna opent **Voorschotten** bovenaan
de tarievenpagina een apart invoerscherm. Een voorschot is het afgesproken
bedrag per betaling, geen geregistreerde bankbetaling en geen onderdeel
van het energietarief.

Kies één stroom-, gas- of watercontract, of kies stroom en gas samen.
Een gezamenlijk voorschot heeft één bedrag en twee contractkoppelingen;
de verwachte nota telt het één keer. Water kan alleen
apart worden gekoppeld. Vul het bedrag per maand of kwartaal, de
ingangsdatum van de regeling en de **werkelijke eerste betaaldatum** in.
Die betaaldatum mag later liggen dan de contractstart. Een nieuw bedrag voor dezelfde
contracten sluit de vorige regeling op zijn ingangsdatum. Bij een verkeerd
ingevoerde eerste betaaldatum kun je die in de tabel met ingevoerde
voorschotten aanpassen met **Datum opslaan**. Een foutieve
regeling kun je verwerpen; het administratieve record blijft bewaard.

## Verwachte nota

Open **Verwachte nota** bovenaan de tarievenpagina, of gebruik de aparte
leesbare notapagina op het Pi-adres. Beide gebruiken dezelfde berekening. De pagina leest de
bestaande stroom- en gascontracten, maand- en dagtotalen, tarieven en het
voorschotschema. Zij schrijft niets in MariaDB. Het contractjaar begint op
de ingangsdatum van het lopende stroomcontract: bij een start op 15 september
loopt het overzicht tot en met 14 september van het volgende jaar.

Afgesloten maanden gebruiken de bewaarde maandtotalen. Voor de huidige
maand worden beschikbare gesloten dagen gebruikt. Ontbrekende en toekomstige
dagen gebruiken het gemiddelde van maximaal vier eerdere overeenkomstige
kalendermaanden. Bij een gedeeltelijke maand wordt het maandtotaal naar
kalenderdagen verdeeld. De prognose telt stroom en gas samen, inclusief
vaste kosten, belasting en netbeheer. Water valt erbuiten.
De nota toont ook de geraamde jaarhoeveelheden: stroom van het net, gas en
teruglevering aan het net. De tabel met de herkomst van de raming telt
**kalenderdagen**, geen kWh of m³.

Het ingevoerde voorschot is een **geplande** betaling; de pagina kan niet
zien wat daadwerkelijk van de bankrekening is afgeschreven. Een gezamenlijk
voorschot voor stroom en gas telt eenmaal mee. Het voorgestelde nieuwe
bedrag is `(geraamde jaarkosten - reeds geplande voorschotten) /
aantal resterende betalingen` en wordt op minimaal nul getoond. Bij een
maandelijks voorschot is dit het voorgestelde bedrag per resterende maand.
Een termijn met betaaldatum vandaag telt bij de tot en met vandaag geplande
termijnen. De pagina toont de eerste, laatst verstreken en volgende
betaaldatum, zodat het ingevoerde schema te controleren is.
De termijnen worden toegerekend aan de contractmaanden vanaf de
ingangsdatum van het voorschotschema. Als de leverancier pas later het eerste
voorschot incasseert, kan de twaalfde betaaldatum na het einde van het
contractjaar liggen. Die termijn telt wel mee en wordt apart vermeld.
De raming van saldering en terugleverbanden kan van de uiteindelijke nota
afwijken. Bij ontbrekende meetwaarden, verplichte tariefonderdelen of
afrekenwijze wordt geen schijnbaar compleet jaarbedrag of nieuw voorschot
getoond.

Controleer de berekening op de Pi zonder de pagina opnieuw te starten:

```sh
cd /home/utility-logging
docker compose run --rm --no-deps tariffs python -m nuts.nota --check
```

### Apart bereikbaar via het Pi-adres

Maak op de NAS eerst een aparte MariaDB-gebruiker met uitsluitend `SELECT`
op de acht tabellen die de nota leest. De benodigde SQL wordt apart voor
phpMyAdmin aangeleverd. Vul daarna `NOTA_DB_USER` en `NOTA_DB_PASSWORD` in
de `.env` op de Pi. Deze container krijgt niet de MariaDB-schrijfgebruiker
of het wachtwoord van het tarievenbeheer mee.

Start de leesbare notapagina als aparte container:

```sh
cd /home/utility-logging
docker compose --profile nota build nota-web
docker compose --profile nota up -d nota-web
docker compose ps nota-web tariffs
```

Open `http://<Pi-adres>:8766/nota` in de browser. Ook `/` en `/nota.php`
op poort 8766 tonen dezelfde nota. De pagina haalt bij elk bezoek actuele
gegevens op, maar biedt geen invoervelden of schrijfacties. De oude
`http://<Pi-adres>/nota.php` op de bestaande webserver verandert hierdoor
niet. De poort kan met `NOTA_WEB_PORT` in `.env` worden aangepast; met
`NOTA_WEB_BIND_ADDRESS` kun je hem aan het LAN-adres van de Pi binden.
Zonder die instelling is de nota op alle Pi-netwerkinterfaces bereikbaar.
De nota bevat kosteninformatie en is op deze aparte poort zonder login
leesbaar. Het tarievenbeheer blijft uitsluitend op `127.0.0.1:8765` van
de Pi gebonden en behoudt zijn eigen wachtwoord en SSH-tunnel.

## Historische import voorbereiden

De oude website toont ongeveer 31 kalenderdagen uit dagtotalen, circa
13 maanden uit maandtotalen en meerjarige vergelijkingen uit maandtotalen.
Daarom bewaart `daily_usage` de beschikbare oude dagen en
`monthly_usage` de oude maanden als zelfstandige historische waarden.
Jaarcijfers worden uit `monthly_usage` opgeteld; er is geen aparte
jaartabel nodig. Voor nieuwe data blijven de afzonderlijke P1-metingen,
waterpulsen inclusief nulmetingen en PV-metingen in de ruwe tabellen
standaard 90 Nederlandse kalenderdagen beschikbaar. Wachtende SQLite-events
blijven altijd staan. Bevestigde SQLite-events worden na zeven dagen in
kleine porties opgeruimd; `water_counter` bewaart de lokale pulsteller.

## Ruwe metingen opruimen

De ruwe MariaDB-tabellen zijn veel groter dan de dag- en maandtabellen.
`maintenance` verwijdert uitsluitend oude rijen uit `p1_reading`,
`water_event`, `pv_reading` en de vermogensrijen zonder dagopbrengst uit
`pv_day_observation`. GoodWe-dagstanden blijven daar beschikbaar.
`daily_usage` en `monthly_usage` blijven
volledig bewaard, ook voor de historische grafieken. Alleen volledig
afgelopen Nederlandse kalendermaanden met een opgeslagen maandtotaal
voor het betreffende onderdeel komen in aanmerking. De bewaartermijn
begint standaard 90 dagen terug. De bewaartermijn moet
minstens 60 dagen zijn en langer dan `CALC_LOOKBACK_DAYS`, zodat de
dagberekening nog op ruwe gegevens kan terugvallen. Het script verwijdert maximaal
10.000 rijen per tabel en ronde, met 500 rijen per transactie.

Start dit pas nadat de import en de dag- en maandtotalen zijn gecontroleerd.
De standaardopdracht is alleen-lezen:

```sh
docker compose --profile maintenance run --rm --no-deps maintenance python -m nuts.retention
```

Voor een eenmalige, begrensde opruiming:

```sh
docker compose --profile maintenance run --rm --no-deps maintenance python -m nuts.retention --apply
```

Herhaal die opdracht zolang er oude rijen over zijn. Als de uitslag klopt,
kan de achtergrondservice het daarna iedere 15 minuten voortzetten:

```sh
docker compose --profile maintenance up -d maintenance
```

Deze service heeft gerichte `DELETE`-rechten op de drie ruwe tabellen en
op `pv_day_observation` nodig;
de SQL daarvoor wordt afzonderlijk voor phpMyAdmin aangeleverd. Een nieuwe
`--apply` van de historische importer na het opruimen voegt de oude ruwe
bronrijen opnieuw toe. De oude `nuts-*`-databases worden door deze service
niet gewijzigd.

De importer leest oude P1- en watermetingen, de bestaande dag- en
maandtotalen en `nuts-pv.opbrengst`. Oude maanden blijven maandregels;
ontbrekende dagen worden niet uit een maandbedrag afgeleid. Ruwe
waterrijen met 0 liter blijven tijdankers. Waar opeenvolgende nulmetingen
een hele lokale dag of maand dekken, krijgen de ruwe pulsen voorrang op de
oude waterberekening. Bij gaten blijft het oude totaal hoogstens als
`estimated` beschikbaar; zonder oud totaal blijft de periode onbekend.
De import gebruikt vaste
event-ID's per oude bronrij, zodat een herhaling geen dubbele ruwe
metingen maakt. De oude PV-dagwaarde `eDag` en de laatst gedateerde
maandstand `eMaand` krijgen de kwaliteit `estimated`. Als de laatste
maandstand lager is dan een eerdere bruikbare stand, gebruikt de importer
de hoogste stand als schatting. Dubbele PV-dagregels blijven voor die dag
`unknown`. Negatieve oude waterperioden worden eveneens `unknown`.
Oude `TIMESTAMP`-waarden worden in een UTC-databasesessie gelezen en
daarna naar de Amsterdamse kalenderdatum omgerekend. Daardoor valt
bijvoorbeeld 30 september 22:00 UTC terecht in de maand oktober.

Voor de controle heeft de container leesrechten op de oude databases
nodig. Zet zo nodig een bestaand alleen-lezen account in
`LEGACY_DB_USER` en `LEGACY_DB_PASSWORD` in de lokale `.env`. De
schrijfgebruiker voor `nuts_v2` blijft `DB_USER`. De onderstaande proef
leest de oude tabellen en schrijft niets:

```sh
cd /home/utility-logging
docker compose build p1-sync
docker compose run --rm --no-deps p1-sync python -m nuts.import_legacy --pv-unit kWh --skip-pv-id 1717 --skip-pv-id 1718
```

Controleer de gemelde aantallen, datums, dubbelen en waarschuwingen. De
eenheid van de **oude** PV-kolommen moet afzonderlijk worden bevestigd;
`GOODWE_TOTAL_UNIT` beschrijft alleen de nieuwe cloudwaarden. De
uitvoermodus vereist daarom expliciet `--pv-unit kWh` of `--pv-unit MWh`
naast `--apply`. Gebruik die modus pas na een verse backup en een
geslaagde proef op de brongegevens. De importer leest ruwe rijen tijdens het
schrijven in kleine pagina's op bron-ID en schrijft ze in kleine transacties.
Een verbroken NAS-verbinding laat reeds bevestigde pagina's intact. Start
na een onderbreking dezelfde opdracht opnieuw; reeds aanwezige bron-ID's
worden veilig overgeslagen.
De oude PV-rijen 1717 en 1718 hebben datums uit 2024 maar tellerstanden
uit 2025. Hun juiste dagen zijn niet bewezen. De twee expliciete
`--skip-pv-id` opties houden ze buiten de aggregatie, zodat de geldige
2024-dagen behouden blijven. De oude tabel blijft ongewijzigd; gebruik
dezelfde opties later ook bij `--apply`.
Andere dubbele PV-dagen en dalende maandstanden verschijnen als waarschuwing.
De importer kiest voor een onopgeloste dubbele dag geen waarde. Bij een dalende maandstand
wordt de hoogste bruikbare stand als schatting vastgelegd. Na een backup kan
`--apply` ook met deze waarschuwingen draaien: onbekende waarden blijven
leeg en de overige maandhistorie blijft beschikbaar.

## Dagberekening zonder schrijven controleren

De dagcontrole gebruikt alleen `SELECT` op `nuts_v2`. Ze toont per bron
het aantal rijen rond de daggrenzen, de eerste en laatste UTC-meettijd,
het berekende verbruik en de kwaliteitsstatus. Als een bestaande
geïmporteerde dagwaarde behouden blijft, staat de bron in
`preserved_existing`. Er worden geen dag- of
maandregels opgeslagen:

```sh
cd /home/utility-logging
docker compose build aggregate
docker compose --profile aggregate run --rm --no-deps aggregate \
  python -m nuts.aggregate_probe 2026-11-05
```

Gebruik een afgesloten lokale kalenderdag. De eerste PV-dag kan `unknown`
zijn wanneer de cloudcollector pas midden op de dag begon; dat is geen
nulopbrengst. Voor een complete PV-dag zijn meetpunten rond beide
middernachtgrenzen nodig. Bij ontbrekende nachtmetingen gebruikt de berekening
de laatste geldige stand van de vorige en de huidige dag als schatting.
Start de doorlopende `aggregate`-dienst pas
nadat de berekening en de historische gegevens zijn vergeleken.

## Huidige status

De P1-, water- en PV-collectors, hun SQLite-buffers en synchronisatie naar
MariaDB draaien op de 32-bit Pi. De historische import is uitgevoerd en
de dagaggregatie en kostenregels zijn op echte gegevens gecontroleerd.
Voor 11 november 2026 kwamen de opgeslagen dagwaarden overeen met de
proefberekening en hadden alle vier de meetsoorten kwaliteit `complete`.
De MQTT-berichten, grafiekenpagina en notapagina zijn in gebruik. Een
aparte backup van `nuts_v2` blijft nodig; NAS-pariteit is geen backup.

Er staan geen wachtwoorden, database-exports of persoonlijke
migratienotities in deze repository.

## Gegevensstroom

De groene blokken zijn Docker-containers op de Pi. De gele blokken zijn
opslag op de Pi of NAS. `pv-probe` is alleen een eenmalige diagnose en
maakt geen deel uit van de doorlopende gegevensstroom.

```mermaid
flowchart TB
    dsmr["DSMR P1-meter<br/>stroom en gas"] --> p1["p1<br/>seriële lezer"]
    watermeter["Watermeter<br/>1 puls = 1 liter"] --> water["water<br/>GPIO17 en nulmetingen"]
    goodwe["GoodWe SEMS+<br/>cloud"] --> pv["pv<br/>collector"]
    goodwe -.->|eenmalige test zonder opslag| pvprobe["pv-probe"]

    p1 --> p1buf[("SQLite<br/>P1-buffer")] --> p1sync["p1-sync"]
    water --> waterbuf[("SQLite<br/>waterbuffer")] --> watersync["water-sync"]
    pv --> pvbuf[("SQLite<br/>PV- en dagbuffer")] --> pvsync["pv-sync"]

    p1sync --> raw[("MariaDB op NAS · nuts_v2<br/>p1_reading · water_event · pv_reading · pv_day_observation")]
    watersync --> raw
    pvsync --> raw

    raw --> aggregate["aggregate<br/>dag- en maandverbruik"]
    aggregate --> totals[("daily_usage<br/>monthly_usage")]

    invoer["Contracten, tarieven<br/>en voorschotten"] --> tariffs["tariffs<br/>beheerpagina"]
    tariffs --> tariffdb[("Contracten en tariefregels<br/>in nuts_v2")]
    tariffs --> advances[("Voorschotschema's<br/>in nuts_v2")]

    totals --> costs["costs<br/>dagkosten berekenen"]
    tariffdb --> costs
    costs --> costdb[("daily_cost_line")]

    raw --> publisher["publisher<br/>actuele waarden en variabele kosten"]
    tariffdb --> publisher
    publisher -->|sensors/dsmr/* en sensors/water| mqtt[("MQTT-broker op NAS")]
    pv -->|sensors/pv| mqtt
    mqtt --> openhab["openHAB"]

    raw --> dashboard["dashboard<br/>grafieken :8767"]
    totals --> dashboard
    costdb --> dashboard

    totals --> nota["nota-web<br/>verwachte nota :8766"]
    tariffdb --> nota
    advances --> nota
    dashboard --> browser["Browser"]
    nota --> browser
    tariffs -->|alleen lokaal of via SSH-tunnel| browser

    maintenance["maintenance<br/>bewaartermijn"] -.->|ruimt oude ruwe metingen op| raw

    classDef source fill:#eaf2ff,stroke:#557bb5,color:#172b48;
    classDef container fill:#e8f6ef,stroke:#34865e,color:#173b2a;
    classDef storage fill:#fff2d9,stroke:#ba8430,color:#493515;
    classDef output fill:#f2eaff,stroke:#8b65b5,color:#352348;

    class dsmr,watermeter,goodwe,invoer source;
    class p1,water,pv,pvprobe,p1sync,watersync,pvsync,aggregate,costs,publisher,tariffs,dashboard,nota,maintenance container;
    class p1buf,waterbuf,pvbuf,raw,totals,tariffdb,advances,costdb,mqtt storage;
    class openhab,browser output;
```
