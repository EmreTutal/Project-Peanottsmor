**Agentic mod ne yapacak**

Kullanıcı bir soru yazar. Qwen bu soruyu alır. Cevabı kendi başına hesaplamaz: önce bir plan kurar (hangi veri, hangi tool, hangi sıra), sonra o tool’ları gerçekten çalıştırır, gelen sonuçlara bakıp gerekirse planı düzeltir, en sonda kullanıcıya cevap verir.

İlgili yüzey yalnız agentic moddur: src/peanottsmor/agent/ ve sitedeki “Agentic mod” kutusu. Recipe seçici, kanonik soru listesi ve diğer analiz yolları bu hedefin parçası değildir. Davranış Acilis_Konusmasi.md ile uyumlu olsun; başka .md dosyasına bakılmasın.