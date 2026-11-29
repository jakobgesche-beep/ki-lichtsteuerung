"""Logbuch: keine Flut gleicher Meldungen, begrenzte Größe."""
import logging

from lichtsteuerung import logdrossel


def _logger(tmp_path, uhr):
    log = logging.getLogger("test.drossel")
    log.handlers.clear()
    log.propagate = False
    griff = logging.FileHandler(tmp_path / "log.txt", encoding="utf-8")
    griff.addFilter(logdrossel.Drossel(fenster_s=60, hoechstens=5, uhr=uhr))
    log.addHandler(griff)
    log.setLevel(logging.INFO)
    return log, griff


def test_fehler_im_bild_takt_flutet_das_logbuch_nicht(tmp_path):
    zeit = [0.0]
    log, griff = _logger(tmp_path, lambda: zeit[0])

    def bild_bauen(i):                          # immer dieselbe Stelle im Programm
        try:
            raise ValueError(f"kaputt {i}")
        except ValueError:
            log.exception("Bild konnte nicht gebaut werden")

    for i in range(2400):                       # eine Minute lang 40 Fehler pro Sekunde
        zeit[0] = i / 40
        bild_bauen(i)
    zeit[0] = 61.0
    bild_bauen(2400)
    log.info("Etwas anderes")                   # andere Stelle: kommt durch
    griff.flush()
    text = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert text.count("Bild konnte nicht gebaut werden") == 6
    assert "davor 2395× dieselbe Meldung unterdrückt" in text
    assert "Etwas anderes" in text


def test_kurze_folge_kommt_ganz_an(tmp_path):
    """Zwei iPads verbinden sich kurz nacheinander: beide Zeilen stehen im Logbuch."""
    log, griff = _logger(tmp_path, lambda: 0.0)
    for name in ("iPad Licht", "iPad Ton", "Handy"):
        log.info("iPad-Pult: „%s“ verbunden", name)
    griff.flush()
    text = (tmp_path / "log.txt").read_text(encoding="utf-8")
    assert all(n in text for n in ("iPad Licht", "iPad Ton", "Handy"))


def test_einrichten_rolliert(tmp_path, monkeypatch):
    monkeypatch.setattr(logdrossel, "GROESSE", 2000)
    wurzel = logging.getLogger()
    vorher = list(wurzel.handlers), wurzel.level
    griff = logdrossel.einrichten(tmp_path / "logbuch.txt")
    griff.filters.clear()                       # hier nur das Rollieren prüfen
    try:
        for i in range(400):
            logging.getLogger(f"stelle{i}").warning("Zeile %d mit etwas Text, damit die Datei voll wird", i)
    finally:
        wurzel.removeHandler(griff)
        griff.close()
        wurzel.setLevel(vorher[1])
    dateien = sorted(p.name for p in tmp_path.iterdir())
    assert dateien == ["logbuch.txt", "logbuch.txt.1", "logbuch.txt.2"]
    assert all((tmp_path / d).stat().st_size <= 2200 for d in dateien)
