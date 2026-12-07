"""Uji keandalan skor (backtest sederhana).

Pertanyaannya: setelah skor harian menunjukkan angka tertentu, bagaimana harga bergerak 5 dan 20 hari bursa sesudahnya?

Cara kerja:
- Data: harga harian di cache/ohlc (hasil pindai terakhir; tidak menarik data baru, tidak membaca folder portofolio).
- Untuk setiap aset dan setiap hari (setelah 200 bar pertama), skor dihitung HANYA dari data sampai hari itu
  (fungsi yang sama dengan garis skor 30 hari, wawasan._skor_pada), lalu dibandingkan dengan return 5 dan 20 hari
  sesudahnya.
- Hasil dikelompokkan per kelompok skor dan per pasar. "Selisih vs rata-rata" = return kelompok itu dikurangi
  return rata-rata semua hari di pasar yang sama, supaya tren pasar keseluruhan (mis. kripto yang turun setahun)
  tidak dikira kehebatan skor.

Sejak mesin 1.3.0 ada dua uji tambahan dari perhitungan yang sama:
- Per kategori sinyal (tren, momentum, pola chart, …): return 20 hari saat kategori itu bullish dikurangi saat
  bearish. Positif = kategori itu searah dengan hasil; sekitar nol atau negatif = tidak membantu di pasar itu.
- Rencana: saat rencana "Area beli" aktif dan harga di dalam areanya, mana yang lebih dulu terjadi dalam 40 bar:
  target 1 tersentuh atau close di bawah Stop. Saat rencana "Belum saatnya beli": mana lebih dulu dalam 40 bar,
  harga turun ke target turun 1 atau close di atas Konfirmasi naik.
- Sejak 1.4.0 rencana beli juga dihitung hasilnya dalam R (1R = jarak harga ke Stop): masuk di close hari itu,
  keluar di target 1, di close yang menembus Stop (bisa lebih dalam dari −1R bila ada gap), atau di close bar ke-40.
  Rata-rata R ini lebih jujur daripada persentase "target dulu" saja, karena rugi saat kena stop sering > 1R.
- Kesimpulan otomatis per pasar butuh cukup banyak aset (lihat ASET_MIN di tampilan).
- Skor beli 0–100 (wawasan.skor_beli: 1D + 1W resample harian + kekuatan relatif vs pembanding): return 20 hari
  per kelompok label 0–39 / 40–69 / 70–79 / 80–100, dan hasil rencana beli dalam R di tiap kelompok.

Keterbatasan (ditulis juga di hasil): sampel hanya aset yang pernah dipindai (bias pilihan), hari-hari saling
tumpang tindih (return 20 hari berurutan tidak independen), dan tanpa biaya transaksi. Anggap ini gambaran kasar,
bukan bukti statistik.

    python3 uji_skor.py            # tulis output/uji_skor.json dan cetak ringkasan

Mode semua saham IDX (4 Des 2026): memakai cache Pemindai IHSG (cache/ihsg/*.JK.csv, ±885 saham) sebagai ganti
44 aset portofolio, jadi bias pilihan jauh lebih kecil. Pada setiap hari hanya saham yang lolos saringan likuiditas
Pemindai IHSG pada hari itu (nilai transaksi rata-rata 20 hari, harga, hari aktif; preset di pengaturan.json →
ihsg_saringan) yang dihitung, supaya saham tidur tidak mengotori hasil. Biaya transaksi bawaan 0,4% pulang-pergi
(beli ±0,15% + jual ±0,25%) dipotong dari return dan hasil R. Hasil ditulis ke output/uji_skor_ihsg.json
(output/uji_skor.json milik tab Portofolio tidak disentuh).

    python3 uji_skor.py --ihsg                    # semua hari (±15–20 menit di Mac)
    python3 uji_skor.py --ihsg --tanpa-tumpang    # satu hari tiap 20 hari bursa per saham: return 20 hari tidak
                                                  # saling tumpang tindih (±1 menit; sampel lebih kecil)
    python3 uji_skor.py --ihsg --langkah 5 --biaya 0.3
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER))

import teknikal as tk  # noqa: E402
import wawasan as ws  # noqa: E402
import ta_engine as te  # noqa: E402

KELOMPOK_BELI = [("0–39", 0, 39), ("40–69", 40, 69), ("70–79", 70, 79), ("80–100", 80, 100)]  # = batas label
KELOMPOK = [("≤ −50", -101, -50), ("−49…−20", -49, -20), ("−19…19", -19, 19), ("20…49", 20, 49), ("≥ 50", 50, 101)]
HORISON = (5, 20)
KATEGORI = ("Tren", "Momentum", "Pola chart", "Trendline", "Candlestick", "Divergence", "Volume", "Breakout", "Lokasi")
AMBANG_KAT = 0.3      # |jumlah poin mentah kategori| di atas ini = kategori itu bullish / bearish hari itu
HORISON_RENCANA = 40  # bar
LEWATI = {"_JKSE", "_GSPC", "USDIDR_X"}  # pembanding & kurs, bukan aset
BIAYA_IDX = 0.4       # % pulang-pergi (beli ±0,15% + jual ±0,25%), bawaan mode --ihsg
# Diatur per proses lewat _atur() (ProcessPoolExecutor initializer): sumber data, langkah hari, biaya, saringan.
CFG = {"folder": None, "langkah": 1, "biaya": 0.0, "saringan": None}


def _atur(cfg: dict) -> None:
    CFG.update(cfg)


def _muat(nama_file: str, ticker: str):
    if CFG["folder"]:
        p = Path(CFG["folder"]) / f"{nama_file}.csv"
        if not p.exists():
            return None
        try:
            rows = [[float(x) for x in r.split(",")] for r in p.read_text().splitlines()[1:] if r.strip()]
        except ValueError:
            return None
        return te.to_bars(rows) if len(rows) >= 30 else None
    return tk.muat_cache(ticker)


def _lolos_saringan(c, v, i: int) -> bool:
    """Saringan likuiditas Pemindai IHSG, dihitung hanya dari data sampai hari i (tanpa data IDX harian)."""
    S = CFG["saringan"]
    if not S:
        return True
    a = max(0, i - 19)
    nilai20 = sum(float(c[j]) * float(v[j]) for j in range(a, i + 1)) / (i + 1 - a)
    aktif20 = sum(1 for j in range(a, i + 1) if v[j] > 0)
    return (float(c[i]) >= S.get("harga_min", 0) and aktif20 >= S.get("hari_aktif_min", 0)
            and nilai20 >= S.get("nilai_rata20_min", 0)
            and not (S.get("nilai_hari_ini_min") and float(c[i]) * float(v[i]) < S["nilai_hari_ini_min"]))


def _pasar(nama_file: str) -> str:
    if nama_file.endswith(".JK"):
        return "idx"
    if nama_file.endswith("-USD"):
        return "crypto"
    return "us"


def _satu(nama_file: str):
    ticker = nama_file.replace("_", "^", 1) if nama_file.startswith("_") else nama_file
    b = _muat(nama_file, ticker)
    if b is None or len(b["c"]) < 260:
        return nama_file, []
    pasar = _pasar(nama_file)
    ac = ws.acuan_untuk(ticker, pasar)
    ba = tk.muat_cache(ac[0]) if ac else None
    c, hi, lo, vol = b["c"], b["h"], b["l"], b["v"]
    biaya = CFG["biaya"] if pasar == "idx" else 0.0
    baris = []
    for i in range(200, len(c) - 1, max(1, CFG["langkah"])):
        if not _lolos_saringan(c, vol, i):
            continue
        bi = {k: v[: i + 1] for k, v in b.items()}
        try:
            a = te.analyze(bi, market=pasar, tf="1d")
        except Exception:  # noqa: BLE001
            continue
        try:
            bw = te.resample(bi, "1wk", pasar)
            aw = te.analyze(bw, market=pasar, tf="1wk") if len(bw["c"]) >= 30 else None
            rs = ws.kekuatan_relatif(bi, ba, ac[1]) if ba is not None else None
            sb = ws.skor_beli(a, aw, rs)["skor"]
        except Exception:  # noqa: BLE001
            sb = None
        r = {h: (float(c[i + h]) / float(c[i]) - 1) * 100 - biaya if i + h < len(c) else None for h in HORISON}
        kat = {}
        for x in a["signals"]:
            kat[x["cat"]] = kat.get(x["cat"], 0.0) + x["score"]
        baris.append((float(b["t"][i]), int(a["score"]), r[5], r[20], kat, _hasil_rencana(a, c, hi, lo, i, biaya), sb))
    return nama_file, baris


def _hasil_rencana(a: dict, c, hi, lo, i: int, biaya: float = 0.0):
    """("beli", "target"|"stop"|"belum", rr_rendah, hasil_R) · ("hindari", "turun"|"naik"|"belum", None, None) · None."""
    p, harga = a["plan"], float(c[i])
    akhir = min(len(c), i + 1 + HORISON_RENCANA)
    penuh = akhir - (i + 1) >= HORISON_RENCANA
    try:
        if p["bias"] == "long" and p["targets"]:
            z_lo, z_hi = p["entry_zone"]
            if not (z_lo <= harga <= z_hi * 1.005):
                return None  # hanya hari ketika harga memang di area beli
            stop, target = float(p["stop_loss"]), float(p["targets"][0])
            rr1 = (p.get("rr") or [None])[0]
            rendah = bool(rr1 is not None and rr1 < 1)
            risiko = harga - stop
            ongkos = harga * biaya / 100  # biaya pulang-pergi dalam rupiah per lembar
            R = (lambda keluar: (keluar - harga - ongkos) / risiko) if risiko > 0 else (lambda keluar: None)
            for j in range(i + 1, akhir):
                if c[j] < stop:
                    return ("beli", "stop", rendah, R(float(c[j])))
                if hi[j] >= target:
                    return ("beli", "target", rendah, R(target))
            return ("beli", "belum", rendah, R(float(c[akhir - 1]))) if penuh else None
        if p["bias"] == "short" and p["targets"]:
            naik, turun = float(p["stop_loss"]), float(p["targets"][0])
            for j in range(i + 1, akhir):
                if c[j] > naik:
                    return ("hindari", "naik", None, None)
                if lo[j] <= turun:
                    return ("hindari", "turun", None, None)
            return ("hindari", "belum", None, None) if penuh else None
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return None


def _uji_kategori(data: list, dasar: float) -> list[dict]:
    hasil = []
    for nama in KATEGORI:
        bull = [x[3] for x in data if x[3] is not None and x[4].get(nama, 0.0) > AMBANG_KAT]
        bear = [x[3] for x in data if x[3] is not None and x[4].get(nama, 0.0) < -AMBANG_KAT]
        baris = {"kategori": nama, "n_bull": len(bull), "n_bear": len(bear)}
        if bull:
            baris["bull"] = sum(bull) / len(bull) - dasar
        if bear:
            baris["bear"] = sum(bear) / len(bear) - dasar
        if len(bull) >= 100 and len(bear) >= 100:
            baris["beda"] = baris["bull"] - baris["bear"]
        hasil.append(baris)
    return hasil


def _uji_rencana(data: list) -> dict:
    def hitung(pilih, kunci):
        h = [r[5] for r in data if r[5] and pilih(r[5])]
        x = [y[1] for y in h]
        if not x:
            return {"n": 0}
        out = {"n": len(x), **{k: 100 * x.count(k) / len(x) for k in kunci}}
        rs = [y[3] for y in h if y[3] is not None]
        if rs:
            out["rata_r"] = sum(rs) / len(rs)  # hasil rata-rata per rencana, dalam R (sebelum biaya)
            out["median_r"] = sorted(rs)[len(rs) // 2]
            kena = [y[3] for y in h if y[1] == "stop" and y[3] is not None]
            if kena:
                out["rugi_stop_r"] = sum(kena) / len(kena)  # rata-rata rugi saat kena stop (−1 = tepat di stop)
        return out
    return {"beli": hitung(lambda h: h[0] == "beli", ("target", "stop", "belum")),
            "beli_rr_ok": hitung(lambda h: h[0] == "beli" and not h[2], ("target", "stop", "belum")),
            "beli_rr_rendah": hitung(lambda h: h[0] == "beli" and h[2], ("target", "stop", "belum")),
            "hindari": hitung(lambda h: h[0] == "hindari", ("turun", "naik", "belum"))}


def _ringkas(nilai: list[float]) -> dict:
    if not nilai:
        return {"n": 0}
    urut = sorted(nilai)
    return {"n": len(nilai), "rata": sum(nilai) / len(nilai), "median": urut[len(urut) // 2],
            "naik_pct": 100 * sum(1 for x in nilai if x > 0) / len(nilai)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Uji keandalan skor pada data lama (tanpa menarik data baru).")
    ap.add_argument("--ihsg", action="store_true", help="semua saham IDX dari cache Pemindai IHSG (cache/ihsg)")
    ap.add_argument("--langkah", type=int, default=None, help="ambil satu hari tiap N hari bursa (bawaan 1)")
    ap.add_argument("--tanpa-tumpang", action="store_true", help="= --langkah 20: return 20 hari tidak tumpang tindih")
    ap.add_argument("--biaya", type=float, default=None, help="biaya pulang-pergi saham IDX dalam %% (bawaan 0; --ihsg: 0,4)")
    ap.add_argument("--keluaran", default=None, help="nama berkas hasil di output/")
    args = ap.parse_args()
    langkah = args.langkah or (20 if args.tanpa_tumpang else 1)
    biaya = args.biaya if args.biaya is not None else (BIAYA_IDX if args.ihsg else 0.0)
    cfg = {"folder": None, "langkah": langkah, "biaya": biaya, "saringan": None}
    if args.ihsg:
        import pemindai as pm  # saringan likuiditas yang sama dengan Pemindai IHSG
        folder = FOLDER / "cache" / "ihsg"
        nama = sorted(p.stem for p in folder.glob("*.JK.csv"))
        cfg.update(folder=str(folder), saringan=pm.saringan(tk.muat_pengaturan()))
        keluaran = args.keluaran or "uji_skor_ihsg.json"
    else:
        nama = sorted(p.stem for p in (FOLDER / "cache" / "ohlc").glob("*.csv") if p.stem not in LEWATI)
        keluaran = args.keluaran or "uji_skor.json"
    _atur(cfg)
    print(f"{len(nama)} aset · langkah {langkah} hari · biaya {biaya:g}%" + (" · saringan Pemindai IHSG" if cfg["saringan"] else ""), flush=True)
    with ProcessPoolExecutor(initializer=_atur, initargs=(cfg,)) as ex:
        semua = dict(ex.map(_satu, nama, chunksize=4))
    hasil = {"dibuat": datetime.now(timezone.utc).isoformat(timespec="seconds"), "versi_mesin": te.VERSION,
             "aset": sum(1 for v in semua.values() if v), "pasar": {},
             "mode": "ihsg" if args.ihsg else "portofolio", "langkah": langkah, "biaya_pct": biaya}
    if cfg["saringan"]:
        hasil["saringan"] = {k: cfg["saringan"].get(k) for k in ("nilai_rata20_min", "nilai_hari_ini_min", "harga_min", "hari_aktif_min")}
    tgl = [t for v in semua.values() for t, *_ in v]
    if tgl:
        hasil["dari"] = datetime.fromtimestamp(min(tgl), timezone.utc).strftime("%Y-%m-%d")
        hasil["sampai"] = datetime.fromtimestamp(max(tgl), timezone.utc).strftime("%Y-%m-%d")
    for pasar in (("idx",) if args.ihsg else ("idx", "us", "crypto", "semua")):
        data = [x for k, v in semua.items() if pasar == "semua" or _pasar(k) == pasar for x in v]
        if not data:
            continue
        blok = {"aset": sum(1 for k, v in semua.items() if v and (pasar == "semua" or _pasar(k) == pasar)), "hari": len(data)}
        for h, idx in ((5, 2), (20, 3)):
            dasar = _ringkas([x[idx] for x in data if x[idx] is not None])
            kel = []
            for label, lo, hi in KELOMPOK:
                r = _ringkas([x[idx] for x in data if x[idx] is not None and lo <= x[1] <= hi])
                if r["n"]:
                    r["selisih"] = r["rata"] - dasar["rata"]
                kel.append({"kelompok": label, **r})
            # beda rata-rata skor tertinggi vs terendah (kelompok dengan sampel ≥ 30)
            ada = [k for k in kel if k["n"] >= 30]
            sebaran = (ada[-1]["rata"] - ada[0]["rata"]) if len(ada) >= 2 else None
            blok[f"h{h}"] = {"dasar": dasar, "kelompok": kel, "sebaran": sebaran}
        blok["kategori"] = _uji_kategori(data, blok["h20"]["dasar"].get("rata", 0.0))
        blok["rencana"] = _uji_rencana(data)
        dasar20 = blok["h20"]["dasar"].get("rata", 0.0)
        beli = []
        for label, lo_, hi_ in KELOMPOK_BELI:
            x = [r for r in data if r[6] is not None and lo_ <= r[6] <= hi_]
            rr = _ringkas([r[3] for r in x if r[3] is not None])
            if rr["n"]:
                rr["selisih"] = rr["rata"] - dasar20
            Rs = [r[5][3] for r in x if r[5] and r[5][0] == "beli" and r[5][3] is not None]
            if Rs:
                rr["rencana_n"], rr["rencana_r"] = len(Rs), sum(Rs) / len(Rs)
            beli.append({"kelompok": label, **rr})
        blok["skor_beli"] = beli
        hasil["pasar"][pasar] = blok
    hasil["horison_rencana"] = HORISON_RENCANA
    hasil["catatan"] = ("Semua saham IDX di cache Pemindai IHSG yang lolos saringan likuiditas pada hari itu; "
                        if args.ihsg else "Sampel hanya aset yang pernah dipindai (bias pilihan); ") + (
                        "hari-hari tumpang tindih sehingga tidak independen; " if langkah < 20 else
                        "satu hari tiap 20 hari bursa per saham, tetapi saham-saham pada tanggal yang sama tetap bergerak bersama; ") + (
                        f"biaya {biaya:g}% pulang-pergi sudah dipotong (saham IDX). " if biaya else "tanpa biaya transaksi. ") + \
                       "Gambaran kasar, bukan bukti statistik."
    (FOLDER / "output").mkdir(exist_ok=True)
    (FOLDER / "output" / keluaran).write_text(json.dumps(hasil, ensure_ascii=False, indent=1))
    print(f"\nHasil: output/{keluaran}")
    for pasar, blok in hasil["pasar"].items():
        print(f"\n== {pasar}: {blok['aset']} aset, {blok['hari']} hari ==")
        for h in HORISON:
            d = blok[f"h{h}"]
            print(f" {h} hari | rata-rata semua {d['dasar']['rata']:+.2f}% (naik {d['dasar']['naik_pct']:.0f}%)")
            for k in d["kelompok"]:
                if k["n"]:
                    print(f"   {k['kelompok']:>9}  n={k['n']:5d}  rata {k['rata']:+6.2f}%  selisih {k['selisih']:+6.2f}  naik {k['naik_pct']:4.0f}%")
        print(" kategori (20 hari, bullish − bearish): " + " · ".join(f"{k['kategori']} {k['beda']:+.1f}" for k in blok["kategori"] if "beda" in k))
        print(" skor beli (20 hari, selisih vs rata-rata): " + " · ".join(f"{k['kelompok']} {k['selisih']:+.1f} (n={k['n']})" for k in blok["skor_beli"] if k.get("n")))
        rb, rh = blok["rencana"]["beli"], blok["rencana"]["hindari"]
        if rb["n"]:
            print(f" rencana beli (n={rb['n']}): target 1 dulu {rb['target']:.0f}% · stop dulu {rb['stop']:.0f}% · belum {rb['belum']:.0f}%"
                  + (f" · rata-rata {rb['rata_r']:+.2f}R · rugi saat kena stop {rb.get('rugi_stop_r', 0):+.2f}R" if "rata_r" in rb else ""))
        if rh["n"]:
            print(f" belum saatnya beli (n={rh['n']}): turun ke target turun 1 {rh['turun']:.0f}% · konfirmasi naik dulu {rh['naik']:.0f}% · belum {rh['belum']:.0f}%")


if __name__ == "__main__":
    main()
