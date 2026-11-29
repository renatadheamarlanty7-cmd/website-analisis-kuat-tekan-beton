from flask import Flask, render_template, request, redirect, url_for, flash, send_file
import sqlite3, csv, io, os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

app = Flask(__name__)
app.secret_key = "ubah-secret-key-ini"
DB_NAME = "kuat_tekan.db"
LUAS = 17671
TARGET_FC = 22.5

def db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS beton (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kode TEXT NOT NULL, umur REAL NOT NULL, beban_kN REAL NOT NULL,
            kuat_tekan REAL NOT NULL, persen REAL NOT NULL, keterangan TEXT NOT NULL
        )""")

def ambil_data():
    with db() as conn:
        return conn.execute("SELECT * FROM beton ORDER BY umur, id").fetchall()

def hitung(kode, umur, beban):
    fc = (beban * 1000) / LUAS
    persen = (fc / TARGET_FC) * 100
    if umur == 28:
        ket = "Mencapai Target" if fc >= TARGET_FC else "Belum Mencapai Target"
    else:
        ket = "Perawatan Berjalan"
    return {"kode": kode, "umur": umur, "beban": beban, "fc": fc, "persen": persen, "ket": ket}

def simpan(d):
    with db() as conn:
        conn.execute("""INSERT INTO beton
        (kode,umur,beban_kN,kuat_tekan,persen,keterangan) VALUES (?,?,?,?,?,?)""",
        (d["kode"],d["umur"],d["beban"],d["fc"],d["persen"],d["ket"]))

def buat_grafik(rows):
    if not rows:
        return
    umur = np.array([r["umur"] for r in rows], dtype=float)
    fc = np.array([r["kuat_tekan"] for r in rows], dtype=float)
    plt.figure(figsize=(10,5))
    plt.scatter(umur, fc, color="red", s=80, label="Data Uji", zorder=5)
    if len(fc) >= 3 and len(np.unique(umur)) >= 3:
        coeff = np.polyfit(umur, fc, 2)
        xp = np.linspace(0, max(28, float(np.max(umur))), 100)
        plt.plot(xp, np.polyval(coeff, xp), color="blue", label="Kurva Prediksi")
    else:
        order = np.argsort(umur)
        plt.plot(umur[order], fc[order], color="blue", marker="o", label="Data Uji")
    plt.axhline(TARGET_FC, color="green", linestyle="--", label="Target 22,5 MPa")
    for x,y in zip(umur,fc):
        plt.annotate(f"{y:.2f}", (x,y), xytext=(5,7), textcoords="offset points")
    plt.title("Grafik Kuat Tekan Beton vs Umur Perawatan")
    plt.xlabel("Umur Perawatan (hari)")
    plt.ylabel("Kuat Tekan (MPa)")
    plt.grid(True, alpha=.3); plt.legend(); plt.tight_layout()
    plt.savefig("static/grafik_kuat_tekan.png", dpi=150); plt.close()

@app.route("/")
def index():
    rows = ambil_data()
    stats = prediksi = None
    if rows:
        values = np.array([r["kuat_tekan"] for r in rows], dtype=float)
        stats = {"rata":np.mean(values), "maks":np.max(values),
                 "min":np.min(values), "jumlah":len(values)}
        umur = np.array([r["umur"] for r in rows], dtype=float)
        if len(values) >= 3 and len(np.unique(umur)) >= 3:
            prediksi = np.polyval(np.polyfit(umur, values, 2), 28)
        buat_grafik(rows)
    return render_template("index.html", rows=rows, stats=stats,
                           prediksi=prediksi, target=TARGET_FC)

@app.route("/tambah", methods=["POST"])
def tambah():
    kode = request.form.get("kode","").strip()
    try:
        umur = float(request.form.get("umur",""))
        beban = float(request.form.get("beban",""))
        if not kode or umur <= 0 or beban <= 0:
            raise ValueError
    except ValueError:
        flash("Isi kode sampel dan masukkan umur serta beban berupa angka positif.", "error")
        return redirect(url_for("index"))
    simpan(hitung(kode, umur, beban))
    flash("Data berhasil dihitung dan disimpan ke SQLite.", "success")
    return redirect(url_for("index"))

@app.route("/export")
def export_csv():
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["ID","Kode","Umur_hari","Beban_kN","Kuat_Tekan_MPa","Persen_Target","Keterangan"])
    for r in ambil_data():
        writer.writerow([r["id"],r["kode"],r["umur"],r["beban_kN"],r["kuat_tekan"],r["persen"],r["keterangan"]])
    mem = io.BytesIO(out.getvalue().encode("utf-8-sig")); mem.seek(0)
    return send_file(mem, as_attachment=True, download_name="kuat_tekan.csv", mimetype="text/csv")

@app.route("/import", methods=["POST"])
def import_csv():
    file = request.files.get("file_csv")
    if not file or not file.filename:
        flash("Pilih file CSV terlebih dahulu.", "error")
        return redirect(url_for("index"))
    try:
        stream = io.StringIO(file.stream.read().decode("utf-8-sig"))
        reader = csv.DictReader(stream)
        wajib = {"Kode","Umur_hari","Beban_kN"}
        if not reader.fieldnames or not wajib.issubset(reader.fieldnames):
            raise ValueError("Kolom wajib: Kode, Umur_hari, Beban_kN.")
        count = 0
        for row in reader:
            d = hitung(row["Kode"].strip(), float(row["Umur_hari"]), float(row["Beban_kN"]))
            if d["kode"] and d["umur"] > 0 and d["beban"] > 0:
                simpan(d); count += 1
        flash(f"Berhasil mengimpor {count} data.", "success")
    except Exception as e:
        flash(f"CSV gagal dibaca: {e}", "error")
    return redirect(url_for("index"))

@app.route("/hapus/<int:data_id>", methods=["POST"])
def hapus(data_id):
    with db() as conn:
        conn.execute("DELETE FROM beton WHERE id=?", (data_id,))
    flash("Data berhasil dihapus.", "success")
    return redirect(url_for("index"))

if __name__ == "__main__":
    os.makedirs("static", exist_ok=True)
    init_db()
    app.run(debug=True)
