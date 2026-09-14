# LangGraph adapter ve checkpoint kabulü — W2

Tarih: **14 Eylül 2026**. Temel commit: `ef31d20` (W1).
Sonuç: **PASS — public `answer_question()` Q01/Q02'yi graph üzerinden çalıştırıyor.**

Bu kayıt W0 canlı smoke'unun yerine geçmez. W0 gerçek MIA çağrısıyla sayıları
kanıtladı; burada kanıtlanan şey runtime'dır: checkpoint, oturum durumu, komut
tekilliği ve faz grafiği. Bu yüzden testler sabit bir selector fixture'ı kullanır
ve **tek bir model çağrısı yapılmaz** — kota harcanmaz, sonuçlar deterministiktir.

## Ne değişti

| Dosya | Rol |
|---|---|
| `orchestration/state_store.py` | `sessions` + `domain_commands`; komut tekilliği ve bayat yazım reddi |
| `orchestration/graph_state.py` | Checkpoint'e yazılan alan kümesi; TypedDict + eşlenik Pydantic modeli |
| `orchestration/langgraph_adapter.py` | Dört node'luk `StateGraph`, `SqliteSaver`, `run_question()` |
| `orchestration/single_pass.py` | Gövde yardımcılara ayrıldı; `answer_question()` graph'a delege ediyor |
| `ui/app.py` | Oturum kimliği ve içerikten türetilen komut kimliği |

Tek yerel dosya: `runtime/state/orchestrator.sqlite3`. `SqliteSaver` kendi
checkpoint tablolarını yönetir; proje yalnız iki küçük tablo ekler. Plandaki
şemaya göre tek ekleme `domain_commands.session_id`, hangi oturumun revision'ının
ilerleyeceğini bilmek için.

## Graph

```text
START → select_recipe → validate_plan → execute_step → finish → END
                ↓              ↓              ↓
             INCONCLUSIVE (herhangi bir node koşuyu durdurabilir)
```

`thread_id = run_id`. Her node `from_graph_state` ile girdisini, `advance()` ile
çıkışını doğrular; `StateGraph`'ın kendi Pydantic doğrulamasına güvenilmez.
Faz atlanamaz: `advance()` `ALLOWED_TRANSITIONS`'ı zorunlu kılar.

## Ölçülen koşular

Q01 (`analyze_housing_credit_rate@1.0.0`) tek process'te:

```text
checkpoint sayısı : 6   (node sınırı başına bir tane, artı girdi öncesi boş olan)
faz izi           : classify → method_grounding → plan_validation
                    → recipe_execution → completed
step_id           : step_1_analyze_housing_credit_rate
plan_version      : 1
context_package_id: ctx_… (payload hash'inden türetilir)
produced_artifact : v1
```

`series_grounding`, `result_verification`, `evidence_binding` ve `synthesis`
node içi geçişlerdir, bu yüzden ayrı checkpoint üretmezler. Bunlar W3'te gerçek
içerik kazanır.

## Dört garanti

Hepsi `tests/test_orchestration_graph.py`'de, gerçek process sınırında:

| Garanti | Kanıt |
|---|---|
| Process restart | A process'i Q01 → v1; **B process'i** aynı SQLite'ı okuyup Q02 → aynı artifact v2, `parent` v1; oturum revision 2 |
| Duplicate command | Yeni process, selector'a hiçbir karar verilmeden: `selector_calls: 0`, cevap ilk koşudan, revision 1'de kalır |
| Revision conflict | `expected_revision=0` iken oturum 1'de: `revision_conflict`, artifact yok, selector çağrılmaz, oturum bozulmaz |
| Node re-entry | Tamamlanmış thread'e yeniden `invoke`: checkpoint 6 → 6, hiçbir node çalışmaz |

Ek olarak: checkpoint'te ham soru bulunmadığı (`question_sha256` 64 hex, soru
metni yok), aynı seçimin aynı `execution_fingerprint`'i ürettiği, desteklenmeyen
sorunun ve aktif tablosuz devam sorusunun artifact yayınlamadan `inconclusive`
bittiği ayrıca doğrulanır.

Interrupt/resume yolu W2'de yoktur; o garanti hâlâ
[Q20 spike'ının](LANGGRAPH_Q20_SPIKE.md) iki-process testiyle kanıtlıdır ve W3'te
ürün koduna girer.

## Bilinçli davranış değişikliği

Modelin uydurduğu bir script adı eskiden `script_not_registered` dönüyordu, çünkü
registry lookup önce çalışıyordu. Artık plan derlemesi önce çalışır:

- kayıtsız isim → `unsupported_question`
- kayıtlı ismin kayıtsız sürümü → `script_not_registered`

İkisi de `invalid` döner ve artifact yayınlamaz. Ayrım W1'de bilinçli yapıldı;
her ikisi de ayrı testle sabitlendi. Bunun dışındaki bütün hata kodları,
statüler ve Türkçe mesajlar single-pass yolundaki hâliyle aynıdır.

## Kurulum kontrolü

Temiz sanal ortam, kaynak ağacın kopyasından:

```text
pip install .                      → import peanottsmor.orchestration çalışır,
                                     langgraph kurulu değil (lazy import doğrulandı)
pip install .[ui,orchestration]    → langgraph + streamlit 1.63.0,
                                     LANGGRAPH_STRICT_MSGPACK=true,
                                     peanottsmor.ui.app import edilebilir
```

Temel kurulumun bozulmaması bir tasarım kararıdır: LangGraph opsiyonel extra'da
kaldığı için adapter onu modül seviyesinde değil fonksiyon içinde import eder.

## Test durumu

```text
160 passed in 83.41s (bu makinedeki son W2 koşusu)
```

W1 commitinde 116 test geçiyordu. W2 graph ve state-store kapsamı ile iki UI
oturum/komut kimliği testi eklendi. Graph testleri her restart garantisini gerçek
alt-process sınırında çalıştırdığı için süit yaklaşık 15 saniyeden 72–84 saniye
aralığına çıktı; süre process scheduling'e göre değişiyor. Bu testler aynı process
içine alınmayacak, çünkü o durumda restart kabulü kanıtlanmış olmaz.

## Kapanmayanlar

- `expected_revision` UI'ya bağlanmadı. Bunun için `answer_question()`'ın oturum
  revision'ını geri döndürmesi gerekir; doğal yeri UI'nın clarification durumu
  kazandığı W3'tür. API seviyesinde çalışır ve test edilmiştir.
- `single_pass.py` hâlâ duruyor. W4 commit'inde gövde node'lara taşınır ve dosya
  aynı commit'te silinir.
