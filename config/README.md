# Sürümlenen yapılandırma

Burada ekipçe gözden geçirilen, gizli bilgi içermeyen kurallar tutulur. API yanıtı veya indirilen seri kataloğu burada saklanmaz.

- `sources/`: veri ailesi, izinli kaynak adresleri ve çekim seçenekleri. Gerçek endpoint doğrulandıktan sonra kaynak tanımı eklenir.
- `metrics/`: gözden geçirilmiş seri eşleştirmeleri, birim/frekans, stok-akım, kümülatif davranış ve dönüşüm kuralları. Gerçek seri kimlikleri doğrulanmadan yazılmaz.

Dosya adları küçük harf ve snake_case kullanır; örneğin `bddk_monthly.json` veya `housing_credit.json`. Bunlar henüz oluşturulmuş/çalışan yapılandırmalar değildir; içerik sözleşmesi uygulamayla birlikte tanımlanacaktır.

Tam seri kataloğunun indirilen/derlenen sürümü `data/catalog/` içindedir. Böylece büyük ve değişken katalog ile ekip tarafından yönetilen küçük kurallar ayrılır. Kimlik bilgileri ortam değişkenleri veya bulutun gizli bilgi yönetimiyle sağlanır; repoya yazılmaz.
