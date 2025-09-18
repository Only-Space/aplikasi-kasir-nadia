import pytz


from flask_sqlalchemy import SQLAlchemy
from datetime import datetime


tz = pytz.timezone("Asia/Makassar")
db = SQLAlchemy()

class Produk(db.Model):
    __tablename__ = "produk"
    id = db.Column(db.Integer, primary_key=True)
    nama = db.Column(db.String(120), nullable=False)    
    harga = db.Column(db.Integer, nullable=False)  # harga dalam satuan integer (mis. rupiah)
    stok = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {
            "id": self.id,
            "nama": self.nama,
            "harga": self.harga,
            "stok": self.stok
        }

class Transaksi(db.Model):
    __tablename__ = "transaksi"
    id = db.Column(db.Integer, primary_key=True)
    tanggal = db.Column(db.DateTime, default=lambda: datetime.now(tz))
    total = db.Column(db.Integer, nullable=False)
    pembayaran = db.Column(db.Integer, nullable=True)  # optional: jumlah yang dibayarkan pelanggan
    kembali = db.Column(db.Integer, nullable=True)     # optional: kembalian

    details = db.relationship("DetailTransaksi", backref="transaksi", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "tanggal": self.tanggal.isoformat(),
            "total": self.total,
            "pembayaran": self.pembayaran,
            "kembali": self.kembali,
            "details": [d.to_dict() for d in self.details]
        }

class DetailTransaksi(db.Model):
    __tablename__ = "detail_transaksi"
    id = db.Column(db.Integer, primary_key=True)
    transaksi_id = db.Column(db.Integer, db.ForeignKey('transaksi.id'))
    produk_id = db.Column(db.Integer, db.ForeignKey('produk.id'))
    produk_nama = db.Column(db.String(120), nullable=False)  # snapshot nama
    produk_harga = db.Column(db.Integer, nullable=False)     # snapshot harga per item
    jumlah = db.Column(db.Integer, nullable=False)
    subtotal = db.Column(db.Integer, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "transaksi_id": self.transaksi_id,
            "produk_id": self.produk_id,
            "produk_nama": self.produk_nama,
            "produk_harga": self.produk_harga,
            "jumlah": self.jumlah,
            "subtotal": self.subtotal
        }
