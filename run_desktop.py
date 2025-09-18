import webview
import threading
from app import app # Impor 'app' dari file app.py Anda

# Fungsi untuk menjalankan server Flask
def run_flask():
    # Jalankan app di host dan port yang sama dengan yang akan diakses webview
    # 'debug=False' penting saat akan didistribusikan
    # 'use_reloader=False' mencegah server restart yang tidak perlu di dalam thread
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)

if __name__ == '__main__':
    # Jalankan server Flask di thread terpisah (daemon)
    # Ini penting agar server tidak memblokir jendela GUI untuk muncul
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    # Buat jendela PyWebView
    # Jendela ini akan mengarah ke URL tempat Flask berjalan
    webview.create_window(
        'Aplikasi KasirKu',  # Judul Jendela
        'http://127.0.0.1:5000', # URL yang akan dimuat
        width=1280,
        height=720,
        resizable=True,
        confirm_close=True # Tampilkan konfirmasi saat menutup aplikasi
    )
    
    # Mulai event loop PyWebView
    webview.start()