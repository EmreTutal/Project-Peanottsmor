# Proje Hedefi

## 1. Ürün Tanımı
Kullanıcının doğal dilde sorduğu finansal, ekonomik ve genel analitik soruları; veriye dayalı, doğrulanabilir ve çok boyutlu karar destek çıktılarına (grafik, tablo, rapor, dashboard vb.) dönüştüren otonom bir **Agentic Veri Analitiği Platformu** oluşturmak.

Sistem, tahmin veya varsayımla değil; veriyi sorgulayarak, uygun analitik yöntemleri işleterek ve gerektiğinde dış kaynaklarla zenginleştirerek güvenilir sonuçlar üretir.

Analitik veya veri gerektiren sorularda ajan önce gereken veri, araç ve işlem sırasını planlar; araçları çalıştırır, çıktıları gözlemler, gerektiğinde planı düzeltir ve yalnızca doğrulanmış sonuçlardan cevap üretir. Selamlaşma, teşekkür, kimlik ve yetenek soruları gibi veri ya da analiz gerektirmeyen basit mesajlar plansız ve kısa cevaplanabilir. Bir mesajın bu istisnaya girip girmediği belirsizse planlı akış kullanılır; plansız yol hesaplama veya sayısal iddia üretemez.

---

## 2. Nihai Yetenekler ve Beklenen Çıktılar

### Analitik ve Çıkarım Yetenekleri
- **Doğal Dil ile Veri Analizi:** Kullanıcının karmaşık sorgularını anlama, ilişkili verileri bağlama ve analitik hesaplamaları deterministik olarak yürütme.
- **İleri Zaman Serisi Analizleri:**
  - **Anomali Tespiti:** Veri setlerindeki olağandışı hareketleri ve aykırı durumları saptama.
  - **Korelasyon ve Nedensellik:** Değişkenler arasındaki etkileşimleri, gecikmeli ilişkileri ve neden-sonuç bağlarını inceleme.
  - **Değişim / Kırılma Tespiti (Change Detection):** Zaman serilerindeki trend, seviye veya rejim değişiklikleri ile yapısal kırılma noktalarını belirleme.
- **Harici Veri Entegrasyonu:** Web araması yapabilme; verilen bir URL veya belgedeki (PDF, Excel, tablo, görsel, metin) verileri okuyup mevcut analize dinamik olarak dahil edebilme.
- **İzlenebilirlik ve Doğrulama:** Üretilen analizin veri kaynaklarını, işlem adımlarını ve dayanaklarını şeffaf şekilde kullanıcıya sunma.

### Etkileşim ve Sunum
- **Oturum Bağlamı (Session-Awareness):** Kullanıcının ardışık sorularında önceki analizleri ve ara sonuçları hatırlayarak analizi derinleştirebilme.
- **Karar Destek Çıktıları:** İhtiyaca göre karşılaştırmalı/çok eksenli grafikler, özet tablolar, metinsel yorumlar veya görsel paneller (dashboard) sunabilme.

---

## 3. Veri Kapsamı ve Yaşam Döngüsü
- **Çekirdek Veri (Kalıcı):**
  - BDDK (Haftalık Bülten, Aylık Bülten, FinTürk) ve TCMB EVDS serilerini kapsar (2021-01 – 2026-06 dönemi).
  - Veriler frekans (günlük, haftalık, aylık), tarih ve birim açısından hizalanmış ve analize hazır hâle getirilmiştir.
  - **Kritik Kural:** BDDK'nın kümülatif gelen serileri dönemsel net akımlara ayrıştırılmış olmalıdır.
- **Dinamik / Oturum Verisi (Geçici):**
  - Dış kaynaklardan (web, URL, dosya vb.) elde edilen veriler çekirdek veri deposuna yazılmaz; ayrı bir geçici alanda tutulur.
  - Bu veriler oturum (session) boyunca devam sorularında kullanılmak üzere saklanır ve oturum sona erdiğinde temizlenir.
- **Alan Bağımsızlığı:** Sistem altyapısı finans verileri dışındaki farklı alanlara (örn. sağlık) da veri seti değiştiğinde uyarlanabilecek genellikte olmalıdır.

---

## 4. Teknik Çerçeve ve Zorunlu Kısıtlar
- **Çalışma Ortamı:** Yerel bilgisayarda (`localhost`) çalışabilir olmalıdır; harici bulut dağıtımı veya lisanslı SaaS veri ambarları (örn. Snowflake) gerektirmez.
- **Dil ve Standartlar:** Backend geliştirmesi Python ile yapılmalıdır. SQL kullanımına izin verilmektedir.
- **Model Ekosistemi:** Kloudeks platformu üzerinden OpenAI uyumlu sağlanan modeller kullanılır:
  - **LLM:** Qwen 3.8 (27B)
  - **Embedding:** Qwen embedding modeli
  - **OCR:** Platform üzerinden sağlanan OCR modeli
- **Kütüphane ve 3. Taraf Kısıtı:** Açık kaynaklı kütüphane ve araçların serbestçe kullanımına izin verilmektedir. Açık kaynak olmayan hiçbir 3. taraf servis, kapalı API veya ücretli araç kullanılamaz. Modeller üzerinde fine-tuning yapılmaz.
- **Hesaplama İlkesi:** Dil modeli tek başına matematiksel hesaplama ve veri işleme yapmaz; hesaplamalar deterministik sorgular ve analitik fonksiyonlar üzerinden yürütülür.
