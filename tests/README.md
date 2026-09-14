# Doğrulama

Veri şeması, birim/frekans, join satır sayısı, reel dönüşüm, tablo sürümleri ve kaynak izi için anlamlı kontroller burada yer alacak. Henüz uygulama testi yoktur.

`fixtures/` yalnız küçük, paylaşılabilir ve açıkça etiketlenmiş sentetik/test örnekleri içindir. Büyük veri, anahtar veya gerçek indirme arşivi eklenmez. Gerçek veriyle yapılan kontrollerin raporları `data/quality/` altında tutulur.

`fixtures/agent_questions_v1.json`, veri temini, seri çözümleme, planlama, araç seçimi, hesap, kaynak gösterimi ve güvenlik sınırlarında ortak kullanılacak 21 soruluk kanonik kabul setidir. V1 teslim kapsamı fixture içindeki `scope_lock` alanında ayrıca kilitlidir. Soruların okunabilir açıklaması `docs/ORNEK_AGENT_SORULARI.md` dosyasındadır.
