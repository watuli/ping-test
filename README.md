3. Käyttöesimerkit

Normaali monitorointi, 1 sekunnin välein:

python3 ping_monitor.py

Monitorointi 5 sekunnin välein:

python3 ping_monitor.py --interval 5

Määrittele kaksi muuta IP-kohdetta:

python3 ping_monitor.py --targets 1.1.1.1 8.8.4.4

Määrittele ping timeout 2 sekuntiin:

python3 ping_monitor.py --timeout 2

Ota InfluxDB-tallennus käyttöön:

python3 ping_monitor.py --influx

Kaikki optiot yhdessä:

python3 ping_monitor.py \
    --interval 1 \
    --timeout 1 \
    --targets 8.8.8.8 193.229.0.40 \
    --influx
4. Esimerkki terminaalitulosteesta

Alla on havainnollistava esimerkki, ei todellisia mittaustuloksia.

===========================================================================
MULTI HOST PING MONITOR
===========================================================================
Default gateway : 192.168.1.1
Targets         : ['192.168.1.1', '8.8.8.8', '193.229.0.40']
Interval        : 1.0 s
Timeout         : 1.0 s
InfluxDB        : True
===========================================================================
Press CTRL+C to stop
===========================================================================
 
2026-12-19 20:50:01 | 192.168.1.1     | OK      | RTT: 0.85 ms    | Loss:   0.00%
2026-12-19 20:50:01 | 8.8.8.8         | OK      | RTT: 12.40 ms   | Loss:   0.00%
2026-12-19 20:50:01 | 193.229.0.40    | OK      | RTT: 8.20 ms    | Loss:   0.00%
---------------------------------------------------------------------------
2026-12-19 20:50:02 | 192.168.1.1     | OK      | RTT: 0.91 ms    | Loss:   0.00%
2026-12-19 20:50:02 | 8.8.8.8         | TIMEOUT | RTT: -          | Loss:  50.00%
2026-12-19 20:50:02 | 193.229.0.40    | OK      | RTT: 8.50 ms    | Loss:   0.00%
---------------------------------------------------------------------------

Packet loss lasketaan jokaiselle kohteelle monitoroinnin alusta lähtien.

Huomio: Testikierros alkaa tavoitellusti sekunnin välein. Jos ping-testit tai InfluxDB-kirjoitukset kestävät tätä pidempään, todellinen kierrosväli voi kasvaa.

5. InfluxDB-tietokannan rakenne

Tietokanta:

pingdatabase

Measurement:

ping

Tag:

host

Tallennettavat kentät:

Kenttä	Kuvaus
rtt_ms	Ping-vasteaika millisekunteina
success	1 = onnistui, 0 = epäonnistui
packet_loss	Kumulatiivinen pakettihävikki prosentteina
sent	Lähetettyjen pingien määrä
received	Vastaanotettujen pingien määrä
lost	Epäonnistuneiden pingien määrä

Epäonnistuneesta pingistä ei tallenneta rtt_ms-kenttää.

InfluxDB-kyselyesimerkkejä

Viimeisimmät ping-mittaukset:

SELECT * FROM ping
ORDER BY time DESC
LIMIT 20

Keskimääräinen RTT viimeiseltä tunnilta:

SELECT MEAN("rtt_ms")
FROM "ping"
WHERE time > now() - 1h
GROUP BY "host"

Pakettihävikki viimeiseltä tunnilta:

SELECT 100 * (1 - MEAN("success"))
FROM "ping"
WHERE time > now() - 1h
GROUP BY "host"

RTT 10 sekunnin keskiarvona:

SELECT MEAN("rtt_ms")
FROM "ping"
WHERE time > now() - 1h
GROUP BY time(10s), "host"
6. Suositus jatkokehitykseen

Koska mittaat kolmea eri verkkokohdetta, hyödyllinen lisäominaisuus olisi verkkokatkosten tunnistaminen ja raportointi.

Esimerkiksi:

Default GW ei vastaa: mahdollinen paikallisverkon ongelma.
Default GW vastaa, mutta molemmat ulkoiset IP:t eivät: mahdollinen internet-yhteyden häiriö.
Vain toinen ulkoinen IP ei vastaa: mahdollinen kohdekohtainen tai reititysongelma.

Nämä ovat alustavia tulkintoja, sillä ICMP-vastauksia voidaan myös rajoittaa.

Tärkein jatkokehitys olisi tallentaa jokaisesta katkoksesta aloitusaika, päättymisaika ja kesto sekunteina InfluxDB:hen. Näin Grafanassa voisi tarkastella paitsi RTT-arvoja myös yhteyden todellisia katkoksia.

Tässä versiossa saat jo jatkuvan kolmen kohteen ping-monitoroinnin, terminaalitulosteen ja valinnaisen InfluxDB 1.x -tallennuksen.
