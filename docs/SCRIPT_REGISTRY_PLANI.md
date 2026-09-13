# Tool ve script kayıt defteri planı

Durum: **revize uygulama planı**. Bu sürüm `ToolName` ile `script_id` ad alanlarını, sonuç zarflarını, sürüm çözümlemeyi, veri önkoşullarını ve deterministik JSON üretimini ayrı sözleşmeler olarak tanımlar.

## 1. Kesin kararlar

1. `ToolName`, hackathon sunumundaki agent'a açık altı üst seviye yeteneğin kapalı sözlüğüdür: `lakehouse`, `web_search`, `web_url`, `anomaly`, `causality`, `change_detection`.
2. `script_id`, bu tool'ların altında çalışan primitive, recipe ve operatör komutlarının ayrı ad alanıdır. `deflate`, `resample` ve `lagged_association` birer `ToolName` değildir.
3. Agent yalnız `ToolSpec` descriptor'larını görür. Primitive'leri doğrudan çağıramaz.
4. Public tool çağrısı `ToolResult`, iç script çalıştırması `ScriptResult` döndürür.
5. Planner ve kayıtlı planlar sürümsüz `script_id` taşımaz; tam `ScriptRef {script_id, version}` taşır.
6. Script giriş uygunluğu yalnız parametre tipiyle sınırlı değildir. Katalog durumu, birim, stok/akım, fiyat bazı, frekans, toplulaştırma kuralı, dönüşüm geçmişi ve asgari gözlem sayısı tipli `input_requirements` ile doğrulanır.
7. `registry.v1.json` için byte düzeyinde kanonik serileştirme ve `.gitattributes` LF kuralı zorunludur.

## 2. İki ad alanı ve açık eşleme

### Public tool ad alanı

`ToolName` yalnız agent'ın çağırdığı sunum katmanını temsil eder:

```python
ToolName = Literal[
    "lakehouse",
    "web_search",
    "web_url",
    "anomaly",
    "causality",
    "change_detection",
]
```

`resolve_series`, `run_recipe`, `inspect_artifact`, `build_chart` ve `verify` tool adı değildir. Bunlar orkestrasyon aksiyonu veya iç script olur ve faz muhafızında ayrı `ActionName` sözlüğüyle izlenir.

### İç script ad alanı

İç kimlikler scriptin yaptığı işi anlatır:

```text
resolve_series
query_series
filter_period
resample
align
join_left
deflate
growth
ratio
detect_anomaly
detect_change_points
lagged_association
verify_result
```

Aynı kavramı anlatan iki kanonik script adı tutulmaz. Public tool adı ile entry script adı farklı olabilir; ilişki `ToolSpec.entry_script_ref` alanında açıkça kaydedilir:

| Public `ToolName` | Kayıtlı entry script | Alt script örnekleri |
|---|---|---|
| `lakehouse` | `run_lakehouse_plan@1.0.0` | `query_series`, `filter_period`, `resample`, `align`, `join_left`, `deflate`, `growth`, `ratio` |
| `web_search` | `run_web_search@1.0.0` | kaynak arama ve belge kaydı |
| `web_url` | `route_web_url@1.0.0` | `extract_pdf_table`, `extract_spreadsheet`, `extract_image` |
| `anomaly` | `detect_anomaly@1.0.0` | anomali primitive'leri |
| `causality` | `lagged_association@1.0.0` | varsayım kontrolleri, gecikme taraması |
| `change_detection` | `detect_change_points@1.0.0` | kırılma primitive'leri |

`verify_result` ve `build_chart` agent tool'u değildir. Orchestrator bunları sonuç doğrulama ve sentez fazlarında iç aksiyon olarak çağırır.

## 3. Ayrı sonuç zarfları

Ortak alanlar tek taban sözleşmede tutulur; kimlik alanı sınırda ayrılır:

```python
class ExecutionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: ExecutionStatus
    artifact_ids: list[str] = Field(default_factory=list)
    summary: dict[str, object] = Field(default_factory=dict)
    evidence_ids: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    warnings_tr: list[str] = Field(default_factory=list)
    error_code: str | None = None
    retryable: bool = False


class ToolResult(ExecutionResult):
    tool_name: ToolName


class ScriptRef(BaseModel):
    script_id: str
    version: str


class ScriptResult(ExecutionResult):
    script_ref: ScriptRef
```

Sonuç ilişkisi:

```text
Agent → ToolRequest(tool_name="causality")
            │
            └── lagged_association@1.0.0 → ScriptResult
                         │
                         └── public tool adapter → ToolResult(tool_name="causality")
```

Bir primitive'in `ToolResult.tool_name` alanına kendisini sığdırması gerekmez. Public adapter, child `ScriptResult` kayıtlarını run trace'e ekler ve kullanıcıya dönecek tek `ToolResult` zarfını üretir.

## 4. Tür ile audience yapısal olarak bağlanır

`kind` ve `audience` iki serbest alan olmayacak. Ayrıştırılmış union kullanılarak geçersiz kombinasyon model seviyesinde imkânsız hale getirilecek:

```python
class PrimitiveSpec(ScriptSpecBase):
    kind: Literal["primitive"] = "primitive"
    audience: Literal["compiler"] = "compiler"
    result_contract: Literal["ScriptResult"] = "ScriptResult"


class RecipeSpec(ScriptSpecBase):
    kind: Literal["recipe"] = "recipe"
    audience: Literal["planner"] = "planner"
    result_contract: Literal["ScriptResult"] = "ScriptResult"


class CommandSpec(ScriptSpecBase):
    kind: Literal["command"] = "command"
    audience: Literal["operator"] = "operator"
    result_contract: Literal["ScriptResult"] = "ScriptResult"


class ToolSpec(ExecutableSpecBase):
    kind: Literal["tool"] = "tool"
    audience: Literal["agent"] = "agent"
    tool_name: ToolName
    entry_script_ref: ScriptRef
    result_contract: Literal["ToolResult"] = "ToolResult"
    allowed_phases: tuple[Phase, ...] = Field(min_length=1)
```

Registry tipi:

```python
ExecutableSpec = Annotated[
    PrimitiveSpec | RecipeSpec | CommandSpec | ToolSpec,
    Field(discriminator="kind"),
]
```

Böylece `kind="primitive", audience="agent"`, boş `allowed_phases` veya primitive üzerinde `result_contract="ToolResult"` parse aşamasında reddedilir.

## 5. Ortak metadata ve parametre şeması

Her dışarıdan çalıştırılabilir tanımda aşağıdaki alanlar bulunur:

```python
class ExecutableSpecBase(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    name_tr: str = Field(min_length=3)
    description_tr: str = Field(min_length=20)
    parameters_schema: dict[str, object]
    lifecycle: Literal["experimental", "stable", "deprecated"]
    timeout_seconds: int = Field(ge=1, le=300)
    tags: tuple[str, ...] = ()


class ScriptSpecBase(ExecutableSpecBase):
    script_ref: ScriptRef
    allowed_phases: tuple[Phase, ...] = Field(min_length=1)
    input_requirements: tuple[InputRequirement, ...] = ()
```

Parametre şeması elle JSON olarak yazılmaz. Her script veya tool için Pydantic `Params` modeli tanımlanır; descriptor `Params.model_json_schema(mode="validation")` ile üretilir.

Kurallar:

- Bütün `Params` modelleri `extra="forbid"` kullanır.
- Varsayılanı olmayan alanlar JSON Schema `required` listesine otomatik girer.
- Her parametre `Field(description=...)` taşır.
- Sabit seçenekler `Literal` veya enum olur.
- Sayı ve listelerde aralık/uzunluk sınırı bulunur.
- Agent'a açık parametrelerde serbest SQL, Python, shell komutu, `Any`, ham dosya yolu veya kontrolsüz `dict` bulunmaz.
- Veri girdileri ham yol yerine `artifact_id`, `series_id` veya `snapshot_id` alır.

## 6. Veri önkoşulları

JSON Schema yalnız sözdizimini doğrular. Analizin veri bakımından geçerli olup olmadığını `input_requirements` belirler.

İlk requirement türleri:

| Requirement | Kontrol ettiği alan |
|---|---|
| `catalog_status` | `series_registry.csv.status` / gelecekteki `SeriesMeta.status` |
| `measure_type` | stok, akım, oran, endeks, faiz |
| `unit` | `TRY_million`, `TRY_thousand`, yüzde, endeks gibi birim ailesi |
| `frequency` | özgün ve hedef frekans |
| `aggregation_rule` | `last_observation`, `mean`, `sum`, `as_is` |
| `price_basis` | nominal, reel veya uygulanamaz |
| `required_transform` | artifact lineage içinde `deflate` gibi zorunlu dönüşüm |
| `minimum_observations` | yöntem için asgari ortak gözlem |
| `minimum_overlap` | iki veya daha fazla girdinin ortak dönemi |

Örnek:

```json
{
  "script_ref": {"script_id": "growth", "version": "1.0.0"},
  "input_requirements": [
    {
      "kind": "catalog_status",
      "input": "series_ids[*]",
      "allowed": ["ready"]
    },
    {
      "kind": "price_basis",
      "input": "columns[*]",
      "when": {"unit_pattern": "^TRY_", "comparison": "over_time"},
      "allowed": ["real"],
      "satisfied_by_transform": "deflate"
    },
    {
      "kind": "minimum_observations",
      "input": "columns[*]",
      "minimum": 12
    }
  ]
}
```

Global katalog politikası script tarafından gevşetilemez:

- `definition_mismatch`, `needs_definition_check` ve `pending_direct_source` durumları analiz çalıştırmasını engeller.
- `comparison_only` yalnız açık karşılaştırma/diagnostic akışında kullanılabilir ve kullanıcı iddiasının ana kanıtı olamaz.
- `insufficient_coverage` istenen pencereyi kapsamazsa `inconclusive` döner; sessiz kırpma yapılmaz.
- Bilinmeyen veya `to_be_defined` toplulaştırma kuralıyla frekans dönüşümü yapılmaz.

İki doğrulama aşaması vardır:

1. **Registry load:** requirement'ın işaret ettiği parametre yolu JSON Schema'da var mı, değerler tanımlı enumlara uyuyor mu?
2. **Dispatch:** gerçek `SeriesMeta`, artifact `ColumnSpec` ve lineage requirement'ları karşılıyor mu?

Başarısız precondition handler'ı çalıştırmaz. Sonuç `ScriptResult(status="invalid" | "inconclusive")` olur ve hangi kuralın geçmediği `error_code` ile assertion kaydına bağlanır.

## 7. Tam sürüm çözümleme

```python
class ScriptRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    script_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
```

Kurallar:

- Planner'a yalnız `lifecycle="stable"` descriptor'lar gönderilir.
- Planner tam `ScriptRef` üretir. `PlanStep` sürümsüz `operation` yerine `script_ref` taşır.
- “En güncel stable” seçimi descriptor hazırlanırken bir kez yapılır. Dispatch sırasında dinamik latest çözümlemesi yapılmaz.
- Validated plan; `registry_revision`, exact `ScriptRef` değerleri ve plan hash'ini taşır.
- Eski run yeniden oynatılırken kaydedilmiş exact sürümler kullanılır. Sürüm registry'de yoksa başka sürüme sessiz geçilmez.
- Deprecated sürüm yeni planlara gösterilmez; eski run replay'i için tutulabilir.

## 8. Registry yapısı

```text
src/peanottsmor/
  contracts/
    execution.py           # ortak ExecutionResult
    script.py              # ScriptRef ve ScriptResult
    tool.py                # altı public ToolName, ToolRequest, ToolResult
    executable.py          # spec union ve input requirement tipleri
  tools/
    registry.py            # register, lookup, filtreleme ve dispatch
    export_schema.py       # kanonik JSON exportu
  analytics/
    primitives/
    recipes/
config/
  scripts/
    registry.v1.json
.gitattributes
```

Python registry kaydı:

```python
ScriptDefinition(
    spec=PrimitiveSpec(...),
    params_model=ResampleParams,
    handler=resample,
)
```

Registry açılışta şunları reddeder:

- tekrar eden `script_id + version` veya `ToolName`;
- boş faz listesi gereken bir spec;
- geçersiz kind/audience/result kombinasyonu;
- eksik ad veya açıklama;
- açıklamasız parametre;
- requirement'ın işaret ettiği bilinmeyen parametre yolu;
- agent yüzeyinde yasaklı parametre tipi;
- bulunmayan veya stable olmayan `entry_script_ref`;
- global katalog politikasını gevşeten requirement;
- handler ve `Params`/result sözleşmesi uyumsuzluğu.

## 9. Çalıştırma akışı

```text
Kullanıcı sorusu
  → tool/recipe adayları aktif faz ve konuya göre filtrelenir
  → planner tam ScriptRef + arguments içeren plan üretir
  → phase guard
  → exact version lookup
  → Params.model_validate(arguments)
  → input requirements: catalog + artifact schema + lineage
  → handler(validated_params, execution_context)
  → ScriptResult doğrulaması
  → public adapter gerekiyorsa ToolResult üretir
  → evidence ve completion kontrolleri
```

`ToolRequest.arguments` public zarf olarak kalır; public tool adapter kendi `Params` modeliyle doğrular. Recipe içindeki her child script de kendi `Params` ve `input_requirements` kontrollerinden geçer.

## 10. Byte-deterministik registry exportu

`config/scripts/registry.v1.json` aşağıdaki tek fonksiyonla yazılır:

```python
payload = canonicalize_registry(registry)
text = json.dumps(
    payload,
    ensure_ascii=False,
    sort_keys=True,
    indent=2,
    allow_nan=False,
    separators=(",", ": "),
) + "\n"
path.write_text(text, encoding="utf-8", newline="\n")
```

Kanonikleştirme kuralları:

- Registry kayıtları `(namespace, id, semantic_version)` ile sıralanır.
- Set anlamındaki diziler (`required`, `enum`, `allowed_phases`, `tags`, izin listeleri) sıralanır ve tekilleştirilir.
- Örnekler, recipe adımları ve kullanıcıya gösterilen sıralı listelerin sırası korunur.
- Exportta `generated_at`, mutlak yol veya ortamdan gelen dinamik değer bulunmaz.
- UTF-8, BOM'suz, `ensure_ascii=False`, LF satır sonu ve dosya sonunda tek newline kullanılır.
- Yazım geçici dosya + atomic replace ile yapılır.

`.gitattributes`:

```gitattributes
config/scripts/*.json text eol=lf
config/scripts/*.schema.json text eol=lf
```

CI aynı exportu geçici dosyaya üretip repodaki dosyayla byte karşılaştırır. Önce newline normalize edip farkı gizlemez.

## 11. İlk kapsam

20 soruluk kabul setinden çıkan script aileleri:

| Grup | İlk scriptler |
|---|---|
| Veri seçimi | `resolve_series`, `query_series`, `filter_period` |
| Hizalama | `resample`, `align`, `join_left` |
| Dönüşüm | `deflate`, `growth`, `ratio`, `share`, `lag` |
| Analiz | `detect_anomaly`, `detect_change_points`, `lagged_association` |
| İl analizi | `rank_provinces`, `calculate_per_capita`, `calculate_concentration` |
| Web/URL | `run_web_search`, `route_web_url`, `extract_pdf_table`, `extract_spreadsheet`, `extract_image` |
| Çıktı/kanıt | `build_chart`, `build_evidence_card`, `verify_result` |

Q01-Q03 için gereken dikey dilim önce tamamlanır. Kalan scriptler Q04-Q20 gereksinimlerine göre eklenir.

## 12. Revize uygulama sırası

| Sıra | İş paketi | Çıktı | Bitti koşulu |
|---:|---|---|---|
| S00 | Ad alanı ve zarf ayrımı | Public `ToolName`, `ActionName`, `ScriptRef`, `ScriptResult` | Primitive adı `ToolResult.tool_name` alanına ihtiyaç duymuyor; mevcut faz testleri yeni ActionName ile geçiyor |
| S01 | Spec ve requirement sözleşmeleri | Discriminated spec union + tipli precondition modelleri | Boş faz, geçersiz audience ve unsafe katalog durumu reddediliyor |
| S02 | Registry çekirdeği | `register`, exact `lookup`, filtreleme, dispatch | Bilinmeyen sürüm, çift kayıt, geçersiz params ve başarısız precondition handler öncesi reddediliyor |
| S03 | Kanonik export | Exporter + `.gitattributes` + `registry.v1.json` | Linux ve Windows'ta aynı byte çıktısı; çalışma ağacı temiz kalıyor |
| S04 | Katalog entegrasyonu | `SeriesMeta.status`, aggregation ve lineage kontrolleri | `definition_mismatch` analizde çalışmıyor; nominal TRY zaman karşılaştırması gerekli reel dönüşüm olmadan geçmiyor |
| S05 | Konut dikey dilimi | Q01-Q03 script ve recipe tanımları | Üç soru exact script sürümleri ve precondition kanıtlarıyla çalışıyor |
| S06 | Kapsam genişletme | Q04-Q20 scriptleri | Her soru tanımlı tool → recipe → script zincirine eşlenmiş |
| S07 | Planner/UI entegrasyonu | Filtrelenmiş stable descriptor | Agent yalnız public tool'ları, planner yalnız izinli stable recipe'leri görüyor |
| S08 | CI kapısı | Schema, export, policy ve mapping testleri | Eksik açıklama, sahte diff, unsafe input veya sürümsüz plan PR'ı durduruyor |

Bağımlılık sırası:

```text
S00 → S01 → S02 → S03
             ├── S04 → S05 → S07
             └──────── S06 ─┘
S03 + S04 + S05 + S06 + S07 → S08
```

## 13. PR kontrol listesi

- [ ] Public tool adı ile iç script adı doğru namespace'te.
- [ ] Exact `ScriptRef` ve lifecycle tanımlı.
- [ ] Türkçe ad ve davranış sınırını anlatan açıklama var.
- [ ] `Params` modeli `extra="forbid"` kullanıyor.
- [ ] Her parametrenin tipi, açıklaması ve sınırı var.
- [ ] JSON Schema `required` ve `additionalProperties=false` alanları doğru.
- [ ] `allowed_phases` gerekiyorsa boş değil.
- [ ] Kind/audience/result kombinasyonu yapısal olarak geçerli.
- [ ] Katalog durumu, birim, stok/akım, frekans ve aggregation önkoşulları tanımlı.
- [ ] Parasal zaman karşılaştırmasında nominal/reel politika açık.
- [ ] Geçerli örnek, eksik alan, yanlış tip, bilinmeyen alan ve precondition failure testleri var.
- [ ] Veri yetersizliğinde `inconclusive`, geçersiz semantikte `invalid` dönüyor.
- [ ] Sayısal bulgular evidence kimliğine bağlanıyor.
- [ ] En az bir `Qxx` sorusuna veya açık bir operasyon ihtiyacına eşleniyor.
- [ ] Kanonik registry exportu güncel ve byte kontrolü geçiyor.

## 14. Sürümleme

- Açıklama veya örnek düzeltmesi patch sürümdür.
- Geriye uyumlu opsiyonel parametre minor sürümdür.
- Parametre kaldırma, yeniden adlandırma, tip veya anlam değişikliği major sürümdür.
- Yeni planlar yalnız stable sürümü görür; deprecated sürüm yalnız replay için kalabilir.
- Her run `registry_revision`, public tool adı, exact child `ScriptRef` değerleri ve precondition sonuçlarını kaydeder.

Bu ayrımın ana sonucu şudur: Tool katmanı agent'ın dar yetki yüzeyidir; script registry ise içerideki çalıştırılabilir yapı taşlarını sürüm, veri uygunluğu ve kanıt şartlarıyla yönetir.
