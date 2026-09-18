# İlk aşama için mimari karar çerçevesi

Tarih: 11 Eylül 2026. Durum: birlikte netleştirilecek karar önerileri. Çalışan uygulama veya doğrulanmış bulut/model envanteri değildir.

## Amaç ve sınırlar

20 Eylül gün sonuna kadar, doğal dilde finansal soruyu veriye ve araçlara bağlayan, devam sorusunu sürdüren ve sonucunun kaynağını gösterebilen uçtan uca bir ilk sürüm teslim etmek. Kullanıcının belirttiği son saat 21 Eylül 2026 00.00, Türkiye saati. İç teslim hedefi önerisi 20 Eylül 20.00.

Dört kişilik ekip öğrenerek ilerleyecek. İlk aşama beklentisi kusursuz veya kapsamlı biçimde ince ayarı yapılmış bir sistem değil. Kapsamı ve işletim karmaşıklığını daraltabiliriz; gösterdiğimiz hesapların anlamını ve doğruluğunu gevşetmeyiz. Sunumun zorunlu veri kapsamı bu kararla kendiliğinden küçülmez.

Yönetim sırası: amaç ve kabul örnekleri → mimari kararlar → bağımlılıklı yol haritası → görev föyleri → repo ve ekip çalışma kuralları → uygulama. Erişim belirsizliklerini çözmek için küçük teknik denemeler, mimari karar sürecinin parçasıdır. Ayrıntılı görevler şimdiden sabitlenmeyecek.

## Her kararda sorulacak dört soru

1. Bu tercih hangi teslim gereksinimini karşılıyor?
2. Ekibin öğrenme ve entegrasyon yükü ne?
3. Çalıştığını hangi küçük örnekle anlayacağız?
4. Hangi somut ihtiyaç çıkarsa kararı değiştireceğiz?

Karar kaydı bir paragraf veya tablo satırı kadar kısa olabilir. Yeni teknoloji eklemek için cevaplanabilir bir ihtiyaç aranır. Tercihler uygulanmadan önce kararın durumu “öneri”, deneme sonrası “seçildi” veya “ertelendi” olarak güncellenir.

## Mimari önerileri

| ID | Öneri | Hizmet ettiği amaç | Bedeli / yeniden açma koşulu |
|---|---|---|---|
| A01 | Tek Python reposu, sorumluluklara ayrılmış modüller | Dört kişinin aynı sözleşmeyle hızlı entegrasyonu | Bağımsız ölçekleme sınırlı; gerçek eşzamanlılık ihtiyacı doğarsa servis ayrımı |
| A02 | Raw dosyalar + normalize CSV snapshot'ları; DuckDB **ertelendi** (17 Eylül kararı, aşağıda) | Orijinali koruma ve tekrarlanabilir analitik sorgu | Tek ingestion yazarı; zorunlu tablo formatı veya çoklu yazar ihtiyacında yeniden değerlendirme |
| A03 | Seri sözlüğü ve açık dönüşüm kuralları | Doğru seri, frekans, birim ve stok/akım seçimi | Metadata emeği gerektirir; bunu LLM tahminine bırakamayız |
| A04 | Tek orchestrator, yapılandırılmış işlem planı, sınırlı tool döngüsü | Soruyu araçlara bağlamak ve çok adımlı çalışmak | Özel akış kodu gerekir; durum yönetimi büyürse framework değerlendirilir |
| A05 | İzinli işlemlerden sorgu/fonksiyon derleme | Sayısal doğruluk, kontrol ve yeni soru kombinasyonları | Desteklenen işlem kümesi sınırlı; ihtiyaç olunca işlem eklenir |
| A06 | Küçük model adapter'ı ve ilk aşamada tek ana model | Kloudeks'e bağlanmak, modeli değiştirince uygulamayı korumak | Provider farkları adapter'da; otomatik model router'ı şimdilik ertelenir |
| A07 | URL için format bazlı parser; gerekli yerde OCR/vision | Yeni PDF, Excel, resim ve web içeriğini analiz etmek | Her belgenin kusursuz çıkarımı beklenmez; kaynak ve okunamayan alanlar görünür |
| A08 | Oturum + sürümlü sonuç tablosu; küçük metadata için SQLite | “Tabloyu bozmadan” devam soruları | Sonuç tabloları dosyada kalır; yazma/eşzamanlılık ihtiyacında metadata deposu gözden geçirilir |
| A09 | Kodla doğrulama + kaynak referanslı anlatım | Hesap, kaynak ve iddia tutarlılığı | Her iddiaya otomatik dış doğrulama yüklemeyiz; web kanıtı gerektiğinde toplanır |
| A10 | Sade Python arayüzü; doğrudan uygulama katmanı çağrısı | Chat, tablo, grafik ve kanıtı erken göstermek | UI framework'ü kısa denemeyle seçilir; ayrı API/React katmanı ancak ihtiyaçla eklenir |

Python modülleri mantıksal sınırlar olacaktır; her modül için ayrı sunucu, container veya veritabanı kurulmayacak. URL çıkarımı ve sorgu yürütmesi gibi riskli işler gerektiğinde kısıtlı alt süreçte çalışabilir; bu, dağıtık mikroservis mimarisi gerektirmez.

14 Eylül güvenlik planlama eki: [Güvenlik ve guardrail katmanı uygulama planı](GUVENLIK_GUARDRAIL_PLANI.md), mevcut Q01→Q02 ve LangGraph kodunu temel alarak bu sınırların nasıl zorlanacağını tanımlar. Model önerileri yerel şema, sahiplik, faz/kabiliyet whitelist'i ve atomik kaynak bütçesinden geçer; güvenlik reddi yeniden planlamayla kaldırılamaz. Public demo ve yeni URL araçları ilgili kabul kapıları geçilmeden açılmaz. Belge bir uygulama önerisidir; kontrollerin tamamlandığını ifade etmez.

**17 Eylül 2026 kararı — DuckDB bu teslimin kapsamı dışındadır.** A02'nin DuckDB parçası uygulanmadı ve 20 Eylül teslimine kadar uygulanmayacak. Bugünkü kod: `lakehouse/` seri tablolarını `data/catalog/datasets.csv` ile kayıtlı CSV snapshot'larından, seri kimliklerinden bağlayarak kurar; hiçbir Python dosyası `duckdb` içe aktarmaz; artifact tabloları `data/artifacts/<id>/vNNNN/table.csv` olarak yazılır; serbest SQL yolu yoktur. Gerekçe: kayıtlı 40 serilik aylık veri CSV ile deterministik olarak sorgulanıyor, DuckDB ek bir güvenlik sınırı (dosya/ağ/extension erişimi) ve kurulum bağımlılığı getiriyor ve karşılığında teslim edilen hiçbir soru ona ihtiyaç duymuyor. Bu kararla `pyproject.toml` bağımlılığı kaldırıldı; `docs/YOL_HARITASI.md` (A03, G2), `docs/VERI_DOSYA_YAPISI.md`, `data/README.md`, `runtime/README.md` ve `src/README.md` koda uyacak biçimde düzeltildi. `docs/GUVENLIK_GUARDRAIL_PLANI.md`, `docs/DEEPAGENTS_VE_KUCUK_MODEL_DERSLERI.md`, `docs/ILK_VERI_CEKIMI.md`, `docs/TEK_SCRIPT_MVP_PLANI.md` ve `HACKATHON_KOORDINASYON_PLANI.md` içindeki DuckDB anlatımları tarihli planlama metinleridir; uygulanmış bir katmanı tarif etmez. Yeniden açma koşulu: tek makinede CSV'nin yetmediği ölçülen bir sorgu hacmi veya birden çok yazarın aynı anda yazdığı bir tablo ihtiyacı.

## Sistemin sorumluluk sınırları

Bu ayrımların repo içindeki karşılığı [Veri ve dosya yapısı](VERI_DOSYA_YAPISI.md) belgesinde tanımlandı; klasör ve paket iskeleti oluşturuldu. Veri işleme ve agent uygulaması henüz geliştirilmedi.

Hazırlık yolu: kaynak erişimi → ham arşiv → normalizasyon ve kalite → katalog ve sorgulanabilir snapshot.

Kullanıcı yolu: soru + aktif tablo → uygun veri adayları → modelin işlem planı → doğrulanmış tool çağrıları → hesap ve kaynak kontrolü → yeni tablo sürümü + grafik + kısa açıklama.

LLM sayısal verinin ana depolama veya hesaplama katmanı değildir. Model kaynak seçimi ve planlama için katalog, özet ve referans alır. Büyük tablolar kod tarafında kalır. Modelin ürettiği planın şemaya uyması, doğru veriyi seçtiğini kanıtlamaz; semantik kontrol ayrıca yapılır.

Üç küçük sözleşme yeterli başlangıçtır:

- Veri kaydı: seri kimliği, tarih/dönem, değer, birim/frekans, boyutlar, kaynak ve kalite durumu.
- İşlem planı: aktif tablo referansı, veri kimlikleri, izinli adımlar ve parametreler, korunacak alanlar, çıktı isteği.
- Tool sonucu: durum, tablo/belge referansı, kaynaklar, uyarılar ve hata bilgisi.

Her ekip üyesi kendi JSON biçimini icat etmeyecek. Ayrıntılı alanlar, bu kararlar seçildikten sonra ortak sözleşme dosyalarında tanımlanacak.

## Kloudeks ve model kararları

Kullanıcıdan öğrenilenler: Kloudeks bulut altyapısı verilmiş; bazı OpenAI modellerine erişim olacak; hatırlandığı kadarıyla Qwen 9B ve 27B seçenekleri bulunuyor. Tam model adları ve özellikleri doğrulanmadı. Parametre sayısından model ailesi, vision yeteneği, kalite veya hız sonucu çıkarılmayacak.

Birbirinden ayrı dört konu var: uygulamanın çalışacağı sunucu, kalıcı veri alanı, modelin nerede çalıştığı ve modele erişilen API protokolü. OpenAI biçimine uyumlu API sunulması, arkasında OpenAI modeli bulunduğu veya OpenAI'nin bütün API özelliklerinin desteklendiği anlamına gelmez.

Önce doküman/panel üzerinden şu bilgiler kaydedilecek:

- Hazır inference endpoint mi, yoksa model çalıştırılacak GPU/VM mi verildi?
- Tam model kimlikleri ve sunulan API protokolü ne?
- Yapılandırılmış JSON şeması, tool çağrısı ve görüntü girişi destekleniyor mu?
- İstek/token kotası, bağlam sınırı, timeout ve eşzamanlılık sınırı ne?
- Uygulama için CPU/RAM/disk, kalıcı alan, dış internet ve yayınlama imkânı ne?

Hazır API varsa başlangıçta model serving altyapısı kurmayacağız. Yalnız GPU varsa serving için ayrı küçük deneme ve iş tahmini gerekir. Sağlanmış bulut bilgisinden hazır GPU veya hazır API sonucu çıkarılmayacak. Yeni bulut satın almak başlangıç planı değildir.

Uygulama sağlayıcıya tek bir adapter üzerinden erişir. İlk sürümde yalnız mevcut sağlayıcının gerçekten sunduğu protokol uygulanır; bütün sağlayıcıları destekleyen genel framework yazılmaz.

Destek varsa şema zorlamalı çıktı veya uygun tool calling kullanılır. Yoksa JSON isteme, uygulamada şema doğrulama ve en fazla bir biçim düzeltme denemesi başlangıç önerisidir. Geçerli plan oluşmazsa araç çalıştırılmaz. OpenAI belgeleri JSON mode ile şema uyumunun farklı olduğunu ve şemaya uygun çıktının da içerik hatası taşıyabileceğini belirtiyor; bu bilgi Kloudeks desteğinin kanıtı değildir. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

Model seçimi küçük ve ortak bir örnek setiyle yapılır: seri seçimi, işlem planı, devam sorusu, belirsizlik ve destekleniyorsa görsel çıkarım. Aynı girdi ve ayarlarla doğru sonuca ulaşma ve toplam süre kaydedilir. En büyük veya en küçük model otomatik seçilmez. Model eğitimi/fine-tuning ve otomatik model routing ilk aşamanın ön şartı değildir.

Vision bulunmazsa resim ihtiyacı kaybolmaz: OCR ile elde edilen metin/tablo yolu değerlendirilir, yetersiz belgeler açıkça belirtilir. Web search erişimi de model API'sinin doğal parçası varsayılmaz; sağlanan veya ayrıca seçilecek arama erişimi gerekir.

## İlk aşamanın “yeterince iyi” sınırı

Teslimde hedef: gerçek kaynaklardan çalışan çok adımlı analiz; tablo sürekliliği; gerekli araçların en az birer anlamlı kullanımı; dört URL formatında temsilî çıkarım; kaynak ve temel hesap doğrulaması; bozuk/yetersiz girdide anlaşılır sonuç; tekrar çalıştırılabilir kurulum.

Taviz verilebilenler: arayüz detayları, gelişmiş retrieval, çoklu model optimizasyonu, yöntem çeşitliliği, yüksek eşzamanlılık ve kapsamlı operasyon panelleri.

Taviz verilmeyenler: gösterilen sayının anlamı ve hesabı, kaynağın dürüstçe belirtilmesi, veri eksikliğinin gizlenmemesi, tabloyu koruma talebi ve model çıktısının kontrolsüz kod olarak çalıştırılmaması.

İlk kabul listesi `tests/fixtures/agent_questions_v1.json` içindeki 21 soruyla başlar; v1 teslim kapsamı aynı fixture içindeki `scope_lock` ile ayrıca sabitlenir. Daha geniş test havuzu ve katı p95 hedefleri sonraki olgunlaştırmadır. Ana senaryoda hâlâ yanlış birim/seri varsa yeni özellikten önce bu hata çözülür. Geniş veri temini ile ilk analiz akışı birlikte ilerler; temin tamamlanmadan hiçbir iş yapamama bağımlılığı kurulmaz.

## Mimari kararlardan sonra repo ve görev düzeni

Ortak repo [Project-Peanottsmor](https://github.com/EmreTutal/Project-Peanottsmor). Görev planı yeniden hazırlanacak; sorumlu ve inceleyen atamalarını ekip belirleyecek. Mimari öneriler, yeni plandaki denemelerle değerlendirilecek. A08 için dosya + küçük manifest kullanımı mümkün; SQLite nihai seçilmiş değildir.

Önerilen belge görevleri:

- `README.md`: amaç, kurulum, çalıştırma ve demo yolu.
- `docs/MIMARI_KARARLAR.md`: seçilen yaklaşım, gerekçe, ertelenenler ve açık kararlar.
- `CONTRIBUTING.md`: tüm ekip için branch, küçük PR, bir ekip arkadaşı incelemesi ve günlük entegrasyon kuralları.
- `docs/SOZLESMELER.md`: ortak veri, plan ve tool arayüzleri.
- `docs/tasks/TASK-XXX.md`: her görev için tek föy; amaç, kapsam dışı, sahip, bağımlılık, çıktı ve bitti koşulu.

Görev durumu için tek kaynak önerisi GitHub Issues/Project; föyde issue bağlantısı ve kalıcı görev tanımı bulunur. Aynı durum bilgisi farklı tablolarda elle tekrarlanmaz. “Task sheet” ilk aşamada sürümlenen Markdown föyüdür; ayrıca Excel/Sheets ihtiyacı doğarsa değerlendirilir.

Repo standartları kısa tutulacak: ortak ortam ve sabit bağımlılıklar; anahtarsız `.env.example`; raw/veri dosyalarının yanlışlıkla git'e eklenmemesi; anlamlı kritik testler; çalışan ana dal; sözleşme değişikliklerinin diğer kişilere bildirilmesi. Büyük kurumsal onay akışları kurulmayacak.

## Sıradaki karar görüşmesi

Önce veri katmanını ve temel işlem sözleşmesini seçelim: kaynağı nasıl saklıyoruz, bir gözlemin kimliği ne, metadata hangi dönüşümlere izin veriyor ve lakehouse hangi snapshot'ı okuyor? Bunlar kesinleştikten sonra agent/tool sınırları, Kloudeks modeli ve arayüz/dağıtım kararı tamamlanır. Sonrasında yol haritası ve görevler bu bağımlılıklardan çıkarılır.
