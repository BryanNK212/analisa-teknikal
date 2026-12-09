/* Analisa Teknikal — tab Pemindai IHSG: semua saham IHSG yang lolos saringan likuiditas, dengan tanda baru.
   Data dari /api/ihsg (hasil pemindai.py). Tidak memuat data portofolio. */
(function (root) {
  "use strict";
  const B = root.ATB, t = B.t;
  const { esc, fp, num, pct, skorTxt, cls, icon, sevIcon, beliBadge, tglPendek, unduhCsv, angkaCsv, posisiArea, urutArea, areaSel, ujiSkorHtml } = root.AT;
  const P = { data: null, saring: { baru: null, arah: "semua", beli: 0, area: false, cari: "" }, urut: ["baru", -1], semua: false, poll: null, onOpen: null, el: null };
  const rupiah = root.AT.rupiahRingkas;
  const waktu = (iso) => { try { const d = new Date(iso); return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(B.lokalTanggal, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch { return iso; } };
  const ARAH = (f) => (f.level === "hijau" ? 1 : f.level === "merah" || f.level === "oranye" ? -1 : 0);
  const TAG = { volatil: ["Volatil", "ATR ≥ 8% harga: gerakan harian besar, risiko tinggi"], baru_lolos: ["Baru lolos", "Baru masuk saringan likuiditas dibanding pindai sebelumnya"] };

  function nilaiUrut(a, k) {
    if (k === "baru") return a.baru_n * 1000 + (a.skor_beli ? a.skor_beli.skor : 0);
    if (k === "beli") return a.skor_beli ? a.skor_beli.skor : -1;
    if (k === "kode") return a.kode;
    if (k === "area") return urutArea(a.harga, a.area, a.skor_beli && a.skor_beli.skor);
    return a[k] == null ? -1e18 : a[k];
  }

  function baris(a) {
    const fl = a.bendera || [];
    const baru = fl.filter((f) => f.baru && f.level !== "info");
    let tampil = (baru.length ? baru : fl.filter((f) => f.level !== "info")).slice(0, 2);
    if (!tampil.length) tampil = fl.slice(0, 1);  // hanya tanda info (mis. dekat support): tampilkan satu, redup
    const sisa = fl.length - tampil.length;
    const tag = (a.tag || []).filter((x) => TAG[x]).map((x) => `<span class="tag-ihsg ${x}" title="${esc(t(TAG[x][1]))}">${esc(t(TAG[x][0]))}</span>`).join("");
    return `<tr class="row" data-k="${esc(a.kode)}" tabindex="0">
      <td><span class="sym">${esc(a.kode)}</span>${tag ? `<div class="tags-ihsg">${tag}</div>` : ""}</td>
      <td class="r num">${esc(fp(a.harga, "idx"))}<span class="delta ${a.chg >= 0 ? "up" : "down"}">${pct(a.chg)}</span></td>
      <td class="r num">${rupiah(a.nilai)}<span class="delta faint" title="${t("Rata-rata nilai transaksi 20 hari")}">${t("rata²")} ${rupiah(a.nilai20)}</span></td>
      ${P.data.sumber_idx && P.data.sumber_idx.ringkasan ? `<td class="r num">${a.frek != null ? num(a.frek, 0) + "×" : "—"}${a.spread != null ? `<span class="delta faint" title="${t("Selisih bid–offer penutupan")}">spread ${num(a.spread, 1)}%</span>` : ""}</td>` : ""}
      <td class="r"><span class="badge ${cls(a.skor)}">${skorTxt(a.skor)}</span></td>
      <td class="r">${beliBadge(a.skor_beli)}</td>
      <td class="r">${areaSel(a.harga, a.area)}</td>
      <td>${tampil.length ? tampil.map((f) => `<div class="sig${f.baru ? "" : " lama"}">${sevIcon(f.level)}<span class="t" title="${esc(f.teks)}">${f.baru ? `<span class="tbaru">${t("Baru")}</span>` : ""}${esc(f.teks)}</span></div>`).join("") : `<div class="sig lama"><span class="t faint">${t("Tidak ada tanda")}</span></div>`}${sisa > 0 ? `<span class="lagi" title="${esc(fl.filter((f) => !tampil.includes(f)).map((f) => f.teks).join("\n"))}">+${sisa}</span>` : ""}</td>
      <td><span class="langkah1">${a.langkah ? "→ " + esc(a.langkah) : ""}</span></td>
    </tr>`;
  }

  function saring(aset) {
    const S = P.saring, q = S.cari.trim().toUpperCase();
    return aset.filter((a) => {
      if (q && !a.kode.includes(q)) return false;
      if (S.baru && !a.baru_n) return false;
      if (S.beli && !(a.skor_beli && a.skor_beli.skor >= S.beli)) return false;
      if (S.area && !((posisiArea(a.harga, a.area) || {}).k === "di")) return false;
      if (S.arah !== "semua") {
        const f = (a.bendera || []).filter((x) => (S.baru ? x.baru : true));
        if (!f.some((x) => ARAH(x) === (S.arah === "naik" ? 1 : -1))) return false;
      }
      return true;
    });
  }

  function barisUrut(d) {
    const [k, dir] = P.urut;
    return saring(d.aset || []).sort((a, b) => { const x = nilaiUrut(a, k), y = nilaiUrut(b, k); return (x > y ? 1 : x < y ? -1 : 0) * dir; });
  }
  // Ekspor CSV: baris yang sedang tampil (saringan dan urutan sama dengan tabel). Murni teknikal.
  function eksporCsv() {
    const d = P.data;
    if (!d) return;
    const g = angkaCsv;
    const kepala = ["Kode", "Harga", "Perubahan %", "Skor teknikal", "Label", "Tren", "Skor beli", "Label skor beli", "Nilai transaksi",
      "Nilai rata-rata 20 hari", "S1", "R1", "Area beli bawah", "Area beli atas", "Jarak ke area beli %", "Stop", "Target 1", "Langkah (1D)", "Tanda baru", "Tanda"].map(t);
    const isi = barisUrut(d).map((a) => {
      const sb = a.skor_beli || {}, z = a.area || [], pa = posisiArea(a.harga, a.area);
      return [a.kode, g(a.harga), g(a.chg, 2), g(a.skor), a.label || "", a.tren || "", g(sb.skor), sb.label || "", g(a.nilai), g(a.nilai20),
        g(a.s1), g(a.r1), g(z[0]), g(z[1]), pa ? g(pa.jarak, 1) : "", g(a.stop), g(a.t1), a.langkah || "", g(a.baru_n), (a.bendera || []).map((f) => f.teks).join(" | ")];
    });
    unduhCsv(`pemindai_ihsg_${String(d.tanggal_bursa || "").slice(0, 10) || "hasil"}.csv`, kepala, isi);
  }

  function gambarTabel() {
    const el = P.el, d = P.data;
    const [k, dir] = P.urut;
    const rows = barisUrut(d);
    const batas = P.semua ? rows.length : 150;
    el.querySelectorAll("#tblIhsg th").forEach((th) => {
      const b = th.querySelector(".sort");
      if (b && b.dataset.k === k) th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending"); else th.removeAttribute("aria-sort");
    });
    const tb = el.querySelector("#tblIhsg tbody");
    tb.innerHTML = rows.length ? rows.slice(0, batas).map(baris).join("") : `<tr class="empty-row"><td colspan="${el.querySelectorAll("#tblIhsg thead th").length || 7}">${t("Tidak ada saham untuk saringan ini.")}</td></tr>`;
    const lagi = el.querySelector("#ihsgLagi");
    lagi.hidden = rows.length <= batas;
    lagi.textContent = t("Tampilkan semua ({n})", { n: rows.length });
    el.querySelector("#ihsgJumlah").textContent = t("{n} saham", { n: rows.length });
  }

  function infoHtml(st) {
    const jalan = st && st.berjalan;
    const fase = jalan ? ({ daftar: "menyiapkan daftar", harga: "menarik harga", saring: "menyaring", analisa: "menganalisa", mulai: "memulai" }[st.fase] || "berjalan") : "";
    const prog = jalan && st.jumlah ? ` ${num(st.selesai_n || 0, 0)}/${num(st.jumlah, 0)}` : "";
    return jalan ? `<span class="spinner" aria-hidden="true" style="display:inline-block;width:14px;height:14px;vertical-align:-2px;margin-right:6px"></span>${esc(t("Memindai: {fase}", { fase: t(fase) }))}${prog}`
      : st && st.ok === false && st.pesan ? `<span class="down">${esc(t("Pindai gagal"))}: ${esc(st.pesan)}</span>` : "";
  }
  function kepala(d, st) {
    const jalan = st && st.berjalan;
    const meta = d ? t("Data {tgl} · dipindai {w} · {lolos} dari {total} saham lolos saringan", { tgl: esc(tglPendek(d.tanggal_bursa)), w: esc(waktu(d.waktu)), lolos: d.lolos, total: d.daftar_total })
      + (d.tanggal_dasar ? " · " + t("{n} tanda baru dibanding {tgl}", { n: d.baru_total, tgl: esc(tglPendek(d.tanggal_dasar)) }) : " · " + t("tanda baru mulai dihitung pada pindai hari bursa berikutnya"))
      : t("Belum pernah dipindai.");
    return `<div class="porto-head"><div><h1>${t("Pemindai IHSG")}</h1><div class="meta">${meta}</div></div>
      <div class="act"><span class="muted" id="ihsgInfo" role="status">${infoHtml(st)}</span>
      ${d ? `<button type="button" class="btn" id="ihsgCsv" title="${esc(t("Unduh baris yang sedang tampil (sesuai saringan dan urutan tabel) sebagai CSV"))}">${t("Ekspor CSV")}</button>` : ""}
      <button type="button" class="btn primary" id="btnIhsg" ${jalan ? "disabled" : ""}>${icon("refresh")}${t("Pindai IHSG")}</button></div></div>`;
  }

  function render() {
    const el = P.el, j = P.cache || {}, d = j.data, st = j.status;
    P.data = d;
    if (!d) {
      el.innerHTML = kepala(null, st) + `<div class="state" style="position:static;min-height:240px"><div><p>${t("Klik Pindai IHSG untuk memindai semua saham IHSG. Pindai pertama menarik riwayat harga ±900 saham (beberapa menit); sesudahnya jauh lebih cepat.")}</p></div></div>`;
      pasangTombol();
      return;
    }
    if (P.saring.baru == null) P.saring.baru = d.baru_total > 0;
    const nArea = (d.aset || []).filter((a) => (posisiArea(a.harga, a.area) || {}).k === "di").length;
    const S = d.saringan || {};
    const ket = [S.nilai_rata20_min ? t("nilai transaksi rata-rata 20 hari ≥ {x}", { x: rupiah(S.nilai_rata20_min) }) : "", S.nilai_hari_ini_min ? t("hari ini ≥ {x}", { x: rupiah(S.nilai_hari_ini_min) }) : "",
      S.harga_min ? t("harga ≥ Rp{x}", { x: num(S.harga_min, 0) }) : "", S.hari_aktif_min ? t("aktif ≥ {x} dari 20 hari", { x: S.hari_aktif_min }) : "",
      S.frekuensi_min ? t("frekuensi ≥ {x}×", { x: S.frekuensi_min }) : "", S.spread_maks_pct ? t("spread ≤ {x}%", { x: S.spread_maks_pct }) : ""].filter(Boolean).join(" · ");
    const tolak = Object.entries(d.ditolak_alasan || {}).map(([a, n]) => `${esc(t(a))} ${n}`).join(" · ");
    const idx = d.sumber_idx || {};
    const kolomFrek = idx.ringkasan ? `<th class="r"><button type="button" class="sort" data-k="frek">${t("Frek")}${icon("sort", "ar")}</button></th>` : "";
    el.innerHTML = kepala(d, st) + (d.peringatan ? `<p class="down ihsg-peringatan">${icon("alert")} ${esc(t(d.peringatan))}</p>` : "") + `
      <div class="filters ihsg-saring">
        <div class="chips" role="group" aria-label="${t("Saringan")}">
          <button type="button" class="chip sans" data-s="baru" aria-pressed="${!!P.saring.baru}">${t("Hanya tanda baru")}${d.baru_total ? ` (${d.baru_total})` : ""}</button>
          <span class="sep" aria-hidden="true"></span>
          <button type="button" class="chip sans" data-arah="semua" aria-pressed="${P.saring.arah === "semua"}">${t("Semua arah")}</button>
          <button type="button" class="chip sans" data-arah="naik" aria-pressed="${P.saring.arah === "naik"}">${t("Bullish")}</button>
          <button type="button" class="chip sans" data-arah="turun" aria-pressed="${P.saring.arah === "turun"}">${t("Bearish")}</button>
          <span class="sep" aria-hidden="true"></span>
          ${[0, 40, 70, 80].map((x) => `<button type="button" class="chip sans" data-beli="${x}" aria-pressed="${P.saring.beli === x}">${x ? t("Skor beli ≥ {x}", { x }) : t("Semua skor beli")}</button>`).join("")}
          <span class="sep" aria-hidden="true"></span>
          <button type="button" class="chip sans" data-s="area" aria-pressed="${!!P.saring.area}" title="${esc(t("Hanya saham yang harga pindainya sudah di dalam area beli"))}">${t("Di area beli")} (${nArea})</button>
        </div>
        <input type="search" id="ihsgCari" placeholder="${t("Cari kode, mis. BBRI")}" value="${esc(P.saring.cari)}" aria-label="${t("Cari kode saham")}">
        <span class="muted" id="ihsgJumlah"></span>
      </div>
      <div class="tblwrap"><table class="tbl" id="tblIhsg"><thead><tr>
        <th><button type="button" class="sort" data-k="kode">${t("Saham")}${icon("sort", "ar")}</button></th>
        <th class="r"><button type="button" class="sort" data-k="chg">${t("Harga")}${icon("sort", "ar")}</button></th>
        <th class="r"><button type="button" class="sort" data-k="nilai">${t("Nilai transaksi")}${icon("sort", "ar")}</button></th>
        ${kolomFrek}
        <th class="r"><button type="button" class="sort" data-k="skor">${t("Skor")}${icon("sort", "ar")}</button></th>
        <th class="r"><button type="button" class="sort" data-k="beli">${t("Beli")}${icon("sort", "ar")}</button></th>
        <th class="r"><button type="button" class="sort" data-k="area" title="${esc(t("Posisi harga terhadap area beli: Di area, atau seberapa jauh harga perlu turun untuk masuk area"))}">${t("Ke area")}${icon("sort", "ar")}</button></th>
        <th><button type="button" class="sort" data-k="baru">${t("Tanda")}${icon("sort", "ar")}</button></th>
        <th>${t("Langkah (1D)")}</th></tr></thead><tbody></tbody></table></div>
      <button type="button" class="btn small" id="ihsgLagi" hidden></button>
      <p class="hsisa">${t("Saringan")}: ${ket}${S.kecuali_papan && S.kecuali_papan.length && idx.daftar ? " · " + t("tanpa papan {p}", { p: esc(S.kecuali_papan.join(", ")) }) : ""}. ${tolak ? t("Tidak lolos") + ": " + tolak + "." : ""}
        ${idx.ringkasan ? "" : t("Frekuensi dan bid/offer dari IDX tidak bisa diambil saat ini, jadi saringan itu dilewati.")}
        ${j.otomatis ? t("Pindai otomatis sekali tiap hari bursa setelah {jam} WIB selama panel menyala.", { jam: esc(j.jam) }) : t("Pindai otomatis mati (pengaturan.json → ihsg_otomatis).")}
        ${t("Analisa teknikal otomatis, bukan rekomendasi; saham likuiditas rendah tetap berisiko (spread lebar, mudah digerakkan).")}</p>
      ${j.uji_skor && j.uji_skor.pasar ? `<details class="uji-ihsg"><summary>${t("Seberapa andal skor ini? Uji pada {n} saham IDX", { n: esc(j.uji_skor.aset) })} <span class="muted">· ${t("klik untuk membuka")}</span></summary>${ujiSkorHtml(j.uji_skor, d.mesin)}</details>` : ""}`;
    el.querySelectorAll("#tblIhsg .sort").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.k; P.urut = [k, P.urut[0] === k ? -P.urut[1] : k === "kode" || k === "area" ? 1 : -1]; gambarTabel();
    }));
    el.querySelectorAll(".ihsg-saring .chip").forEach((b) => b.addEventListener("click", () => {
      if (b.dataset.s === "baru") P.saring.baru = !P.saring.baru;
      if (b.dataset.s === "area") P.saring.area = !P.saring.area;
      if (b.dataset.arah) P.saring.arah = b.dataset.arah;
      if (b.dataset.beli != null) P.saring.beli = +b.dataset.beli;
      render();
    }));
    el.querySelector("#ihsgCari").addEventListener("input", (e) => { P.saring.cari = e.target.value; gambarTabel(); });
    el.querySelector("#ihsgLagi").addEventListener("click", () => { P.semua = true; gambarTabel(); });
    const tb = el.querySelector("#tblIhsg tbody");
    const buka = (tr) => { if (tr && P.onOpen) P.onOpen(tr.dataset.k + ".JK"); };
    tb.addEventListener("click", (e) => buka(e.target.closest("tr.row")));
    tb.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.matches("tr.row")) { e.preventDefault(); buka(e.target); } });
    pasangTombol();
    gambarTabel();
  }

  function pasangTombol() {
    const c = P.el.querySelector("#ihsgCsv");
    if (c) c.addEventListener("click", eksporCsv);
    const b = P.el.querySelector("#btnIhsg");
    if (b) b.addEventListener("click", async () => {
      b.disabled = true;
      try { await fetch("/api/ihsg/pindai", { method: "POST", headers: { "X-Panel": "1" } }); } catch { /* panel mati */ }
      mulaiPoll(true);
    });
  }

  function mulaiPoll(segera) {
    if (P.poll) return;
    const cek = async () => {
      let j; try { j = await (await fetch("/api/ihsg?status=1")).json(); } catch { return; }
      if (j.status && j.status.berjalan) {
        P.cache = { ...(P.cache || {}), status: j.status };
        const info = P.el.querySelector("#ihsgInfo"), b = P.el.querySelector("#btnIhsg");
        if (info) info.innerHTML = infoHtml(j.status);
        if (b) b.disabled = true;
        return;
      }
      clearInterval(P.poll); P.poll = null;
      await muat(true);
    };
    P.poll = setInterval(cek, 2000);
    if (segera) cek();
  }

  async function muat(paksa) {
    try { P.cache = await (await fetch("/api/ihsg?bahasa=" + B.lang)).json(); } catch { P.el.innerHTML = `<p class="down">${t("Panel lokal tidak merespons.")}</p>`; if (root.ATCobaLagi) root.ATCobaLagi(); return; }
    render();
    if (P.cache.status && P.cache.status.berjalan) mulaiPoll(false);
    // tanda baru sudah dilihat: badge ekstensi dan angka di tab kembali kosong
    if (P.cache.data) fetch("/api/ihsg/dilihat", { method: "POST", headers: { "X-Panel": "1" } }).then((r) => r.json()).then((r) => { if (root.ATIhsgHitung) root.ATIhsgHitung(r.ringkas); }).catch(() => {});
    return paksa;
  }

  root.ATIhsg = { tampil(el, onOpen) { P.el = el; P.onOpen = onOpen; if (!P.cache) el.innerHTML = `<div class="state" style="position:static;min-height:300px"><div><div class="spinner" aria-hidden="true"></div></div></div>`; muat(); } };
})(window);
