# Rafta, sahip olduğumuzdan fazla kitap görünüyor

Bir kitaptan toplam 2 tane var ama ekranda rafta 3 tane yazıyor. Görevli, rafta duran kitabı yanlışlıkla yeniden rafa koyma işleminden geçirmiş.

**Beklenen:** Kitapların hepsi raftaysa işlem `StockError` ile reddedilmeli ve raftaki sayı değişmemeli.

**Olan:** Hata verilmiyor, raftaki sayı toplamı aşıyor.
