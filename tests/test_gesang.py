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


def bearbeiten(gesang, tmp_path, ton, *, preset=None, setze=None, fehler=None, protokoll=False, name="ein"):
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
    assert np.all(np.isfinite(aus)) and rms_db(aus) > -40          # der Kanal läuft weiter, nur ohne EQ


def test_fallback_drei_fehler_dann_clean(gesang, tmp_path):
    ton = sinus(300, 1.0, -18)
    aus, m = bearbeiten(gesang, tmp_path, ton, preset="Lead-Gesang Frau", fehler="eq,komp,deesser", name="f3")
    assert m["zustand"] == "clean_fehler"
    # danach kommt der Eingang unbearbeitet heraus (nur gegen Übersteuern gesichert)
    assert np.allclose(aus[RATE // 2:], ton[RATE // 2:], atol=1e-6)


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
    alles = {"tonhoehe_an": True, "tonhoehe_staerke": 0.8}
    start = time.perf_counter()
    bearbeiten(gesang, tmp_path, stimme, preset="Lead-Gesang Frau", setze=alles, name="cpu")
    dauer = time.perf_counter() - start
    # 10 s Ton (mit Laden/Speichern) unter 1,5 s, also unter 15 % pro Kanal. Die Bau-Rechner bei GitHub (CI) sind
    # langsame, geteilte Maschinen: dort nur grob prüfen.
    assert dauer < (4.0 if os.environ.get("CI") else 1.5), dauer
