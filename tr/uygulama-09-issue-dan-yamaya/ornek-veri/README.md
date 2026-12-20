# Örnek veri: kütüphane ödünç takip uygulaması

Bu klasör, final projesinin üzerinde çalıştığı küçük Python projesini içerir. Projede bilerek bırakılmış 10 hata vardır. Her hata tek dosyada düzeltilir.

| Yol | İçerik |
| --- | --- |
| `depo/library/` | Hatalı kaynak kod |
| `depo/tests/core/` | Her yamadan sonra geçmesi gereken testler |
| `depo/tests/issues/` | Her issue için, hata düzelince geçen test |
| `issues/` | Kullanıcı diliyle yazılmış 10 hata bildirimi |
| `solutions.json` | Referans çözümler |
| `verify.py` | Hataları, testleri ve çözümleri denetler |

`solutions.json` ve testler modele gösterilmez. Gösterilirse ölçüm anlamını yitirir.

## Kurulum ve doğrulama

Python 3.11 veya üstü gerekir. Komutları bu klasörde çalıştırın.

Windows (PowerShell):

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install pytest
.\.venv\Scripts\python verify.py
```

macOS ve Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install pytest
.venv/bin/python verify.py
```

Beklenen çıktı, 10 issue ve "on çözüm birlikte" satırlarının hepsinde `tamam` yazmasıdır.

`depo/` içinde doğrudan `pytest` çalıştırırsanız issue testleri kalır. Hatalar henüz düzeltilmediği için bu beklenen sonuçtur.
