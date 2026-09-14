# W3 kabul kaydı — tamamlandı

Tarih: **14 Eylül 2026**

Durum: **TAMAMLANDI — mevcut W3 ürün dilimi kullanıcı tarafından kabul edildi.** Kabul kapsamı Q01/Q02 sonuç doğrulaması, referans ay kısıt kapısı, Q20 netleştirme/resume, verified-value renderer ve UI revision bağlantısıdır. Önceki geçici kayıt bu kabul kararıyla güncellenmiştir.

## Tamamlanan ürün dilimi

- Q01/Q02 compiled plan'ındaki verifier kimlikleri registry üzerinden çalışır. Recipe sonucu önce bellekte tutulur; blocking failure veya not-testable sonucunda tablo yayımlanmaz ve session'ın son iyi artifact'ı korunur.
- Ay çıkarıcısı, [23 ifadeli fixture'ın](../../tests/fixtures/reference_month_expressions_v1.json) `exact`, `absent`, `unresolved`, `multiple` durumlarını ve rule kimliklerini ayırır. Q02'de explicit ayın model tarafından düşürülmesi/değiştirilmesi `explicit_constraint_unbound`, kullanıcı adına ay seçilmesi `unexpected_constraint` ile bloke edilir.
- Q20'nin BIST 100/XTUMY çelişkisi URL indirilmeden ve selector çağrılmadan saptanır. LangGraph interrupt sonrası typed seçim aynı run'a resume olur; veri hattı bulunmadığı için sayı yerine `data_limitation` döner. Ürün entry point'i ayrı OS process'leriyle de kontrol edilir.
- `AnswerResponse.session_revision` sonraki UI komutunun `expected_revision` değeridir. Ask ve clarification yolları bayat revision'ı görünür `revision_conflict` olarak döndürür.

## Renderer review'ından gelen üç düzeltme

1. **Cümledeki sayılar:** Recipe `answer_tr` artık yayımlanan metnin kaynağı değildir. Registry geçen property kontrollerine dayanarak `VerifiedValue` üretir. Kapalı Q01/Q02 şablonları yalnız bu değerlerden cümle kurar; claim, requirement, evidence ve value ID'leri birlikte saklanır. Rapor script+sürüm ve material result SHA-256'ına bağlıdır; doğrulamadan sonra tablo/summary değiştirilirse yayın bloke edilir.
2. **Zorunlu caveat:** Renderer politikası nominal/enflasyon uyarısını doğrulama öncesinde ekler. Recipe uyarıyı unutsa da doğru hesap yayımlanabilir. Renderer nominal/reel, referans ay/endeks bazı ve betimsel karşılaştırma caveat'larını yayın aşamasında üretir.
3. **Grade dili:** Q01/Q02 `descriptive` grade'iyle yayımlanır. Mevcut hiçbir grade pozitif nedensellik iddiasına izin vermez; kayıtlı dil politikası çıktı cümlesi ve uyarılara uygulanır. Ana güvence kapalı şablondur; sözlük kontrolü genel doğal dil doğruluğu ispatı değildir. Q03 renderer'ı henüz yoktur.

Yanlış sayılı/nedensellik iddialı recipe cümlesi, eksik caveat, bozuk sayaç, doğrulama sonrası veri değişimi ve nedensellik içeren uyarı fault testleri bulunur. Eski, doğrulamayı atlayan `execute_and_publish` helper'ı kaldırılmıştır.

## Sonraki aşamalara devredilen işler

- **Q02 `unresolved|multiple` genişletmesi:** Mevcut W3 davranışı hesabı bloke edip kesin ayın belirtilmesini istemektir. Persistent `ClarificationView`, typed ay seçenekleri ve aynı run'a resume sonraki genişletme işidir; mevcut fixture testleri sınıflandırma ve kısıt kapısını doğrular.
- **Q20 pending yanıt replay'i:** Aynı ask command'i ikinci kez çalışmaz; fakat ilk opaque token sunucuda düz metin tutulmadığı için replay token'ı yeniden döndüremez. Caller token'ı saklamalıdır. Browser state kaybı ve pending clarification'ın UI'da geri yüklenmesi ayrıca tasarlanacak/test edilecek.
- **Checkpoint/domain kapanışı:** Checkpoint yazımı ile domain command/session kapanışı tek transaction değildir. Bu aradaki process crash ve eşzamanlı resume/finalize davranışı yeniden incelenecek. Token TTL ve principal/resource sahipliği ayrı güvenlik işidir; mevcut yerel session/revision kontrolü bunların tamamlandığı anlamına gelmez.
- **Demo smoke:** Canlı MIA, manuel Streamlit clarification/revision ve temiz-clone kontrolleri demo hazırlığında tekrar yapılacak. Bu kabul kaydındaki otomatik testler fixture selector kullanır.
- **Trace/kapsam:** Ayrı expected-trace fixture paketi ve Q20 evidence card tamamlanmadı. Q21 recipe'si ve Q03 analitik çok-script yolu bu commit'te uygulanmadı; canonical scope lock kabulü verilmedi.
- **Verifier kapsamı:** Property kontrolleri genel matematiksel doğruluk ispatı değildir. Q02 yön kontrolü pinli fiyat endeksinin davranışına bağlıdır. Bağımsız reviewer verifier varsayımlarını ve claim kapsamını tekrar inceleyecek.
- **W4 temizliği:** `single_pass.py` hâlâ ortak execution helper'larını ve public adapter'ı taşır. Dosyanın kaldırılması için W4 taşıma işi açık kalır.

## Doğrulama

Komut: `.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider`

Tam süit: **294 passed, 80 subtests passed, 112,14 saniye**. Son status/evidence ve korunmuş sütun değeri değişikliklerinden sonra ilgili W3, recipe, CLI, contract ve engine regression'ları: **169 passed, 4,07 saniye**. Sonraki aşamalara devredilen işler ayrıca izlenir; test sonuçları onların uygulandığını ifade etmez.
