import os
import tempfile
import uuid
from flask import Flask, jsonify, request, render_template, send_file, abort
from flask_cors import CORS
from models import db, Produk, Transaksi, DetailTransaksi
from fpdf import FPDF
from datetime import datetime, date

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, "kasir.db")

def create_app():
    app = Flask(__name__, template_folder=".") # Ubah template folder ke direktori root
    app.config['SQLALCHEMY_DATABASE_URI'] = f"sqlite:///{DB_PATH}"
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    db.init_app(app)
    CORS(app)
    return app

app = create_app()

with app.app_context():
    # buat database jika belum ada
    db.create_all()

# ---------- ROUTES: Frontend ----------
@app.route('/')
def home():
    return render_template('templates/index.html')

# ---------- ROUTES: Produk ----------
@app.route('/produk', methods=['GET'])
def get_produk():
    prods = Produk.query.order_by(Produk.id).all()
    return jsonify([p.to_dict() for p in prods])

@app.route('/produk', methods=['POST'])
def add_produk():
    data = request.json or {}
    nama = data.get('nama')
    harga = data.get('harga')
    stok = data.get('stok', 0)
    if not nama or harga is None:
        return jsonify({"error": "Field 'nama' and 'harga' wajib diisi."}), 400
    try:
        harga = int(harga)
        stok = int(stok)
    except ValueError:
        return jsonify({"error": "Field 'harga' dan 'stok' harus integer."}), 400

    p = Produk(nama=nama, harga=harga, stok=stok)
    db.session.add(p)
    db.session.commit()
    return jsonify(p.to_dict()), 201

@app.route('/produk/<int:produk_id>', methods=['PUT'])
def update_produk(produk_id):
    p = Produk.query.get_or_404(produk_id)
    data = request.json or {}
    if 'nama' in data:
        p.nama = data['nama']
    if 'harga' in data:
        try:
            p.harga = int(data['harga'])
        except ValueError:
            return jsonify({"error": "harga harus integer"}), 400
    if 'stok' in data:
        try:
            p.stok = int(data['stok'])
        except ValueError:
            return jsonify({"error": "stok harus integer"}), 400
    db.session.commit()
    return jsonify(p.to_dict())

@app.route('/produk/<int:produk_id>', methods=['DELETE'])
def delete_produk(produk_id):
    p = Produk.query.get_or_404(produk_id)
    db.session.delete(p)
    db.session.commit()
    return jsonify({"message": "Produk dihapus"}), 200

# ---------- ROUTES: Transaksi ----------
@app.route('/transaksi', methods=['POST'])
def create_transaksi():
    data = request.json or {}
    items = data.get('items', [])
    pembayaran = data.get('pembayaran')

    if not items:
        return jsonify({"error": "Tidak ada item transaksi"}), 400

    total = 0
    produk_updates = []
    detail_objects = []

    for it in items:
        pid = it.get('produk_id')
        jumlah = it.get('jumlah', 0)
        if pid is None:
            return jsonify({"error": "produk_id harus ada di setiap item"}), 400
        try:
            jumlah = int(jumlah)
        except ValueError:
            return jsonify({"error": "jumlah harus integer"}), 400
        if jumlah <= 0:
            return jsonify({"error": "jumlah harus > 0"}), 400

        produk = Produk.query.get(pid)
        if not produk:
            return jsonify({"error": f"Produk id {pid} tidak ditemukan"}), 404
        if produk.stok < jumlah:
            return jsonify({"error": f"Stok tidak cukup untuk produk '{produk.nama}' (id {pid}). Stok: {produk.stok}"}), 400

        subtotal = produk.harga * jumlah
        total += subtotal
        produk_updates.append((produk, jumlah))
        d = DetailTransaksi(
            produk_id=produk.id,
            produk_nama=produk.nama,
            produk_harga=produk.harga,
            jumlah=jumlah,
            subtotal=subtotal
        )
        detail_objects.append(d)

    transaksi = Transaksi(total=total, pembayaran=pembayaran, kembali=(pembayaran - total) if pembayaran is not None else None)
    db.session.add(transaksi)
    db.session.flush()

    for d in detail_objects:
        d.transaksi_id = transaksi.id
        db.session.add(d)
    for prod, jumlah in produk_updates:
        prod.stok = prod.stok - jumlah

    db.session.commit()

    # Panggil fungsi baru untuk membuat nota A4
    pdf_path = buat_nota_pdf_a4(transaksi.id)

    try:
        # Kirim file ke frontend agar bisa diproses (print/save)
        return send_file(pdf_path, mimetype='application/pdf', download_name=f"nota_{transaksi.id}.pdf")
    finally:
        try:
            os.remove(pdf_path)
        except Exception:
            pass

# ---------- ROUTES: Laporan ----------
@app.route('/laporan/harian', methods=['GET'])
def laporan_harian():
    qdate = request.args.get('date')
    if qdate:
        try:
            targ = datetime.strptime(qdate, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"error": "format date harus YYYY-MM-DD"}), 400
    else:
        targ = date.today()

    start = datetime.combine(targ, datetime.min.time())
    end = datetime.combine(targ, datetime.max.time())

    trans = Transaksi.query.filter(Transaksi.tanggal >= start, Transaksi.tanggal <= end).order_by(Transaksi.tanggal.desc()).all()
    return jsonify([t.to_dict() for t in trans])

@app.route('/laporan/bulanan', methods=['GET'])
def laporan_bulanan():
    year = request.args.get('year')
    month = request.args.get('month')
    today = date.today()
    if year is None or month is None:
        year = today.year
        month = today.month
    else:
        try:
            year = int(year); month = int(month)
        except ValueError:
            return jsonify({"error": "year dan month harus integer"}), 400

    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)

    trans = Transaksi.query.filter(Transaksi.tanggal >= start, Transaksi.tanggal < end).order_by(Transaksi.tanggal.desc()).all()
    return jsonify([t.to_dict() for t in trans])

@app.route('/laporan/harian/pdf', methods=['GET'])
def cetak_laporan_harian():
    qdate = request.args.get('date')
    if qdate:
        try:
            targ = datetime.strptime(qdate, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"error": "format date harus YYYY-MM-DD"}), 400
    else:
        targ = date.today()

    start = datetime.combine(targ, datetime.min.time())
    end = datetime.combine(targ, datetime.max.time())
    trans = Transaksi.query.filter(Transaksi.tanggal >= start, Transaksi.tanggal <= end).order_by(Transaksi.tanggal.asc()).all()

    title = "Laporan Penjualan Harian"
    date_range_str = f"Tanggal: {targ.strftime('%d %B %Y')}"

    pdf_path = None
    try:
        pdf_path = buat_laporan_pdf(trans, title, date_range_str)
        return send_file(pdf_path, as_attachment=True, download_name=f"laporan_harian_{targ.strftime('%Y-%m-%d')}.pdf")
    finally:
        if pdf_path and os.path.exists(pdf_path):
            os.remove(pdf_path)


@app.route('/laporan/bulanan/pdf', methods=['GET'])
def cetak_laporan_bulanan():
    year = request.args.get('year')
    month = request.args.get('month')
    today = date.today()
    if year is None or month is None:
        year = today.year
        month = today.month
    else:
        try:
            year = int(year); month = int(month)
        except ValueError:
            return jsonify({"error": "year dan month harus integer"}), 400

    start = datetime(year, month, 1)
    if month == 12:
        end = datetime(year + 1, 1, 1)
    else:
        end = datetime(year, month + 1, 1)

    trans = Transaksi.query.filter(Transaksi.tanggal >= start, Transaksi.tanggal < end).order_by(Transaksi.tanggal.asc()).all()

    title = "Laporan Penjualan Bulanan"
    date_range_str = f"Periode: {start.strftime('%B %Y')}"

    pdf_path = None
    try:
        pdf_path = buat_laporan_pdf(trans, title, date_range_str)
        return send_file(pdf_path, as_attachment=True, download_name=f"laporan_bulanan_{year}-{month:02d}.pdf")
    finally:
        if pdf_path and os.path.exists(pdf_path):
            os.remove(pdf_path)

# =======================================================
# == FUNGSI PDF DIUBAH UNTUK MEMBUAT NOTA UKURAN A4 ==
# =======================================================
def buat_nota_pdf_a4(transaksi_id: int) -> str:
    transaksi = Transaksi.query.get_or_404(transaksi_id)
    details = transaksi.details
    
    pdf = FPDF(orientation='P', unit='mm', format='A4')
    pdf.add_page()
    
    # Header
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(0, 10, "INVOICE", ln=True, align="C")
    pdf.ln(10)
    
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(40, 7, "Toko KasirKu Mart")
    pdf.set_font("Helvetica", "", 12)
    pdf.cell(150, 7, f"ID Transaksi: #{transaksi.id}", ln=True, align="R")

    pdf.cell(40, 7, "Jl. Aplikasi No. 123, Kota Koding")
    pdf.set_font("Helvetica", "", 12)
    pdf.cell(150, 7, f"Tanggal: {transaksi.tanggal.strftime('%d %B %Y %H:%M')}", ln=True, align="R")
    pdf.ln(10)

    # Header Tabel
    pdf.set_fill_color(230, 230, 230)
    pdf.set_font("Helvetica", "B", 11)
    cell_height = 10
    pdf.cell(15, cell_height, "No.", border=1, align="C", fill=True)
    pdf.cell(85, cell_height, "Nama Produk", border=1, align="C", fill=True)
    pdf.cell(30, cell_height, "Harga", border=1, align="C", fill=True)
    pdf.cell(20, cell_height, "Jumlah", border=1, align="C", fill=True)
    pdf.cell(40, cell_height, "Subtotal", border=1, align="C", fill=True)
    pdf.ln()
    
    # Isi Tabel
    pdf.set_font("Helvetica", "", 10)
    no = 1
    for d in details:
        pdf.cell(15, cell_height, str(no), border=1, align="C")
        pdf.cell(85, cell_height, " " + d.produk_nama, border=1)
        pdf.cell(30, cell_height, f"Rp {d.produk_harga:,}", border=1, align="R")
        pdf.cell(20, cell_height, str(d.jumlah), border=1, align="C")
        pdf.cell(40, cell_height, f"Rp {d.subtotal:,}", border=1, align="R")
        pdf.ln()
        no += 1
    
    # Summary
    pdf.ln(5)
    summary_x = 130 # Posisi horizontal untuk summary
    pdf.set_font("Helvetica", "B", 11)
    
    pdf.set_x(summary_x)
    pdf.cell(30, 8, "Total", border=1)
    pdf.cell(40, 8, f"Rp {transaksi.total:,}", border=1, align="R", ln=True)
    
    if transaksi.pembayaran is not None:
        pdf.set_font("Helvetica", "", 11)
        pdf.set_x(summary_x)
        pdf.cell(30, 8, "Tunai", border=1)
        pdf.cell(40, 8, f"Rp {transaksi.pembayaran:,}", border=1, align="R", ln=True)

        pdf.set_font("Helvetica", "B", 11)
        pdf.set_x(summary_x)
        pdf.cell(30, 8, "Kembali", border=1, fill=True)
        pdf.cell(40, 8, f"Rp {transaksi.kembali if transaksi.kembali is not None else 0:,}", border=1, align="R", fill=True, ln=True)
    
    # Footer
    pdf.set_y(-40)
    pdf.set_font("Helvetica", "I", 9)
    pdf.cell(0, 7, "Terima kasih telah berbelanja!", ln=True, align="C")
    pdf.cell(0, 5, "Barang yang sudah dibeli tidak dapat ditukar atau dikembalikan.", ln=True, align="C")
    
    # Simpan ke file temporary
    tmpdir = tempfile.gettempdir()
    filename = f"nota_a4_{transaksi.id}_{uuid.uuid4().hex}.pdf"
    path = os.path.join(tmpdir, filename)
    pdf.output(path)
    return path


def buat_laporan_pdf(transaksi_list, title, date_range_str):
    pdf = FPDF(orientation='L', unit='mm', format='A4')
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Laporan Penjualan", ln=True, align="C")
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, title, ln=True, align="C")
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, date_range_str, ln=True, align="C")
    pdf.ln(10)
    pdf.set_font("Helvetica", "B", 10)
    cell_height = 8
    pdf.cell(20, cell_height, "ID Trx", border=1, align="C")
    pdf.cell(45, cell_height, "Tanggal", border=1, align="C")
    pdf.cell(152, cell_height, "Detail Produk Terjual", border=1, align="C")
    pdf.cell(40, cell_height, "Total", border=1, align="C")
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    total_omset = 0
    if not transaksi_list:
        pdf.cell(257, 10, "Tidak ada data transaksi pada periode ini.", border=1, align="C")
    else:
        for trx in transaksi_list:
            total_omset += trx.total
            details_str = ", ".join([f"{d.produk_nama} ({d.jumlah}x)" for d in trx.details])
            if len(details_str) > 90:
                details_str = details_str[:87] + "..."
            pdf.cell(20, cell_height, str(trx.id), border=1)
            pdf.cell(45, cell_height, trx.tanggal.strftime('%Y-%m-%d %H:%M'), border=1)
            pdf.cell(152, cell_height, " " + details_str, border=1)
            pdf.cell(40, cell_height, f"Rp {trx.total:,}", border=1, align="R")
            pdf.ln()
    pdf.ln(10)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, f"Total Transaksi: {len(transaksi_list)}", ln=True, align="R")
    pdf.cell(0, 8, f"Total Omset: Rp {total_omset:,}", ln=True, align="R")
    tmpdir = tempfile.gettempdir()
    filename = f"laporan_{uuid.uuid4().hex}.pdf"
    path = os.path.join(tmpdir, filename)
    pdf.output(path)
    return path

# ---------- Run ----------
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)