# Gartenplan für Home Assistant

Custom Integration mit einem fertigen Pflegejahr für 68 Gartenpflanzen: Schnitt, Düngen, Gießen, Winterquartier, Pflanzenschutz und Ernte. Die Aufgaben verteilen sich von selbst auf einzelne Tage, erscheinen in einer To-do-Liste und melden sich per Push. Frost, warme Nächte und Hitze lösen passende Aufgaben aus.

Benötigt Home Assistant 2026.10 oder neuer. Getestet mit 2026.10.4.

![Fällige Aufgaben, Monatsübersicht und Pflanzen](docs/vorschau.png)

## Installation

1. **Einstellungen > Marketplace** öffnen und oben rechts **Über Link hinzufügen** wählen. In Home Assistant 2026.10 heißt der Marketplace noch HACS.
2. `https://github.com/Kai71191/Gartenplan` einfügen und hinzufügen.
3. „Gartenplan“ installieren und Home Assistant neu starten.
4. **Einstellungen > Geräte & Dienste > Integration hinzufügen** öffnen und „Gartenplan“ auswählen.

Von Hand geht es auch: den Ordner `custom_components/gartenplan` nach `/config/custom_components/` kopieren und neu starten.

Termine, eigene Einträge und Änderungen bleiben bei jedem Update erhalten.

## Einrichtung

| Feld | Wofür |
|:--|:--|
| Außentemperatur | Löst Einräumen, Frostschutz und Ausräumen aus. |
| Wetter für die Vorhersage | Warnt bis zu zwei Nächte vor dem Frost. |
| Temperatur im Winterquartier | Warnt, wenn es den Töpfen in Garage oder Nebengebäude zu kalt oder zu warm wird. |
| Push an | Handys oder andere Empfänger. Ohne Auswahl erscheint die Erinnerung in Home Assistant. |
| Uhrzeit der Erinnerung | Tägliche Erinnerung, wenn etwas fällig ist. |

Alles ist freiwillig und lässt sich später über das Zahnrad ändern. Ohne Sensor und Wetter kommen Temperaturaufgaben am spätesten Datum ihres Zeitfensters.

Danach fragt die Einrichtung, welche Töpfe gerade drinnen stehen.

## Bedienung

**Seitenleiste „Gartenplan“**

- **Fällig:** was heute dran ist, mit Anleitung und betroffenen Pflanzen. Abhaken oder auf morgen oder in drei Tagen legen.
- **Monat:** ein Monat nach dem anderen zum Durchschalten, bis zu zwölf Monate voraus. Hier legst du auch neue Aufgaben an.
- **Pflanzen:** wo die Töpfe stehen (draußen, Quartier, Haus), alle Pflanzen mit kurzer Erklärung der Sorte und ihren Aufgaben. Hier kommen neue Pflanzen dazu.

Abgehaktes verschwindet aus der Liste. Einmalige Aufgaben wie der Rosenschnitt kommen im nächsten Jahr wieder, Serien wie Gießen und Düngen nach ihrem Abstand. Ein versehentlicher Haken lässt sich im Monat unter „Erledigt“ zurücknehmen.

Jede Aufgabe lässt sich bearbeiten (Stift) und löschen (Papierkorb). Beim Löschen wählst du, ob nur dieser Termin oder die ganze Aufgabe wegfällt. Gelöschte mitgelieferte Aufgaben stehen unten im Monat unter „Gelöschte Aufgaben“ und lassen sich zurückholen.

**Karte fürs Dashboard**

```yaml
type: custom:gartenplan-card
ansicht: faellig   # oder: alles
title: Garten
```

**Entitäten**

| Entität | Inhalt |
|:--|:--|
| `todo.gartenplan_aufgaben` | Fällige Aufgaben. Eigene Einträge sind möglich. |
| `calendar.gartenplan_kalender` | Alle geplanten Termine |
| `sensor.gartenplan_fallige_aufgaben` | Anzahl |
| `sensor.gartenplan_nachste_aufgabe` | Titel, Datum als Attribut |
| `switch.gartenplan_…_im_winterquartier` | Je Topf: steht drinnen |
| `binary_sensor.gartenplan_winterquartier_zu_kalt` | Nur mit Sensor im Quartier. Passt als Auslöser für einen Frostwächter. |

## So entstehen die Termine

- Jede Aufgabe hat ein Zeitfenster. Darin sucht die Integration einen freien Tag, lange Arbeiten möglichst samstags. Obergrenze, freie Wochentage und Feiertage stehen unter **Verteilung der Aufgaben**.
- Einmal vergebene Termine bleiben stehen, auch nach einem Neustart. Nur geänderte Aufgaben werden neu eingeplant.
- Wiederkehrende Aufgaben zählen ab dem Tag, an dem du sie abhakst.
- Schnitt- und Gießaufgaben warten bei Frost. Danach verteilen sie sich wieder auf mehrere Tage.
- Was zwei Wochen nach seinem Zeitfenster noch offen ist, verfällt. Ein Rebschnitt im April wäre falsch.

## Temperatur

| Auslöser | Bedeutung |
|:--|:--|
| Nachts kälter als | Außensensor oder Vorhersage der nächsten 48 Stunden erreicht die Grenze. |
| 7 Nächte wärmer als | Tiefstwerte zwischen 18 und 9 Uhr, sieben Nächte in Folge. Eine Nacht ohne Messung zählt nicht. |
| Tagsüber wärmer als | Tageshöchstwert, gemessen oder vorhergesagt. |

Vorgaben für das Einräumen: Limette und Bougainvillea bei 7 °C, Zitrone, Palmen und Palmfarn bei 2 °C, Oleander und Olive bei −3 °C, Eukalyptus und Hanfpalme bei −6 °C. Die Grenzen sind Erfahrungswerte mit etwas Reserve und lassen sich je Aufgabe ändern.

Frostwarnungen kommen sofort, zwischen der eingestellten Uhrzeit und 22 Uhr. Alles andere wartet auf die tägliche Erinnerung.

**Ein unbeheiztes Winterquartier kann durchfrieren.** Ein Sensor dort und ein Frostwächter sind für Zitrone, Palmen und Bougainvillea zu empfehlen. Limette und Palmfarn überwintern besser im Haus.

## Gespeicherte Daten

Geschrieben wird nur bei Änderungen, dazu einmal täglich der Tiefstwert der Nacht. Beim Entfernen der Integration werden die Daten gelöscht.

## Entwicklung

```bash
pip install pytest-homeassistant-custom-component
pytest
```

Pflanzen und Aufgaben stehen in [`katalog.yaml`](custom_components/gartenplan/katalog.yaml).
