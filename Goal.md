# Proje Hedefi

## 1. Ürün Tanımı
Kullanıcının doğal dilde sorduğu finansal, ekonomik ve genel analitik soruları; veriye dayalı, doğrulanabilir ve çok boyutlu karar destek çıktılarına (grafik, tablo, rapor, dashboard vb.) dönüştüren otonom bir **Agentic Veri Analitiği Platformu** oluşturmak.

Sistem, tahmin veya varsayımla değil; veriyi sorgulayarak, uygun analitik yöntemleri işleterek ve gerektiğinde dış kaynaklarla zenginleştirerek güvenilir sonuçlar üretir.

Analitik veya veri gerektiren sorularda ajan önce gereken veri, araç ve işlem sırasını planlar; araçları çalıştırır, çıktıları gözlemler, gerektiğinde planı düzeltir ve yalnızca doğrulanmış sonuçlardan cevap üretir. Selamlaşma, teşekkür, kimlik ve yetenek soruları gibi veri ya da analiz gerektirmeyen basit mesajlar plansız ve kısa cevaplanabilir. Bir mesajın bu istisnaya girip girmediği belirsizse planlı akış kullanılır; plansız yol hesaplama veya sayısal iddia üretemez. Sistem; kapsam dışı kalan, verisi bulunmayan veya spekülatif soruları tahminle yanıtlamaz; sınırını ve gerekçesini açıklayarak işlemi güvenli şekilde durdurur veya reddeder. Doğrulanamayan bir sayı üretmektense durmak meşru bir sistem çıktısıdır.

---

## 2. Nihai Yetenekler ve Beklenen Çıktılar

### Analitik ve Çıkarım Yetenekleri
- **Doğal Dil ile Veri Analizi:** Kullanıcının karmaşık sorgularını anlama, ilişkili verileri bağlama ve analitik hesaplamaları deterministik olarak yürütme.
- **Temel Finansal Hesaplamalar ve Türetmeler:** Nominal büyüklüklerin fiyat endeksleriyle (TÜFE/ÜFE) enflasyondan arındırılması (reel dönüşüm), serilerin belirli bir başlangıç dönemine göre baz endekse (örn. 2021-01=100) dönüştürülmesi, oran (ratio) ve dönemsel yüzde değişimlerin deterministik hesaplanması.
- **İleri Zaman Serisi Analizleri:**
  - **Anomali Tespiti:** Veri setlerindeki olağandışı hareketleri ve aykırı durumları saptama.
  - **Korelasyon ve Nedensellik:** Değişkenler arasındaki etkileşimleri, gecikmeli ilişkileri ve neden-sonuç bağlarını inceleme.
  - **Değişim / Kırılma Tespiti (Change Detection):** Zaman serilerindeki trend, seviye veya rejim değişiklikleri ile yapısal kırılma noktalarını belirleme.
- **Harici Veri Entegrasyonu:** Web araması yapabilme; verilen bir URL veya belgedeki (PDF, Excel, tablo, görsel, metin) verileri okuyup mevcut analize dinamik olarak dahil edebilme. Harici kaynaklardan çıkarılan yapısal verilerin, çekirdek Lakehouse verileriyle ortak tarih/dönem anahtarı üzerinden birleştirilerek (join) analize sokulabilmesi.
- **Bağlamsal Zenginleştirme:** Kullanıcının araştırdığı ekonomik olguyu (örn. faiz-kredi ilişkisi) derinleştirmek amacıyla, soruda doğrudan adı geçmese bile nedenselliği açıklamaya yardımcı tamamlayıcı göstergeleri (örn. ipotekli satış payı) önerme veya analize bağlama kabiliyeti.
- **İzlenebilirlik ve Doğrulama:** Üretilen analizin veri kaynaklarını, işlem adımlarını ve dayanaklarını şeffaf şekilde kullanıcıya sunma.

### Etkileşim ve Sunum
- **Oturum Bağlamı (Session-Awareness):** Kullanıcının ardışık sorularında önceki analizleri ve ara sonuçları hatırlayarak analizi derinleştirebilme. Kullanıcının ardışık sorularında mevcut çalışma tablosu sıfırlanmaz; tablo yapısı korunarak yeni türetilen göstergeler veya dış seriler bu tabloya yeni sütunlar olarak eklenip analiz zenginleştirilebilir.
- **Karar Destek Çıktıları:** İhtiyaca göre karşılaştırmalı/çok eksenli grafikler, özet tablolar, metinsel yorumlar veya görsel paneller (dashboard) sunabilme. Farklı birim veya ölçekteki değişkenler (örn. endeks puanı ile yüzde faiz oranı) karşılaştırılırken çift eksenli (dual-axis) grafikler üretilebilmeli; dönem sonu nihai değerleri ve kırılma noktaları grafik üzerinde etiketlenebilmelidir.
- **Kullanıcı Onayı ve Şeffaflık:** Dış ağ aramaları, harici veri edinimi veya analiz kapsamını daraltan kritik veri dönüşümleri öncesinde kullanıcı bilgilendirilir veya gerektiğinde onayı alınır.
- **Dil ve Sunum Standardı:** Kullanıcı etkileşimi Türkçe yürütülür; alan terminolojisine (bankacılık/makroekonomi) uygunluk esastır. Üretilen tüm görsel ve tablolarda kaynak, birim, dönem ve frekans bilgileri eksiksiz sunulur.

---

## 3. Veri Kapsamı ve Yaşam Döngüsü
- **Lakehouse Katman Mimarisi:** Veriler ham (Bronze), temizlenmiş ve frekans/birim açısından standartlaştırılmış (Silver) ve analitik türetmelerle zenginleştirilmiş (Gold) katman mimarisi üzerinden yönetilir.
- **Çekirdek Veri (Kalıcı):**
  - BDDK (Haftalık Bülten, Aylık Bülten, FinTürk) ve TCMB EVDS serilerini kapsar (2021-01 – 2026-06 dönemi).
  - Veriler frekans (günlük, haftalık, aylık), tarih ve birim açısından hizalanmış ve analize hazır hâle getirilmiştir.
  - **Kritik Kurallar:**
    - BDDK'nın kümülatif gelen serileri dönemsel net akımlara ayrıştırılmış olmalıdır.
    - Farklı frekanstaki veriler birleştirilirken düşük frekanstan yüksek frekansa yapay değer dağıtımı (upsampling) yapılmaz; dönüşümler yalnızca yüksekten düşüğe (downsampling) ve serinin stok/akım niteliğine uygun kurallarla gerçekleştirilir.
- **Dinamik / Oturum Verisi (Geçici):**
  - Dış kaynaklardan (web, URL, dosya vb.) elde edilen veriler çekirdek veri deposuna yazılmaz; ayrı bir geçici alanda tutulur.
  - Bu veriler oturum (session) boyunca devam sorularında kullanılmak üzere saklanır ve oturum sona erdiğinde temizlenir.
- **Alan Bağımsızlığı:** Sistem altyapısı finans verileri dışındaki farklı alanlara (örn. sağlık) da veri seti değiştiğinde uyarlanabilecek genellikte olmalıdır.

---

## 4. Teknik Çerçeve ve Zorunlu Kısıtlar
- **Çalışma Ortamı:** Yerel bilgisayarda (`localhost`) ve kurum içi kapalı ağda (on-premise) çalışabilir olmalıdır; harici bulut dağıtımı veya lisanslı SaaS veri ambarları (örn. Snowflake) gerektirmez ve kendi yerel lakehouse motorunu işletir.
- **Dil ve Standartlar:** Backend geliştirmesi Python ile yapılmalıdır. SQL kullanımına izin verilmektedir.
- **Model Ekosistemi:** Kloudeks platformu üzerinden OpenAI uyumlu sağlanan modeller kullanılır:
  - **LLM:** Qwen 3.8 (27B)
  - **Embedding:** Qwen embedding modeli
  - **OCR:** Platform üzerinden sağlanan OCR modeli
- **Kütüphane ve 3. Taraf Kısıtı:** Açık kaynaklı kütüphane ve araçların serbestçe kullanımına izin verilmektedir. Açık kaynak olmayan hiçbir 3. taraf servis, kapalı API veya ücretli araç kullanılamaz. Modeller üzerinde fine-tuning yapılmaz.
- **Agent Harness ve Hesaplama İlkesi:** Sistem mimarisi 'Agent Harness' prensibine dayanır: Dil modeli tek başına matematiksel hesaplama ve veri işleme yapmaz; yalnızca niyeti anlama, araç seçme ve planlama orkestrasyonunu üstlenir. Tüm hesaplama, veri manipülasyonu, filtreleme ve doğrulama işlemleri modelin dışındaki deterministik kod katmanı ve analitik fonksiyonlar üzerinden yürütülür.
- **Operasyonel Sınırlar ve Bütçe:** Ajan; sonsuz döngüleri ve kontrolsüz kaynak tüketimini önlemek adına soru başına tanımlı bir adım/araç bütçesi ve zaman aşımı çerçevesinde çalışır; bütçe tükendiğinde mevcut doğrulanmış durumu veya durma nedenini bildirir.
