# LangGraph Q20 checkpoint/resume spike sonucu

Tarih: **14 Eylül 2026**

Karar: **PASS — L3 orchestration runtime olarak dar LangGraph adapter'ı kullanılacak.**

## Deney sorusu

`StateGraph + SqliteSaver`, Q20'nin `conflicting_entity` netleştirmesinde process kapandıktan sonra aynı run'ı tipli küçük state ve aktif artifact referansıyla sürdürebiliyor mu?

## Pinlenen ortam

```text
Python: proje .venv
langgraph==1.2.11
langgraph-checkpoint==4.2.0
langgraph-checkpoint-sqlite==3.1.1
LANGGRAPH_STRICT_MSGPACK=true (ürün adapter bootstrap'ı tarafından zorlanır)
```

Paketler `pyproject.toml` içindeki `orchestration` optional dependency grubunda pinlendi. `scripts/spikes/langgraph_q20_resume.py`, LangGraph modüllerinden önce ürünün `peanottsmor.orchestration.langgraph_adapter` bootstrap'ını yükler; böylece deney ve ürün yolu aynı deserialize ayarını kullanır. Bu ayar kullanıcı tarafından kapatılabilen bir `.env` seçeneği değildir. Spike MIA veya başka ağ çağrısı yapmaz.

## Kurulum ve çalışma

```powershell
uv pip install --python .\.venv\Scripts\python.exe -e ".[orchestration]"

.\.venv\Scripts\python.exe scripts\spikes\langgraph_q20_resume.py start `
  --database runtime\spikes\q20_langgraph_spike.sqlite3 `
  --run-id run_q20_spike_20260914 --session-id session_q20_spike

# İlk process tamamen kapandıktan sonra ayrı process:
.\.venv\Scripts\python.exe scripts\spikes\langgraph_q20_resume.py resume `
  --database runtime\spikes\q20_langgraph_spike.sqlite3 `
  --run-id run_q20_spike_20260914 --session-id session_q20_spike `
  --choice bist100

# Üçüncü process kalıcı terminal state'i okur:
.\.venv\Scripts\python.exe scripts\spikes\langgraph_q20_resume.py inspect `
  --database runtime\spikes\q20_langgraph_spike.sqlite3 `
  --run-id run_q20_spike_20260914 --session-id session_q20_spike
```

Otomatik regresyon: `tests/test_langgraph_q20_spike.py`.

## Gözlenen sonuç

| Kontrol | Sonuç |
|---|---|
| `interrupt()` netleştirme payload'ını dışarı verdi | Geçti |
| İlk process kapandıktan sonra checkpoint kaldı | Geçti |
| Yeni process aynı `thread_id` ile `Command(resume=...)` çalıştırdı | Geçti |
| `run_id`, `session_id`, aktif artifact ve pending clarification korundu | Geçti |
| Resume sonrası `confirmed_entity=bist100`, `revision=1`, `next=[]` | Geçti |
| Üçüncü process aynı checkpoint/state'i okudu | Geçti |
| Interrupt node'unun resume'da baştan çalıştığı gözlendi | Geçti |
| Terminal state'e ikinci resume yeni checkpoint/yan etki üretmedi | Geçti; no-op |
| Büyük tablo veya ham transcript checkpoint'e girdi | Hayır |

İlk ve ikinci process'in PID'leri farklıydı. Her iki process de `clarification_node_entered` üretti; bu, interrupt içeren node'un resume'da baştan yürüdüğünü doğruladı. Bu node interrupt öncesinde yan etki yapmamalıdır. Artifact yazımı ve domain event'i ayrı, idempotent node'larda bulunmalıdır.

## Kimlik eşlemesi

`thread_id = run_id` seçildi. Bir session birden fazla bağımsız run taşıyabileceği için `session_id` checkpoint cursor'u değildir; küçük graph state içinde tutulur. Session'ın aktif artifact ve pending run pointer'ı proje domain store'unda kalır.

## LangGraph'ın üstlendiği ve üstlenmediği işler

LangGraph üstlenir:

- node sınırlarında checkpoint;
- interrupt payload'ı ve bekleyen node;
- aynı run'ı yeni process'te resume;
- conditional edge/node yürütme;
- checkpoint history ve pending writes.

Proje kodunda kalır:

- `command_id` idempotency ve duplicate kullanıcı submit'ini açıkça reddetme;
- expected domain revision/CAS;
- session→pending run ve active artifact pointer'ı;
- exact script/argument/input fingerprint;
- requirement/assertion/completion politikası;
- küçük domain audit event'leri ve artifact hash'leri.

Terminal state'e ikinci `Command(resume=...)` mevcut sürümde no-op olsa da bu kullanıcı komutunun kabul edildiği/reddedildiği konusunda domain audit sağlamaz. Bu nedenle checkpointer, idempotency tablosunun yerine geçmez.

## Tip güvenliği sonucu

`StateGraph` küçük bir `TypedDict` state ile çalıştı. Pydantic model her node giriş/çıkışında proje adapter'ı tarafından ayrıca doğrulandı. Graph'a Pydantic state vermek tek başına yeterli kabul edilmedi; güncel LangGraph dokümantasyonu validation'ın ilk node input'unda gerçekleştiğini, sonraki node update/output'larını bütünüyle kapsamadığını belirtiyor.

## Mimari karar

Özel checkpoint/replay/state-machine deposu yazılmayacak. W2 şu dar yapıya iner:

1. Strict msgpack'i LangGraph importundan önce zorlayan `langgraph_adapter` bootstrap'ı ve `StateGraph` node/edge adapter'ı.
2. `SqliteSaver` checkpoint store.
3. Küçük `sessions` ve `domain_commands` tabloları.
4. Her node sınırında mevcut Pydantic domain sözleşmesi doğrulaması.
5. Interrupt öncesi side-effect yasağı ve artifact node'larında idempotency.

LangGraph domain doğruluğunu, completion kararını veya script registry'yi yönetmez. Bunlar mevcut Python politika ve verifier katmanında kalır.

## Resmî dokümantasyonla uyum

- Persistence dokümanı checkpoint'lerin `thread_id` ile saklanıp interrupt sonrası yüklendiğini açıklar.
- Interrupt dokümanı resume için aynı `thread_id` ve `Command(resume=...)` gerektiğini, interrupt node'unun baştan çalıştığını belirtir.
- SQLite checkpointer, resmi referansta demo ve küçük yerel projeler için uygun olarak tanımlanır.

Kaynaklar:

- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)
- [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [SqliteSaver reference](https://reference.langchain.com/python/langgraph.checkpoint.sqlite/SqliteSaver)
