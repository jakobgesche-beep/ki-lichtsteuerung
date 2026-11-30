"""Gesang (eigener Kanal-Prozessor, Swift): gemessen über den Datei-Modus mit künstlichen Signalen.

Nur auf dem Mac mit Swift (Command Line Tools). Ist Gesang noch nicht gebaut, baut der Test es (gesang/bauen.sh).
Gemessen wird, was man nicht hören muss: Frequenzgang gegen die Formel, Kompressor-Kennlinie, Limiter-Decke,
Fallback, Tonhöhe, Verzögerung. Ob es gut klingt, entscheidet am Ende das Ohr.
"""
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sf = pytest.importorskip("soundfile")

PROJEKT = Path(__file__).resolve().parent.parent
GESANG = PROJEKT / "gesang" / "build" / "Gesang"
RATE = 48000

pytestmark = pytest.mark.skipif(sys.platform != "darwin" or shutil.which("swiftc") is None,
                                reason="Gesang gibt es nur auf dem Mac (braucht swiftc)")


@pytest.fixture(scope="module")
def gesang():
    quellen = list((PROJEKT / "gesang" / "Sources").glob("*.swift"))
    if not GESANG.exists() or any(q.stat().st_mtime > GESANG.stat().st_mtime for q in quellen):
        subprocess.run([str(PROJEKT / "gesang" / "bauen.sh")], check=True, capture_output=True, timeout=600)
    return GESANG


def bearbeiten(gesang, tmp_path, ton, *, preset=None, setze=None, fehler=None, protokoll=False, name="ein", puffer=None,
               extra=()):
    ein, aus = tmp_path / f"{name}.wav", tmp_path / f"{name}-aus.wav"
    sf.write(ein, ton.astype(np.float32), RATE, subtype="FLOAT")
    befehl = [str(gesang), "--datei", str(ein), str(aus)]
    if preset:
        befehl += ["--preset", preset]
    if setze:
        befehl += ["--setze", json.dumps(setze)]
    if fehler:
        befehl += ["--fehler", fehler]
    if protokoll:
        befehl += ["--protokoll", str(tmp_path / f"{name}.csv")]
    if puffer:
        befehl += ["--puffer", str(puffer)]
    befehl += list(extra)
    r = subprocess.run(befehl, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    messung = json.loads(r.stdout.strip().splitlines()[-1])
    daten, rate = sf.read(aus, dtype="float32")
    assert rate == RATE and len(daten) == len(ton)
    return daten, messung


def sinus(hz, sekunden=1.0, db=-20.0):
    t = np.arange(int(RATE * sekunden)) / RATE
    return (10 ** (db / 20) * math.sqrt(2) * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x.astype(np.float64)))) + 1e-12)


FLACH = {"lowcut_an": False, "highcut_an": False, "komp_an": False, "deesser_an": False, "tonhoehe_an": False,
         "baender": [{"art": "glocke", "hz": 1000, "db": 0, "q": 1}] * 6}


def rbj_glocke_db(f, f0, db, q, rate=RATE):
    """Betrag des Glocken-Filters nach dem Audio EQ Cookbook, wie in Kette.swift."""
    a = 10 ** (db / 40)
    w0 = 2 * np.pi * f0 / rate
    alpha = np.sin(w0) / (2 * q)
    b = [1 + alpha * a, -2 * np.cos(w0), 1 - alpha * a]
    aa = [1 + alpha / a, -2 * np.cos(w0), 1 - alpha / a]
    z = np.exp(-1j * 2 * np.pi * f / rate)
    h = (b[0] + b[1] * z + b[2] * z * z) / (aa[0] + aa[1] * z + aa[2] * z * z)
    return 20 * np.log10(abs(h))


def test_flach_ist_durchgang_mit_kleiner_verzoegerung(gesang, tmp_path):
    impuls = np.zeros(RATE // 2, np.float32)
    impuls[1000] = 0.5
    aus, m = bearbeiten(gesang, tmp_path, impuls, setze=FLACH)
    spitze = int(np.argmax(np.abs(aus)))
    assert spitze - 1000 == m["limiter_vorausschau_proben"] == 71       # nur die Limiter-Vorausschau (1,5 ms)
    assert abs(aus[spitze] - 0.5) < 0.01
    assert m["zustand"] == "ok" and m["fehler"] == 0


@pytest.mark.parametrize("f", [250, 1000, 3500, 8000])
def test_eq_baender_folgen_der_formel(gesang, tmp_path, f):
    baender = [{"art": "glocke", "hz": 3500, "db": 6, "q": 1.0}] + [{"art": "glocke", "hz": 1000, "db": 0, "q": 1}] * 5
    ein = sinus(f, 1.0)
    aus, _ = bearbeiten(gesang, tmp_path, ein, setze={**FLACH, "baender": baender}, name=f"eq{f}")
    gemessen = rms_db(aus[RATE // 4:]) - rms_db(ein[RATE // 4:])
    assert abs(gemessen - rbj_glocke_db(f, 3500, 6, 1.0)) < 0.5


def test_sechs_baender_wirken_zusammen(gesang, tmp_path):
    baender = [{"art": "tief", "hz": 120, "db": 3, "q": 0.7}, {"art": "glocke", "hz": 300, "db": -4, "q": 1},
               {"art": "glocke", "hz": 1000, "db": 2, "q": 1}, {"art": "glocke", "hz": 3000, "db": 4, "q": 1.4},
               {"art": "glocke", "hz": 6000, "db": -3, "q": 2}, {"art": "hoch", "hz": 10000, "db": 3, "q": 0.7}]
    for f, erwartet_min, erwartet_max in ((300, -5, -2.5), (3000, 3, 5.5)):
        ein = sinus(f, 0.8)
        aus, _ = bearbeiten(gesang, tmp_path, ein, setze={**FLACH, "baender": baender}, name=f"sechs{f}")
        g = rms_db(aus[RATE // 4:]) - rms_db(ein[RATE // 4:])
        assert erwartet_min <= g <= erwartet_max, (f, g)


def test_low_cut_und_high_cut_steilheit(gesang, tmp_path):
    lc = {**FLACH, "lowcut_an": True, "lowcut_hz": 100, "lowcut_steil": 24}
    tief, _ = bearbeiten(gesang, tmp_path, sinus(50), setze=lc, name="lc50")
    mitte, _ = bearbeiten(gesang, tmp_path, sinus(800), setze=lc, name="lc800")
    assert rms_db(tief[RATE // 2:]) - rms_db(sinus(50)[RATE // 2:]) < -21          # 24 dB/Okt: eine Oktave tiefer ≈ −24 dB
    assert abs(rms_db(mitte[RATE // 4:]) - rms_db(sinus(800)[RATE // 4:])) < 0.3
    hc = {**FLACH, "highcut_an": True, "highcut_hz": 4000}
    hoch, _ = bearbeiten(gesang, tmp_path, sinus(8000), setze=hc, name="hc8k")
    assert rms_db(hoch[RATE // 4:]) - rms_db(sinus(8000)[RATE // 4:]) < -21


def test_kompressor_kennlinie(gesang, tmp_path):
    komp = {**FLACH, "komp_an": True, "komp_schwelle_db": -20, "komp_verhaeltnis": 4, "komp_attack_ms": 1,
            "komp_release_ms": 80, "komp_aufholen_db": 0}
    laut = sinus(1000, 1.0, db=-13)                    # Spitze bei −10 dBFS: 10 dB über der Schwelle
    aus, m = bearbeiten(gesang, tmp_path, laut, setze=komp, name="komp")
    spitze_db = 20 * np.log10(np.max(np.abs(aus[RATE // 2:])))
    assert -18.5 <= spitze_db <= -16.5                 # −20 + 10/4 = −17,5 dBFS
    assert m["komp_min_db"] < -6
    leise = sinus(1000, 1.0, db=-35)                   # unter der Schwelle: fast unverändert
    aus_leise, _ = bearbeiten(gesang, tmp_path, leise, setze=komp, name="komp_leise")
    assert abs(rms_db(aus_leise[RATE // 2:]) - rms_db(leise[RATE // 2:])) < 0.5


def test_de_esser_nimmt_s_laute_und_laesst_vokale(gesang, tmp_path):
    rng = np.random.default_rng(1)
    vokal = sinus(220, 1.0, db=-18) + sinus(440, 1.0, db=-24)
    rauschen = rng.standard_normal(RATE).astype(np.float32) * 0.15
    s_laut = np.convolve(rauschen, [1, -1], mode="same").astype(np.float32)      # Höhen betont wie ein „S“
    de = {**FLACH, "deesser_an": True, "deesser_hz": 6000, "deesser_schwelle_db": -30, "deesser_max_db": 8}
    aus_s, m = bearbeiten(gesang, tmp_path, s_laut, setze=de, name="s")
    aus_v, _ = bearbeiten(gesang, tmp_path, vokal, setze=de, name="vokal")
    assert rms_db(aus_s[RATE // 4:]) - rms_db(s_laut[RATE // 4:]) < -3
    assert abs(rms_db(aus_v[RATE // 4:]) - rms_db(vokal[RATE // 4:])) < 0.5
    assert m["deesser_min_db"] < -3


def test_limiter_laesst_nichts_ueber_die_decke(gesang, tmp_path):
    zu_laut = sinus(500, 1.0, db=3) * 2               # weit über 0 dBFS
    aus, m = bearbeiten(gesang, tmp_path, zu_laut, setze={**FLACH, "limiter_db": -1}, name="lim")
    assert np.max(np.abs(aus)) <= 10 ** (-1 / 20) + 1e-4
    assert m["limiter_min_db"] < -6


def test_alle_presets_laufen_sauber(gesang, tmp_path):
    rng = np.random.default_rng(2)
    ton = (sinus(196, 1.5, -16) + sinus(392, 1.5, -24) + rng.standard_normal(int(RATE * 1.5)).astype(np.float32) * 0.02)
    namen = ["Lead-Gesang Frau", "Lead-Gesang Mann", "Chor / Background", "Sprache / Rednerpult", "Akustikgitarre",
             "E-Gitarre (Amp-Mikro)", "Bass (DI)", "Keyboard / Piano", "Bassdrum", "Snare", "Overheads / Becken",
             "Bläser", "Neutral"]
    for i, name in enumerate(namen):
        aus, m = bearbeiten(gesang, tmp_path, ton, preset=name, name=f"preset{i}")
        assert np.all(np.isfinite(aus)) and np.max(np.abs(aus)) <= 0.9, name
        assert m["zustand"] == "ok" and m["fehler"] == 0, (name, m)
        assert -40 < rms_db(aus) < -5, name                # hörbar, nicht kaputt laut oder still


def test_fallback_station_wird_ausgelassen(gesang, tmp_path):
    ton = sinus(300, 1.0, -18)
    aus, m = bearbeiten(gesang, tmp_path, ton, preset="Lead-Gesang Frau", fehler="eq", name="f1")
    assert m["zustand"] == "ausgelassen" and m["ausgelassen"] == ["EQ"] and m["fehler"] == 1
    assert m["gruende"] == {"EQ": "rechnete Unsinn"}
    assert np.all(np.isfinite(aus)) and rms_db(aus) > -40          # der Kanal läuft weiter, nur ohne EQ


def test_fallback_drei_fehler_dann_clean(gesang, tmp_path):
    ton = sinus(300, 1.0, -18)
    aus, m = bearbeiten(gesang, tmp_path, ton, preset="Lead-Gesang Frau", fehler="eq,komp,deesser", name="f3")
    assert m["zustand"] == "clean_fehler"
    # danach kommt der Eingang unbearbeitet heraus (nur gegen Übersteuern gesichert)
    assert np.allclose(aus[RATE // 2:], ton[RATE // 2:], atol=1e-6)


def test_station_die_gleichspannung_erzeugt_wird_ausgelassen(gesang, tmp_path):
    """Eine Station hängt fest und gibt nur noch +0,3 aus: Das fällt nach 0,3 s auf, sie wird ausgelassen."""
    ton = sinus(300, 1.5, -18)
    aus, m = bearbeiten(gesang, tmp_path, ton, preset="Lead-Gesang Frau", extra=["--fehler-gleichspannung", "komp"], name="dc")
    assert m["zustand"] == "ausgelassen" and m["ausgelassen"] == ["Kompressor"] and m["fehler"] == 1
    assert m["gruende"] == {"Kompressor": "Gleichspannung"}
    ende = aus[RATE:]
    assert abs(float(np.mean(ende))) < 0.01 and rms_db(ende) > -40           # wieder Ton statt Gleichspannung


def test_kuhschwanz_mit_hoher_steilheit_rechnet_sauber(gesang, tmp_path):
    """Früher: Kuhschwanz (Shelf) mit ±12…18 dB und Q ≥ 3 rechnete Unsinn (Wurzel aus negativer Zahl) → EQ ausgelassen."""
    ton = sinus(300, 1.0, -20)
    for art, hz in [("tief", 200), ("hoch", 5000)]:
        for db in [18, -18]:
            b = [{"art": art, "hz": hz, "db": db, "q": 10}] + FLACH["baender"][1:]
            aus, m = bearbeiten(gesang, tmp_path, ton, setze={**FLACH, "baender": b}, name="shelf")
            assert m["zustand"] == "ok" and m["fehler"] == 0 and np.all(np.isfinite(aus)), (art, db, m)


def test_viel_verstaerkung_ist_laut_aber_kein_fehler(gesang, tmp_path):
    """+30 dB Eingang und +18 dB EQ: sehr laut, aber die Kette rechnet richtig – der Limiter fängt es, nichts wird ausgelassen."""
    ton = sinus(1000, 1.0, -6)
    b = [{"art": "glocke", "hz": 1000, "db": 18, "q": 1}] + FLACH["baender"][1:]
    aus, m = bearbeiten(gesang, tmp_path, ton, setze={**FLACH, "baender": b, "eingang_db": 30}, name="laut")
    assert m["zustand"] == "ok" and m["fehler"] == 0, m
    assert np.max(np.abs(aus)) <= 0.9


def test_uebersteuerter_eingang_wird_erkannt(gesang, tmp_path):
    """Kommt vom X32 schon 0 dBFS an (Preamp übersteuert), zeigt Gesang das – leise Signale nicht."""
    _, m = bearbeiten(gesang, tmp_path, sinus(300, 1.0, -6), preset="Neutral", name="normal")
    assert m["uebersteuert"] is False
    voll = (np.clip(1.3 * np.sin(2 * np.pi * 300 * np.arange(RATE) / RATE), -1, 1)).astype(np.float32)
    _, m = bearbeiten(gesang, tmp_path, voll, preset="Neutral", name="voll")
    assert m["uebersteuert"] is True


def _tiefe_laute_signale():
    """Echte Signale, die lange auf einer Seite bleiben (früher Fehlalarm: „Eingang ausgelassen“, bei 32er-Puffer CLEAN)."""
    rng = np.random.default_rng(1)

    def plopps(dauer_ms, amp):                       # „P“ ins Gesangsmikro: einseitiger Druckstoß
        n = int(RATE * dauer_ms / 1000)
        stoss = amp * np.sin(np.pi * np.arange(n) / n) ** 2
        x = np.zeros(int(RATE * 4.5))
        for k in range(3):
            x[int(RATE * (0.2 + 1.5 * k)):int(RATE * (0.2 + 1.5 * k)) + n] += stoss
        return x + 0.002 * rng.standard_normal(len(x))

    t = np.arange(int(RATE * 2.0)) / RATE
    kick = np.zeros(int(RATE * 2.0))
    for k in range(4):
        tt = np.arange(int(RATE * 0.25)) / RATE
        f = 50 + 100 * np.exp(-tt * 40)
        kick[k * RATE // 2:k * RATE // 2 + len(tt)] += 0.9 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-tt * 12)
    rumpeln = np.convolve(rng.standard_normal(int(RATE * 3)), np.ones(2400) / 2400, mode="same")
    return {
        "Plopp 60 ms": plopps(60, 0.6), "Plopp 120 ms": plopps(120, 0.9),
        "Bass 31 Hz (5-Saiter)": 0.7 * np.sin(2 * np.pi * 30.9 * t),
        "Synth-Rechteck 33 Hz": 0.5 * np.sign(np.sin(2 * np.pi * 32.7 * t)),
        "Bassdrum": kick, "Wind/Rumpeln": 0.8 * rumpeln / np.max(np.abs(rumpeln)),
        "Gleichspannung am Eingang": np.full(RATE, 0.1),
    }


@pytest.mark.parametrize("puffer", [32, 64, 128])
def test_kein_fehlalarm_bei_tiefen_lauten_signalen(gesang, tmp_path, puffer):
    for name, ton in _tiefe_laute_signale().items():
        for preset in ["Lead-Gesang Mann", "Bass (DI)", "Bassdrum", "Neutral"]:
            aus, m = bearbeiten(gesang, tmp_path, ton.astype(np.float32), preset=preset, puffer=puffer, name="tief")
            assert m["zustand"] == "ok" and m["fehler"] == 0, (name, preset, puffer, m["ausgelassen"])
            assert np.all(np.isfinite(aus)) and np.max(np.abs(aus)) <= 0.9


def _hochpass(x, ab=6000.0):
    """Nur die Höhen über ~6 kHz (dort hat der Testton nichts – was dort auftaucht, ist ein Knacks)."""
    spektrum = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    spektrum *= np.clip((f - ab * 0.8) / (ab * 0.2), 0, 1)
    return np.fft.irfft(spektrum, len(x))


@pytest.mark.parametrize("name,vorher,aenderung", [
    ("Clean an", {"baender": [{"art": "glocke", "hz": 220, "db": 6, "q": 1}]}, {"clean": True}),      # früher −18 dB
    ("Clean aus", {"clean": True, "baender": [{"art": "glocke", "hz": 220, "db": 6, "q": 1}]}, {"clean": False}),
    ("Kompressor an", {"komp_schwelle_db": -22, "komp_verhaeltnis": 4, "komp_aufholen_db": 6}, {"komp_an": True}),
    ("Eingang +6 dB", {}, {"eingang_db": 6}),
    ("Ausgang −6 dB", {}, {"ausgang_db": -6}),
    ("High-Cut an", {"highcut_hz": 8000}, {"highcut_an": True}),
    ("Tonhöhe an", {}, {"tonhoehe_an": True}),
    ("Tonhöhe aus", {"tonhoehe_an": True}, {"tonhoehe_an": False}),
    ("Stumm an", {}, {"stumm": True}),
    ("Effekte aus", {}, {"bypass": True}),
    ("Preset wechseln", {}, {"preset": "Lead-Gesang Frau"}),
    ("Preset zurück auf Neutral", {"preset_vorher": "Lead-Gesang Frau"}, {"preset": "Neutral"}),      # früher −31 dB
    ("EQ-Band aus", {"baender": [{"art": "glocke", "hz": 250, "db": 9, "q": 1}]}, {"baender": [{"art": "glocke", "hz": 250, "db": 9, "q": 1, "an": False}]}),
    ("EQ großer Sprung auf dem Ton", {}, {"baender": [{"art": "glocke", "hz": 220, "db": 12, "q": 2}]}),
    ("Low-Cut 80 → 200 Hz", {"lowcut_an": True, "lowcut_hz": 80}, {"lowcut_hz": 200}),
    ("Hall an", {"hall_mix": 0.4}, {"hall_an": True}),
    ("Hall aus", {"hall_an": True, "hall_mix": 0.4}, {"hall_an": False}),
    ("Hall-Zeit verstellen", {"hall_an": True}, {"hall_zeit_s": 4.0}),
    ("Echo an", {"echo_mix": 0.4}, {"echo_an": True}),
    ("Echo aus", {"echo_an": True, "echo_mix": 0.4}, {"echo_an": False}),
    ("Echo-Zeit verstellen", {"echo_an": True}, {"echo_ms": 600}),
])
def test_umschalten_im_laufenden_ton_knackt_nicht(gesang, tmp_path, name, vorher, aenderung):
    """Live umgestellt (Knopf am Handy): Der Übergang darf keinen hörbaren Knacks machen (Höhen-Spitze < −55 dBFS)."""
    t = np.arange(int(RATE * 2)) / RATE
    vib = 2 ** ((10 / 1200) * np.sin(2 * np.pi * 5 * t))
    phase = 2 * np.pi * np.cumsum(220 * vib) / RATE
    stimme = sum(np.sin(k * phase) / k for k in range(1, 9))
    stimme = (stimme / np.max(np.abs(stimme)) * 0.25).astype(np.float32)
    vorher = dict(vorher)
    preset_vorher = vorher.pop("preset_vorher", None)
    basis = {**FLACH, **vorher}
    basis["baender"] = (vorher.get("baender", []) + FLACH["baender"])[:6]
    if "baender" in aenderung:
        aenderung = {**aenderung, "baender": (aenderung["baender"] + FLACH["baender"])[:6]}
    aus, m = bearbeiten(gesang, tmp_path, stimme, setze=None if preset_vorher else basis, preset=preset_vorher,
                        extra=["--aenderung", "1.0:" + json.dumps(aenderung)], name="knack")
    hoehen = np.abs(_hochpass(aus.astype(np.float64)))
    knacks = 20 * np.log10(hoehen[int(0.995 * RATE):int(1.06 * RATE)].max() + 1e-12)
    assert knacks < -55, f"{name}: Knacks {knacks:.1f} dBFS"
    assert m["fehler"] == 0


def harmonisch(hz, sekunden, db=-18.0):
    """Eine künstliche Stimme: Grundton mit Obertönen (Amplitude 1/k) und leichtem Vibrato (±10 Cent, 5 Hz)."""
    t = np.arange(int(RATE * sekunden)) / RATE
    vibrato = 2 ** ((10 / 1200) * np.sin(2 * np.pi * 5 * t))
    phase = 2 * np.pi * np.cumsum(hz * vibrato) / RATE
    x = sum(np.sin(k * phase) / k for k in range(1, 11))
    return (x / np.max(np.abs(x)) * 10 ** (db / 20) * 1.4).astype(np.float32)


def grundton(x):
    """Unabhängige Messung: Autokorrelation über das ganze Stück."""
    x = x - np.mean(x)
    n = len(x)
    spektrum = np.fft.rfft(x, 2 * n)
    ak = np.fft.irfft(spektrum * np.conj(spektrum))[:n]
    lo, hi = int(RATE / 600), int(RATE / 80)
    tau = lo + int(np.argmax(ak[lo:hi]))
    if 1 <= tau < n - 1:
        a, b, c = ak[tau - 1], ak[tau], ak[tau + 1]
        tau = tau + 0.5 * (a - c) / (a - 2 * b + c)
    return RATE / tau


def test_tonhoehe_zieht_auf_den_naechsten_ton(gesang, tmp_path):
    stimme = harmonisch(224.0, 2.5)                    # A3 = 220 Hz, gesungen 31 Cent zu hoch
    th = {**FLACH, "tonhoehe_an": True, "tonhoehe_staerke": 1.0, "tonhoehe_tempo_ms": 0, "tonhoehe_skala": "chromatisch"}
    aus, m = bearbeiten(gesang, tmp_path, stimme, setze=th, name="ton")
    ende = aus[int(RATE * 1.0):]
    gemessen = grundton(ende)
    cent = 1200 * math.log2(gemessen / 220.0)
    assert abs(cent) < 15, (gemessen, cent)
    assert abs(rms_db(ende) - rms_db(stimme[int(RATE * 1.0):])) < 1.5        # Lautstärke bleibt
    assert np.all(np.isfinite(aus)) and m["fehler"] == 0
    assert m["verzoegerung_max_proben"] < RATE * 0.02                         # unter 20 ms


def test_tonhoehe_ohne_staerke_veraendert_nichts(gesang, tmp_path):
    stimme = harmonisch(224.0, 2.0)
    th = {**FLACH, "tonhoehe_an": True, "tonhoehe_staerke": 0.0, "tonhoehe_tempo_ms": 0}
    aus, _ = bearbeiten(gesang, tmp_path, stimme, setze=th, name="ton0")
    assert abs(1200 * math.log2(grundton(aus[RATE:]) / 224.0)) < 10


def test_rechenzeit_mit_allem_an(gesang, tmp_path):
    import time
    stimme = harmonisch(200.0, 10.0)
    alles = {"tonhoehe_an": True, "tonhoehe_staerke": 0.8, "hall_an": True, "echo_an": True}
    start = time.perf_counter()
    bearbeiten(gesang, tmp_path, stimme, preset="Lead-Gesang Frau", setze=alles, name="cpu")
    dauer = time.perf_counter() - start
    # 10 s Ton (mit Laden/Speichern) unter 1,5 s, also unter 15 % pro Kanal. Die Bau-Rechner bei GitHub (CI) sind
    # langsame, geteilte Maschinen: dort nur grob prüfen.
    assert dauer < (4.0 if os.environ.get("CI") else 1.5), dauer


# --- Hall und Echo -----------------------------------------------------------------------------------------------

def _abfall_rt60(y, ab_s):
    """Nachhallzeit aus dem Abfall der Pegelkurve (50-ms-Fenster, Gerade zwischen −5 und −35 dB)."""
    w = int(0.05 * RATE)
    kurve = [rms_db(y[k:k + w]) for k in range(int(ab_s * RATE), len(y) - w, w)]
    t = np.arange(len(kurve)) * 0.05
    teil = [(a, b) for a, b in zip(t, kurve) if kurve[0] - 35 < b < kurve[0] - 5]
    return -60 / np.polyfit([a for a, _ in teil], [b for _, b in teil], 1)[0]


@pytest.mark.parametrize("zeit", [0.8, 1.6, 3.0])
def test_hall_klingt_so_lange_wie_eingestellt(gesang, tmp_path, zeit):
    rng = np.random.default_rng(1)
    ton = np.zeros(RATE * 6, np.float32)
    ton[:int(0.2 * RATE)] = rng.normal(0, 0.1, int(0.2 * RATE))
    aus, m = bearbeiten(gesang, tmp_path, ton, setze={**FLACH, "hall_an": True, "hall_mix": 1.0, "hall_zeit_s": zeit}, name="hall")
    assert abs(_abfall_rt60(aus, 0.25) / zeit - 1) < 0.12
    assert -26 < rms_db(aus[int(0.25 * RATE):int(0.3 * RATE)]) < -16          # bei 100 % etwa so laut wie trocken (−20)
    assert m["fehler"] == 0 and np.all(np.isfinite(aus))


def test_hall_und_echo_verzoegern_den_gesang_nicht(gesang, tmp_path):
    """Parallel: Der trockene Gesang kommt genauso früh wie ohne (nur die Limiter-Vorausschau), Echo nach 350 ms."""
    impuls = np.zeros(RATE * 2, np.float32)
    impuls[1000] = 0.5
    aus, m = bearbeiten(gesang, tmp_path, impuls, setze={**FLACH, "hall_an": True, "echo_an": True, "echo_mix": 1.0}, name="parallel")
    assert int(np.argmax(np.abs(aus[:3000]))) - 1000 == 71 and abs(aus[1071] - 0.5) < 0.02
    echo = 1071 + int(0.35 * RATE)
    fenster = np.abs(aus[echo - 100:echo + 400])
    assert abs(int(np.argmax(fenster)) - 100) < 40 and fenster.max() > 0.1     # die Wiederholung (etwas weicher)
    assert m["verzoegerung_proben"] == 71


def test_hall_echo_am_anschlag_bleibt_heil(gesang, tmp_path):
    """Alles auf Anschlag (6 s Hall, viel Rückkopplung, 100 %) mit lautem Gesang: endlich, unter der Limiter-Decke."""
    stimme = harmonisch(220.0, 6.0, db=-6.0)
    alles = {"hall_an": True, "hall_mix": 1.0, "hall_zeit_s": 6.0, "hall_vor_ms": 100, "hall_daempfung": 0.0,
             "echo_an": True, "echo_mix": 1.0, "echo_rueckkopplung": 0.75, "echo_ms": 1200}
    aus, m = bearbeiten(gesang, tmp_path, stimme, preset="Lead-Gesang Frau", setze=alles, name="anschlag")
    assert np.all(np.isfinite(aus)) and np.max(np.abs(aus)) < 0.95 and m["fehler"] == 0
