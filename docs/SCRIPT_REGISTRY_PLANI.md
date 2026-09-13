# Script kayıt defteri ve JSON Schema planı

Durum: **uygulama planı**. Bu belge, agent veya operatör tarafından doğrudan çalıştırılabilen her yeteneğin nasıl tanımlanacağını ve doğrulanacağını belirler.

## 1. “Script” sınırı

Her Python fonksiyonunu agent'a açmak doğru değildir. Bu projede **script**, dışarıdan doğrudan çağrılabilen sürümlü bir yetenektir:

| Tür | Örnek | Kayıt zorunlu mu? | Kim görür? |
|---|---|---:|---|
| `primitive` | `resample`, `deflate`, `growth` | Evet | Recipe derleyicisi |
| `recipe` | `housing_causal_screen`, `anomaly` | Evet | Planner ve orchestrator |
| `tool` | `lakehouse`, `web_url`, `causality` | Evet | Agent |
| `command` | `bddk-monthly`, `evds`, `first-slice` | Evet | İnsan/CI |
| İç yardımcı | tarih ayrıştırıcı, hash fonksiyonu | Hayır | Yalnız uygulama kodu |

Bu ayrım registry'nin yüzlerce iç fonksiyonla dolmasını ve modelin gereksiz yetki görmesini önler.

## 2. Tek kaynak ilkesi

Parametre şeması elle JSON olarak yazılmayacak. Her script için Pydantic `Params` modeli tanımlanacak; JSON Schema bu modelden üretilecek.

```text
Pydantic Params modeli
        │
        ├── runtime input validation
        ├── agent/tool descriptor
        ├── UI form generation
        └── config/scripts/registry.v1.json exportu
```

Bu sayede tip, zorunlu alan, varsayılan değer ve açıklama tek yerde tutulur. Elle düzenlenen JSON ile Python imzasının zamanla ayrışması engellenir.

## 3. Her script için zorunlu metadata

`src/peanottsmor/contracts/script.py` altında aşağıdaki sözleşme oluşturulacak:

```python
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .run import Phase


class ScriptSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    script_id: str = Field(
        pattern=r"^[a-z][a-z0-9_]*$",
        description="Kararlı makine kimliği; örnek: resample",
    )
    version: str = Field(
        pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$",
        description="Semantik sürüm; örnek: 1.0.0",
    )
    name_tr: str = Field(min_length=3, description="Arayüzde gösterilen kısa ad")
    description_tr: str = Field(
        min_length=20,
        description="Ne yaptığı, ne yapmadığı ve çıktısının anlamı",
    )
    kind: Literal["primitive", "recipe", "tool", "command"] = Field(
        description="Çalıştırılabilir yeteneğin mimari türü",
    )
    audience: Literal["agent", "operator", "internal"] = Field(
        description="Descriptor'ı görmesine izin verilen çağırıcı",
    )
    allowed_phases: list[Phase] = Field(
        default_factory=list,
        description="Scriptin çağrılabildiği orchestrator fazları",
    )
    timeout_seconds: int = Field(
        ge=1,
        le=300,
        description="Tek çağrı için çalışma süresi sınırı",
    )
    parameters_schema: dict[str, object] = Field(
        description="Params modelinden otomatik üretilen JSON Schema",
    )
    result_contract: Literal["ToolResult"] = Field(
        default="ToolResult",
        description="Handler sonucunun ortak zarfı",
    )
    tags: list[str] = Field(
        default_factory=list,
        description="Arama ve descriptor filtreleme etiketleri",
    )
```

`parameters_schema`, script kaydedilirken `Params.model_json_schema(mode="validation")` ile doldurulur. Handler'ın modül veya dosya yolu agent'a verilen descriptor'a eklenmez; callable yalnız Python registry'sinde tutulur.

### Zorunlu alan kuralları

- Varsayılan değeri olmayan `Params` alanları JSON Schema'nın `required` listesine otomatik girer.
- İsteğe bağlı alanlar açıkça `None` veya varsayılan değer taşır.
- Bütün modeller `extra="forbid"` kullanır. Tanımsız parametreler çalıştırılmaz.
- Her parametrede `Field(description=...)` bulunur.
- Sayılar için uygun `ge`, `gt`, `le` veya `lt`; metin ve listeler için uygun uzunluk sınırı tanımlanır.
- Serbest `dict`, `Any`, SQL, Python kodu, shell komutu ve modelden gelen dosya yolu agent'a açık script parametresi olamaz.
- Seçenek kümesi sabitse `Literal` veya enum kullanılır.
- `artifact_id`, `series_id`, `snapshot_id` gibi alanlar ham yol yerine kayıtlı kimlik alır.

## 4. Örnek script tanımı

```python
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResampleParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    artifact_id: str = Field(min_length=1, description="Girdi tablo artifact kimliği")
    version: int = Field(ge=1, description="Girdi artifact sürümü")
    columns: list[str] = Field(
        min_length=1,
        description="Dönüştürülecek kayıtlı sütun adları",
    )
    target_frequency: Literal["W", "M", "Q"] = Field(
        description="Hedef zaman frekansı",
    )
    aggregation: Literal["mean", "sum", "last"] = Field(
        description="Frekans dönüşüm yöntemi",
    )
```

Üretilen descriptor'ın sadeleştirilmiş JSON karşılığı:

```json
{
  "script_id": "resample",
  "version": "1.0.0",
  "name_tr": "Frekans dönüştürme",
  "description_tr": "Bir tablo sütununu kayıtlı toplulaştırma yöntemiyle haftalık, aylık veya üç aylık frekansa dönüştürür.",
  "kind": "primitive",
  "audience": "internal",
  "allowed_phases": ["recipe_execution"],
  "timeout_seconds": 30,
  "parameters_schema": {
    "type": "object",
    "additionalProperties": false,
    "properties": {
      "artifact_id": {
        "type": "string",
        "minLength": 1,
        "description": "Girdi tablo artifact kimliği"
      },
      "version": {
        "type": "integer",
        "minimum": 1,
        "description": "Girdi artifact sürümü"
      },
      "columns": {
        "type": "array",
        "minItems": 1,
        "items": {"type": "string"},
        "description": "Dönüştürülecek kayıtlı sütun adları"
      },
      "target_frequency": {
        "enum": ["W", "M", "Q"],
        "type": "string",
        "description": "Hedef zaman frekansı"
      },
      "aggregation": {
        "enum": ["mean", "sum", "last"],
        "type": "string",
        "description": "Frekans dönüşüm yöntemi"
      }
    },
    "required": [
      "artifact_id",
      "version",
      "columns",
      "target_frequency",
      "aggregation"
    ]
  },
  "result_contract": "ToolResult"
}
```

## 5. Registry yapısı

Kod yerleşimi:

```text
src/peanottsmor/
  contracts/
    script.py              # ScriptSpec ve ortak tipler
  tools/
    registry.py            # register, lookup, list ve dispatch
    export_schema.py       # deterministik JSON exportu
  analytics/
    primitives/
      resample.py          # Params + handler + kayıt
    recipes/
      housing_causal_screen_v1.py
config/
  scripts/
    registry.v1.json       # üretilen, repoda sürümlenen katalog
```

Kayıt nesnesi üç parçayı birlikte tutar:

```python
ScriptDefinition(
    spec=ScriptSpec(...),
    params_model=ResampleParams,
    handler=resample,
)
```

Registry açılışta aşağıdaki hatalarda uygulamayı durdurur:

- aynı `script_id + version` ikinci kez kaydedilmişse;
- ad veya açıklama boşsa;
- bir parametrenin açıklaması yoksa;
- handler asenkron/senkron sözleşmeyle uyuşmuyorsa;
- agent'a açık parametrelerde yasaklı alan veya tip varsa;
- izin verilen faz tanımsızsa.

## 6. Çalıştırma akışı

```text
Kullanıcı sorusu
  → planner: script_id + arguments önerir
  → phase guard: script bu fazda kullanılabilir mi?
  → registry lookup: kimlik ve sürüm kayıtlı mı?
  → Params.model_validate(arguments)
  → handler(validated_params, execution_context)
  → ToolResult doğrulaması
  → evidence/completion kontrolleri
```

`ToolRequest.arguments` genel zarf olarak kalabilir; dispatch öncesinde ilgili scriptin `Params` modeliyle ikinci kez doğrulanır. Böylece mevcut `ToolRequest` sözleşmesi bozulmadan script bazlı tip güvenliği eklenir.

Planner'a bütün registry verilmez. Orchestrator yalnız aktif fazda izinli ve kullanıcının sorusuyla ilgili küçük bir descriptor listesi gönderir. `command` ve `internal` audience değerleri model bağlamına hiçbir zaman girmez.

## 7. İlk registry kapsamı

20 soruluk kabul setinden çıkan ilk script listesi:

| Grup | İlk scriptler |
|---|---|
| Veri seçimi | `resolve_series`, `query_series`, `filter_period` |
| Hizalama | `resample`, `align`, `join_left` |
| Dönüşüm | `deflate`, `growth`, `ratio`, `share`, `lag` |
| Analiz | `detect_anomaly`, `detect_change_points`, `lagged_association` |
| İl analizi | `rank_provinces`, `calculate_per_capita`, `calculate_concentration` |
| Web/URL | `web_search`, `fetch_url`, `extract_pdf_table`, `extract_spreadsheet`, `extract_image` |
| Çıktı/kanıt | `build_chart`, `build_evidence_card`, `verify_result` |

Bu liste bir anda uygulanmayacak. Q01-Q03 için gereken dikey dilim önce tamamlanır; sonra Q04-Q20 kapsamına göre registry genişletilir.

## 8. Uygulama sırası

| Sıra | İş paketi | Çıktı | Bitti koşulu |
|---:|---|---|---|
| S01 | Sözleşme | `ScriptSpec`, örnek `Params` modeli | JSON Schema; tip, açıklama ve `required` alanlarını doğru üretiyor |
| S02 | Registry çekirdeği | `register`, `get`, `list`, `dispatch` | Bilinmeyen script, çift kayıt ve geçersiz parametre deterministik reddediliyor |
| S03 | Schema exportu | `config/scripts/registry.v1.json` | Aynı koddan her çalıştırmada byte olarak aynı JSON çıkıyor |
| S04 | Konut dikey dilimi | Q01-Q03 için gereken script tanımları | Üç soru yalnız kayıtlı scriptlerle planlanıp yürütülebiliyor |
| S05 | Kapsam genişletme | Q04-Q20 scriptleri | Her soru en az bir script/recipe zincirine eşlenmiş |
| S06 | UI/planner entegrasyonu | Filtrelenmiş public descriptor | Agent yalnız aktif fazdaki agent audience scriptlerini görüyor |
| S07 | CI kapısı | Registry ve şema testleri | Eksik açıklama, uyumsuz export veya geçersiz örnek PR'ı durduruyor |

Bağımlılık sırası:

```text
S01 → S02 → S03
        ├── S04 → S06
        └── S05 ─┘
S03 + S04 + S05 + S06 → S07
```

## 9. Her yeni script için PR kontrol listesi

- [ ] Kararlı `script_id`, semantik sürüm, Türkçe ad ve açıklama var.
- [ ] `Params` modeli `extra="forbid"` kullanıyor.
- [ ] Her parametrenin tipi, açıklaması ve sınırı var.
- [ ] Zorunlu alanlar varsayılmıyor; JSON Schema `required` listesinde görünüyor.
- [ ] Geçerli örnek, eksik zorunlu alan, yanlış tip ve bilinmeyen alan testleri var.
- [ ] Beklenen veri yetersizliğinde exception yerine `ToolResult(status="inconclusive")` dönüyor.
- [ ] Üretilen her sayısal bulgu evidence kimliğine bağlanıyor.
- [ ] Script en az bir `Qxx` kabul sorusuna veya açık bir operasyon ihtiyacına eşleniyor.
- [ ] `registry.v1.json` yeniden üretildi ve diff gözden geçirildi.

## 10. CI kontrolleri

İlk aşamada dört test yeterlidir:

1. **Registry bütünlüğü:** kimlikler benzersiz, sürümler geçerli ve açıklamalar dolu.
2. **Schema bütünlüğü:** her property açıklamalı; gerekli alanlar `required` içinde; `additionalProperties=false`.
3. **Runtime doğrulaması:** yanlış tip, eksik alan ve bilinmeyen alan handler çalışmadan reddediliyor.
4. **Kabul seti eşlemesi:** `agent_questions_v1.json` içindeki her soru tanımlı bir script veya recipe zincirine bağlanıyor.

Schema exportu CI'da yeniden üretilir. Çalışma ağacında fark oluşursa PR başarısız olur; geliştirici güncel registry dosyasını commit etmek zorundadır.

## 11. Sürümleme kararı

- Açıklama veya örnek düzeltmesi: patch sürüm.
- Geriye uyumlu opsiyonel parametre: minor sürüm.
- Parametre kaldırma, yeniden adlandırma, tip veya anlam değişikliği: major sürüm.
- Eski sürüm, onu kullanan kayıtlı plan/artifact yeniden üretilebildiği sürece registry'de tutulur.
- Her analiz çalışması kullandığı `registry_revision` ve script sürümlerini manifest'e yazar.

Bu yapı, isim ve şemayı yalnız dokümantasyon olmaktan çıkarır. Aynı tanım planner bağlamını, runtime doğrulamasını, UI formunu, CI kontrolünü ve yeniden üretim kaydını besler.
