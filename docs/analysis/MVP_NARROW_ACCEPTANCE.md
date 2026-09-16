# Dar MVP kabulü — UI trace ve canlı prova (tarihsel planın W5'i)

> Adlandırma notu: Bu belge 14 Eylül'de kapanan **dar MVP kabulünü** kaydeder.
> Güncel kapsam genişletme planındaki **W5 — sealed Q01-Q21 release** ile aynı kapı değildir
> ve tam 21-soru desteği kanıtı olarak kullanılamaz.

Tarih: **14 Eylül 2026**. Temel commit: `2156bc4` (W3 renderer düzeltmesi) + W4 tek-engine taşıması.
Sonuç: **PASS — kullanıcıya gösterilen sonuç ile kayıtlar aynı; kilitli setin üçü canlı modelle uçtan uca çalışıyor.**

Tarihsel dar MVP planının W5 bitti koşulu tek cümleydi: *"Kullanıcıya gösterilen sonuç ile kayıtlar aynı."* Bu kayıt onu ve
planın satır 432'deki *"model parse/routing başarısı ayrı ölçülür"* şartını belgeliyor.

## 1. Trace: gösterilen, kaydedilenin kendisi

`orchestration/trace.py` koşu kaydını okur — hiçbir şey yeniden hesaplanmaz. `result.json` neyin
cevaplandığını ve kaynakları, `evidence.json` yayına izin veren doğrulamayı, checkpoint de rotayı verir.
`ui/trace_view.py` bunları satırlara çevirir ve Streamlit'ten bağımsızdır; testler tarayıcısız çağırır.

`tests/test_run_trace.py` (10 test) dosyaları **bağımsız okuyup** alan alan karşılaştırır. En önemlisi
`test_nothing_is_shown_that_the_record_does_not_contain`: panelin olmayan bir adımı, verifier'ı veya
kaynağı uydurmadığını arar. Bir trace panelini hikâyeyi yeniden türeterek yazmak kolaydır ve böyle bir
panel kendisiyle tutarlı olduğu için işe yaramaz.

Checkpoint okunamazsa faz izi boşalır, artifact'tan gelen her şey ayakta kalır; kayıt hiç yoksa
`TraceUnavailable` ile söylenir, tahmin edilmez.

## 2. Canlı prova — UI

Gerçek MIA ile, tarayıcıdan:

| Adım | Beklenen | Sonuç |
|---|---|---|
| Q01 | tablo + nominal uyarısı + 5/5 doğrulama | PASS |
| Q02, açık ay (2024 Haziran) | baz ay istenen ay, v2 lineage | PASS |
| Q02, belirsiz ay ("geçen yılın haziranı") | hesap durur, net ay istenir | PASS |
| Q20 | önce sorar, seçimden sonra `data_limitation` | PASS |
| Kapsam dışı soru | `unsupported_question`, artifact yok | PASS |

Q01 koşusundan trace paneli:

```text
Koşu            : run_7ef4b88192694c629c0fb0d0bd76e21b
Script          : analyze_housing_credit_rate@1.0.0
Adım            : step_1_analyze_housing_credit_rate
Faz izi         : classify → method_grounding → plan_validation → recipe_execution → completed
Context paketi  : ctx_996b7e8c0a50634f
Tablo           : artifact_154998224db64f559ed6d50f7a837602 v1
Veri seti sha256: 27af3b282d65f85c7911efe6df0f35cb92460f7a20ce200614b6a81a8dd58df5
Doğrulama       : 5/5 kontrol geçti
                  housing.row_count, housing.month_keys, housing.rate_counters,
                  housing.nominal_warning, common.evidence_binding
Kanıt derecesi  : descriptive | Renderer: q01_q02@1.0.0
```

Cevap: *60 ay incelendi; faiz 32 ayda düştü, bu ayların 4'ünde konut kredisi stoku artmadı.*
Veri seti hash'i `data/handoff/day1/p0_monthly_dataset.csv` ile birebir aynı.

## 3. Canlı dar eval

```text
python scripts/run_narrow_eval.py --selector live

mod: live | kilitli vaka: 4
  OK   Q01: beklenen=answer                        gözlenen=answer   routing=ok  2510ms
  OK   Q02: beklenen=answer                        gözlenen=answer   routing=ok   964ms
  OK   Q20: beklenen=clarify_then_data_limitation  gözlenen=aynısı               74ms
  FAIL Q21: gözlenen=not_implemented                                              0ms
semantik geçen: 3/4 | exit=0
```

**Routing ilk kez gerçekten ölçüldü.** Q01 ve Q02'de model kayıtlı bir script seçti, argümanları geçerli
çıktı, transport hatası olmadı. Fixture modunda bu sütun `not_measured` der; kararı biz verdiğimizde onu
başarı saymak kendi test verimizi ölçmek olurdu.

Süreler kapsamı gösteriyor: Q20 **74 ms**, çünkü çelişki soru metninden okunur ve modele hiç gidilmez.

Harcanan kota: **2 selector çağrısı** (Q01, Q02).

Eval kilitli seti `agent_questions_v1.json`'daki `scope` alanından okur; ikinci bir liste yoktur, bu
yüzden kapsam kararından ayrışamaz. Dört vaka üzerinden oran hesaplanmaz — `pass_rate` alanı bilinçli
olarak yoktur; dört vakada yüzde, gürültüyü sinyal diye okumaya davettir.

## 4. Bu koşudaki bilinen kusur

Yukarıdaki raporda **Q20 satırı `routing=ok` yazıyor, oysa Q20 modele hiç gitmez.** Ölçülmemiş bir şey
ölçülmüş gibi raporlanmış. Koşudan sonra düzeltildi: artık `not_measured` döner
(`_run_clarification_case`). Q01/Q02 sonuçları etkilenmediği ve yeniden koşmak kota harcayacağı için
rapor yeniden üretilmedi; bir sonraki canlı koşu doğru değeri yazacak.

## 5. Kapsam dışı kalan

- **Q21** kilitli sette ama kayıtlı recipe'i yok. Rapor bunu `not_implemented` olarak ayırır ve koşuyu
  düşürmez: yapılmamış iş, yanlış cevap değildir. Veri (`housing_sales_total_count`,
  `housing_sales_mortgaged_count`) hazır; eksik olan recipe ve verifier'ları.
- **Q03** kapısında kapalı; `causality`, `change_detection` ve `web_search` araçlarının hiçbiri yok.

## 6. Test durumu

```text
319 passed, 82 subtests
```

Tarihsel dar MVP planının W4'ü sonunda 299 idi. Dar MVP kabulüyle `test_run_trace.py` (10) ve
`test_narrow_eval.py` (10) eklendi.
