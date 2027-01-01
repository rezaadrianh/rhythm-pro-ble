# Panduan Rhythm Pro BLE

Siapkan Home Assistant 2026.12.3 atau lebih baru, serta adaptor atau proxy Bluetooth yang bisa membuat koneksi dan menjangkau lampu. Integrasi ini sudah diuji pada controller Rhythm Pro yang muncul sebagai **TAPE LIGHTS**.

## Instal dan tambah integrasi

1. Buka **Settings → Marketplace → Add from link**. Masukkan `rezaadrianh/rhythm-pro-ble` dan pilih **Integration**. Hubungkan akun GitHub di Home Assistant apabila diminta.
2. Buka **Rhythm Pro BLE**, instal, lalu restart Home Assistant.
3. Pilih **Settings → Devices & services → Add integration → Rhythm Pro BLE**.
4. Pilih **Pindai perangkat Rhythm Pro** dan pilih lampu dari daftar. Home Assistant menampilkan controller yang terdeteksi oleh adaptor atau proxy Bluetooth yang bisa terhubung. Jika lampu belum muncul, pastikan controller mendapat daya dan putuskan koneksi aplikasi ponsel, lalu pindai ulang. Kamu juga bisa pilih **Masukkan alamat Bluetooth** dan ketik alamat dalam format `AA:BB:CC:DD:EE:FF`.

Jika masih memakai HACS, tambahkan repositori yang sama melalui **Custom repositories**, pilih **Integration**, instal, lalu restart Home Assistant. Jika Rhythm Pro BLE sudah pernah dikonfigurasi, gunakan entri dan entitas yang sudah ada.

## Jalankan action lampu

Di **Developer Tools → Actions**, pilih **Light: Turn on**, targetkan entitas Rhythm Pro, lalu pilih warna dan brightness. Home Assistant memakai action standar sehingga kamu bisa langsung menggunakannya di skrip dan automasi.

```yaml
action: light.turn_on
target:
  entity_id: light.rhythm_pro
data:
  rgb_color: [255, 165, 0]
  brightness_pct: 30
```

Untuk mematikan, gunakan `light.turn_off` dengan target yang sama. Sesuaikan `entity_id` jika Home Assistant memberi nama entitas yang berbeda. Status Home Assistant menunjukkan pengaturan terakhir yang berhasil dikirim.

## Respons slider

Perintah pertama setelah jeda bisa memerlukan beberapa detik untuk menyambung ke lampu. Selama menunggu koneksi, integrasi menggabungkan perubahan slider dan mengirim warna serta kecerahan terakhir yang kamu pilih. Koneksi Bluetooth tetap aktif selama 30 detik setelah perintah terakhir. Kalau ingin beralih ke aplikasi ponsel, tunggu 30 detik tanpa mengirim perintah dari Home Assistant.
