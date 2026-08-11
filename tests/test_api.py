"""API smoke + sözleşme testleri — Sıra 1 (birleşik yol haritası).

İki katman:
1. SMOKE: FastAPI TestClient ile gerçek uçlara istek — canlı Qdrant gerektirir
   (yoksa testler SKIP edilir, CI'da kırmızıya boyamaz). Amaç: panel.py
   modülerleşmesi (Sıra 2) sırasında davranışın korunduğunu kanıtlamak.
2. SÖZLEŞME: MCP tool'ları ile /api/mcp/* REST test uçlarının PARİTESİ —
   tool tanımları elle çoğaltıldığı için (bilinen borç #23) kayma burada yakalanır.

Çalıştır: python -m pytest tests/test_api.py -q  (sistemde kurulu Python)
"""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))


def _qdrant_up() -> bool:
    try:
        import urllib.request
        urllib.request.urlopen("http://127.0.0.1:6333/collections", timeout=3)
        return True
    except Exception:
        return False


QDRANT_UP = _qdrant_up()
needs_qdrant = pytest.mark.skipif(not QDRANT_UP, reason="Qdrant ayakta değil — smoke testler atlandı")


def _pick_collection() -> str:
    """Testlerin üzerinde çalışacağı GERÇEK koleksiyon adını CANLI çözer.

    KİLİTLENEN GERÇEK HATA (2026-08-11): bu testler koleksiyon adını `"unidac"`
    diye SABİT yazıyordu, ama bu makinedeki gerçek ad `"UniDAC 10.3"`. Arama o
    adı bulamayınca `{"error": ...}` dönüyor — içinde `total`/`hits` yok — ve
    testler `d["total"]`'a eriştiği an `KeyError` ile patlıyordu. 5 test aylarca
    kırmızıydı ve "bilinen eski sorun" diye geçiştiriliyordu.

    Aynı çürüme golden set'te de vardı (bkz. tests/eval.py). Sabit koleksiyon
    adı yazmak, adı değiştirilebilen bir şeye kod içinden bağlanmaktır; tek
    kalıcı çözüm adı çalışma anında çözmek.

    En ÇOK noktaya sahip koleksiyon seçilir: deterministik (koşular arası
    değişmez) ve hangi sorgu gelirse gelsin ANN araması komşu döndürecek kadar
    büyük olması en olası olan. Hiç koleksiyon yoksa boş döner ve ilgili testler
    ATLANIR — çıplak bir checkout'ta kırmızı bırakmaz."""
    try:
        import urllib.parse
        import urllib.request
        d = json.loads(urllib.request.urlopen("http://127.0.0.1:6333/collections", timeout=3).read())
        best, best_n = "", 0
        for c in d["result"]["collections"]:
            name = c["name"]
            if name.startswith("_"):        # iç koleksiyonlar test verisi değildir
                continue
            try:
                info = json.loads(urllib.request.urlopen(
                    "http://127.0.0.1:6333/collections/" + urllib.parse.quote(name), timeout=3).read())
                n = info["result"].get("points_count") or 0
            except Exception:
                n = 0
            if n > best_n:
                best, best_n = name, n
        return best
    except Exception:
        return ""


COLL = _pick_collection() if QDRANT_UP else ""
needs_data = pytest.mark.skipif(not COLL, reason="Qdrant'ta veri içeren koleksiyon yok — veri gerektiren testler atlandı")


# Koleksiyon adının SONUCU ETKİLEMEDİĞİ testler için tek, niyeti açık ad.
# İki durumu birden kapsar: (a) adın YOKLUĞU testin konusu (zarif hata yolu),
# (b) ad yalnızca payload'a yazılan etiket ya da monkeypatch'li bir yolda hiç
# Qdrant'a ulaşmıyor. Eskiden buralarda "unidac" yazıyordu; gerçek bir
# koleksiyonmuş gibi durduğu için sonraki okuyucuya "burada veri lazım" diye
# yalan söylüyordu — ve (a) durumunda testin doğruluğu KAZARA idi: biri o adda
# bir koleksiyon oluştursa test sessizce hata yolunu sınamayı bırakırdı.
MISSING_COLL = "__no_such_collection__"


def _first_name(client, kind: str, q: str = "a") -> str:
    """Canlı koleksiyondan verilen türde GERÇEK bir sembol adı çeker.

    `TCRConnection`/`SplitString` gibi tanımlayıcıları teste gömmek, koleksiyon
    adını gömmekle aynı hatanın bir başka yüzüydü: başka bir korpusta o isimler
    yok ve test, ucun bozukluğunu değil korpusun farklılığını raporlardı."""
    hits = client.post("/api/search", json={"q": q, "collections": [COLL],
                                            "top_k": 1, "kind": kind}).json().get("hits") or []
    return (hits[0].get("name") or "").split(".")[-1] if hits else ""


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient
    from src.panel import app
    # TestClient startup event'lerini tetikler (payload index migrasyonu vs.) — sorun değil, idempotent
    with TestClient(app) as c:
        yield c


# ---------------- 1) SMOKE ----------------
@needs_qdrant
def test_health(client):
    d = client.get("/api/health").json()
    assert d["qdrant"] is True
    assert isinstance(d["collections"], list) and d["collections"]
    assert all("_" != c["name"][0] for c in d["collections"])   # iç koleksiyonlar sızmamalı


def test_vendored_sweetalert2_served_locally(client):
    """Panel CDN'siz/çevrimdışı çalışma ilkesine bağlı (bkz. Help/Manual sistemi) —
    SweetAlert2 harici bir <script src="https://..."> yerine yerelden sunulmalı."""
    r = client.get("/static/vendor/sweetalert2.min.js")
    assert r.status_code == 200
    assert len(r.content) > 10000
    assert b"sweetalert2" in r.content[:200].lower()


@needs_data
def test_search_basic_and_filters(client):
    d = client.post("/api/search", json={"q": "split string", "collections": [COLL], "top_k": 5}).json()
    assert "error" not in d, d["error"]
    assert d["total"] > 0 and d["hits"]
    h = d["hits"][0]
    for key in ("collection", "score", "id", "unit", "name", "kind", "code", "why"):
        assert key in h
    # kind filtresi gerçekten filtrelemeli
    d2 = client.post("/api/search", json={"q": "split string", "collections": [COLL],
                                           "top_k": 5, "kind": "method"}).json()
    assert d2["hits"] and all(h["kind"] == "method" for h in d2["hits"])
    # decl/impl dedup: aynı (unit, bare-isim) çifti hem decl hem method olarak dönmemeli
    d3 = client.post("/api/search", json={"q": "split string", "collections": [COLL], "top_k": 20}).json()
    seen = {}
    for h in d3["hits"]:
        key = (h["unit"], (h["name"] or "").split(".")[-1].lower())
        assert not (key in seen and {seen[key], h["kind"]} == {"decl", "method"}), f"dedup ihlali: {key}"
        seen[key] = h["kind"]


@needs_data
def test_search_without_collections_searches_all_of_them(client):
    """KİLİTLENEN GERÇEK HATA (2026-08-11): `collections` alanının varsayılanı
    `["unidac"]` diye SABİT yazılmıştı ve o adda bir koleksiyon yok. Bu testlerde
    değil ÜRETİMDE bir hataydı — alanı göndermeyen HER istemci şunu alıyordu:

        POST /api/search {"q": "split string"}
        -> {"error": "... Collection `unidac` doesn't exist!"}

    Aynı sabit `mcp-config.json`'ın `default_collections`'ında da vardı, yani MCP
    sunucusunun (AI tarafının asıl yüzeyi) varsayılanı da kırıktı. Testler bunu
    MASKELİYORDU: hepsi `["unidac"]`'ı açıkça gönderdiği için varsayılan hiç
    çalıştırılmıyordu. Artık boş/verilmemiş liste "iç olmayan TÜM koleksiyonlar"
    demek (retrieval.resolve_collections) — bu seçim bayatlayamaz."""
    d = client.post("/api/search", json={"q": "split string", "top_k": 5}).json()
    assert "error" not in d, f"varsayilan koleksiyon cozumu kirik: {d.get('error')}"
    assert d["hits"], "varsayilan ile arama sonuc dondurmedi"


@needs_qdrant
def test_index_start_rejects_an_empty_collection_name(client):
    """IndexReq.collection varsayılanı da "unidac" idi — ama burada YAZMA var:
    alanı unutan bir istek o adda yeni bir koleksiyon yaratıp içine indeksliyordu
    (sessiz çöp veri). Artık ad zorunlu."""
    r = client.post("/api/index/start", json={"path": "C:/yok", "collection": "   "})
    assert r.status_code == 400 and "error" in r.json()


@needs_data
def test_search_pagination_total_stable(client):
    a = client.post("/api/search", json={"q": "connection", "collections": [COLL], "top_k": 5, "offset": 0}).json()
    b = client.post("/api/search", json={"q": "connection", "collections": [COLL], "top_k": 5, "offset": 5}).json()
    assert a["total"] == b["total"]   # sayfalar arası total tutarlılığı (gerçek eski bug)
    assert [h["id"] for h in a["hits"]] != [h["id"] for h in b["hits"]]


@needs_data
def test_relations_and_chunk(client):
    hit = client.post("/api/search", json={"q": "split string", "collections": [COLL],
                                            "top_k": 1, "kind": "method"}).json()["hits"][0]
    r = client.post("/api/relations", json={"collection": COLL, "id": hit["id"]}).json()
    for key in ("calls", "called_by", "same_unit"):
        assert key in r
    c = client.post("/api/mcp/get_chunk", json={"collection": COLL, "id": hit["id"]}).json()
    assert "truncated" in c and "source" in c and c["code"]


@needs_qdrant
def test_feedback_and_analytics(client):
    ok = client.post("/api/feedback", json={"collection": MISSING_COLL, "id": 1, "q": "__apitest",
                                             "verdict": "up", "name": "T"}).json()
    assert ok.get("ok") is True
    bad = client.post("/api/feedback", json={"collection": MISSING_COLL, "id": 1, "q": "x", "verdict": "hmm"})
    assert bad.status_code == 400
    a = client.get("/api/analytics").json()
    for key in ("searches", "zero_queries", "top_queries", "feedback"):
        assert key in a


@needs_qdrant
def test_propose_edit_never_writes_and_returns_diff_shape(client, tmp_path, monkeypatch):
    """Sıra 11c — yalnız-göster agentic edit: chunk bulunamama/boş talimat hata
    yolları + gerçek bir fixture üzerinde 'diske ASLA yazmaz' garantisi. Ollama
    monkeypatch'lenir (proje kuralı: otomatik testler yavaş/kararsız gerçek LLM
    çağrısına dayanmaz — bkz. tests/test_manual.py aynı disiplin; gerçek Ollama
    ile uçtan uca canlı doğrulama ayrıca elle yapıldı)."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    import retrieval

    coll = "__test_propose_edit"
    src = tmp_path / "src"
    src.mkdir()
    pas = src / "Calc.pas"
    original = "unit Calc;\n\ninterface\n\nfunction Add(A, B: Integer): Integer;\n\nimplementation\n\nfunction Add(A, B: Integer): Integer;\nbegin\n  Result := A + B;\nend;\n\nend.\n"
    pas.write_text(original, encoding="utf-8")

    from services import indexing_svc as isvc
    from services.common import STATE
    STATE["index_job"] = {"collection": coll, "phase": "starting"}
    isvc._run_index(isvc.IndexReq(collection=coll, path=str(src), vectors=["sparse"], device="cpu", patterns="*.pas"))
    try:
        assert STATE["index_job"]["phase"] == "done", STATE["index_job"].get("error")
        hit = next(p for p in retrieval.cl.scroll(coll, limit=50, with_payload=True)[0] if p.payload.get("name") == "Add")

        assert retrieval.propose_edit(coll, 99999999, "hata kontrolü ekle") == {"error": "chunk bulunamadı: 99999999"}
        assert retrieval.propose_edit(coll, hit.id, "   ") == {"error": "instruction boş olamaz"}

        canned_diff = "--- a/Calc.pas\n+++ b/Calc.pas\n@@ -9,3 +9,5 @@\n begin\n+  if (A < 0) or (B < 0) then raise Exception.Create('negative');\n   Result := A + B;\n end;\n"
        monkeypatch.setattr(retrieval, "ollama_generate", lambda *a, **kw: canned_diff)

        r = retrieval.propose_edit(coll, hit.id, "negatif girdilerde exception fırlat")
        assert r["diff"] == canned_diff
        assert r["id"] == hit.id and r["unit"] == "Calc.pas" and r["name"] == "Add"
        assert "hiçbir dosya değiştirilmedi" in r["note"]
        assert pas.read_text(encoding="utf-8") == original, "propose_edit KAYNAK DOSYAYA DOKUNMAMALI"
    finally:
        if retrieval.cl.collection_exists(coll):
            retrieval.cl.delete_collection(coll)
        jf = _pl.Path(__file__).resolve().parent.parent / f"data/chunks-{coll}.jsonl"
        if jf.exists():
            jf.unlink()


def test_propose_edit_registered_as_mcp_tool():
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    import mcp_server
    assert "propose_edit" in mcp_server.TOOLS
    import inspect
    params = list(inspect.signature(mcp_server.TOOLS["propose_edit"]).parameters)
    assert params == ["collection", "id", "instruction"]


@needs_qdrant
def test_owners_groups_registry_crud(client):
    name = "__test_owner_apitest"
    r = client.post("/api/owners", json={"name": name, "url": "https://example.com/x"})
    assert r.status_code == 200 and r.json()["ok"] is True
    listed = client.get("/api/owners").json()["owners"]
    assert any(o["name"] == name for o in listed)
    # aynı ada tekrar upsert -> hata değil, güncelleme
    r2 = client.post("/api/owners", json={"name": name, "url": "https://example.com/y"})
    assert r2.status_code == 200
    client.delete("/api/owners", params={"name": name})
    listed2 = client.get("/api/owners").json()["owners"]
    assert not any(o["name"] == name for o in listed2)

    gname = "__test_group_apitest"
    r3 = client.post("/api/groups", json={"name": gname, "description": "test"})
    assert r3.status_code == 200
    assert any(g["name"] == gname for g in client.get("/api/groups").json()["groups"])
    client.delete("/api/groups", params={"name": gname})
    assert not any(g["name"] == gname for g in client.get("/api/groups").json()["groups"])


@needs_qdrant
def test_apikeys_crud_and_role_validation(client):
    """CRUD uçları TestClient='testclient' -> her zaman is_local sayılır (middleware
    admin kilidini localhost'ta hiç uygulamaz), yani buradaki asıl kanıt yükü
    apikeys.validate_api_key()'in doğru rolü döndürmesi ve iptalin gerçekten
    anahtarı geçersiz kılması — middleware'in host-bazlı dalını AYRI test ediyoruz
    (test_middleware_role_gate_pure) çünkü TestClient gerçek uzak host taklit edemez."""
    r = client.post("/api/apikeys", json={"name": "__test_key_read", "role": "read"})
    assert r.status_code == 200
    created = r.json()["key"]
    assert created["role"] == "read" and created["name"] == "__test_key_read"
    raw = created["key"]
    assert raw.startswith("ci_") and len(raw) > 20

    listed = client.get("/api/apikeys").json()["keys"]
    match = next((k for k in listed if k["id"] == created["id"]), None)
    assert match is not None and "key" not in match   # liste ham anahtarı ASLA içermemeli

    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    from services import apikeys as _ak
    rec = _ak.validate_api_key(raw)
    assert rec is not None and rec["role"] == "read"
    assert _ak.validate_api_key("gecersiz-bir-anahtar-asla-eslesmez") is None

    bad_role = client.post("/api/apikeys", json={"name": "__test_key_bad", "role": "superuser"})
    assert bad_role.status_code == 400

    client.delete("/api/apikeys", params={"id": created["id"]})
    assert _ak.validate_api_key(raw) is None   # iptal sonrası artık geçersiz
    listed2 = client.get("/api/apikeys").json()["keys"]
    assert not any(k["id"] == created["id"] for k in listed2)


@needs_qdrant
def test_job_checkpoint_persists_and_clears(client):
    """Sıra 26: _save_job_checkpoint/_clear_job_checkpoint/load_pending_job —
    saf kalıcılık katmanı, gerçek bir indeksleme çalıştırmadan doğrulanır."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    from services import indexing_svc as _isvc
    req = _isvc.IndexReq(collection="__test_job_ckpt", path="C:/nowhere", vectors=["sparse"], device="cpu")
    _isvc._clear_job_checkpoint()   # önceki koşudan artık kalmasın
    assert _isvc.load_pending_job() is None
    _isvc._save_job_checkpoint(req)
    loaded = _isvc.load_pending_job()
    assert loaded is not None and loaded.collection == "__test_job_ckpt" and loaded.path == "C:/nowhere"
    _isvc._clear_job_checkpoint()
    assert _isvc.load_pending_job() is None


@needs_qdrant
def test_run_index_clears_checkpoint_on_handled_error(client):
    """Yakalanmış bir hata (ör. var olmayan kaynak) sonrası checkpoint SİLİNMELİ
    — aksi halde bir sonraki panel açılışında aynı bozuk iş sessizce sonsuza
    dek yeniden denenirdi. Yalnız SERT kesilme (kill/çökme, except'e hiç
    girilmeden) kaydı ayakta bırakmalı — bu senaryo burada test edilmiyor
    (süreç öldürmeyi gerektirir), yalnız normal hata yolu doğrulanıyor."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    from services import indexing_svc as _isvc
    from services.common import STATE
    req = _isvc.IndexReq(collection="__test_job_errpath", path="", vectors=["sparse"], device="cpu")
    STATE["index_job"] = {"collection": req.collection, "phase": "starting"}
    _isvc._run_index(req)   # path="" ve geçmiş/profil de yok -> RuntimeError("kaynak klasör yok")
    assert STATE["index_job"]["phase"] == "error"
    assert _isvc.load_pending_job() is None


def test_mcp_http_transport_settings_pure():
    """Sıra 11b: resolve_http_settings() — localhost varsayılanı dokunulmaz
    kalmalı; LAN host + eksik ALLOWED_HOSTS AÇIKÇA reddedilmeli (mcp
    kütüphanesinin kendisi transport_security verilmezse korumayı SESSİZCE
    kapatıyor — canlı doğrulamada teyit edildi, bkz. mcp_server.py docstring'i);
    doğru LAN yapılandırması geçerli TransportSecuritySettings üretmeli."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    import mcp_server as ms

    r = ms.resolve_http_settings({"CODEINTEL_MCP_HOST": "127.0.0.1", "CODEINTEL_MCP_PORT": "9999"})
    assert r == {"host": "127.0.0.1", "port": 9999, "transport_security": None}

    with pytest.raises(ValueError, match="ALLOWED_HOSTS"):
        ms.resolve_http_settings({"CODEINTEL_MCP_HOST": "0.0.0.0"})

    r2 = ms.resolve_http_settings({"CODEINTEL_MCP_HOST": "192.168.1.50", "CODEINTEL_MCP_PORT": "8765",
                                    "CODEINTEL_MCP_ALLOWED_HOSTS": "192.168.1.50:8765,localhost:8765"})
    ts = r2["transport_security"]
    assert ts.enable_dns_rebinding_protection is True
    assert ts.allowed_hosts == ["192.168.1.50:8765", "localhost:8765"]
    assert ts.allowed_origins == ts.allowed_hosts   # origin boşsa hosts'a düşer

    r3 = ms.resolve_http_settings({"CODEINTEL_MCP_HOST": "192.168.1.50",
                                    "CODEINTEL_MCP_ALLOWED_HOSTS": "192.168.1.50:8765",
                                    "CODEINTEL_MCP_ALLOWED_ORIGINS": "http://192.168.1.50:8765"})
    assert r3["transport_security"].allowed_origins == ["http://192.168.1.50:8765"]


def test_mcp_server_default_import_stays_stdio():
    """Ortam değişkeni verilmezse davranış BUGÜNKÜYLE (stdio) aynı kalmalı —
    modül import'unun kendisi bir yan etki olarak ağ soketi AÇMAMALI."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    import mcp_server as ms
    assert ms.MCP_TRANSPORT == "stdio"
    assert len(ms.TOOLS) == 17


def test_middleware_role_gate_pure():
    """Middleware'in host-farkında rol kapısını (_presented_key_role + admin-yolu
    kısıtı) gerçek HTTP olmadan doğrular — TestClient host'u hep 'testclient' (yerel
    sayılır) olduğundan uzak-host senaryosunu HTTP üzerinden tetiklemek mümkün değil;
    bu yüzden panel.py'nin ürettiği rolü doğrudan çağırıyoruz."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    import panel
    assert panel._presented_key_role(None) == (None, "")
    assert panel._presented_key_role("kesinlikle-gecersiz") == (None, "")


@needs_qdrant
def test_profile_kaynak_validation_and_clearing(client):
    # profile_set koleksiyonun GERÇEKTEN var olmasını istemez (_index_profiles
    # bağımsız bir kayıt) — gerçek bir koleksiyonun profilini kirletmemek için sahte ad.
    coll = "__test_profile_kaynak"
    bad = client.post("/api/profile", json={"collection": coll, "kaynak": "gecersiz-deger"})
    assert bad.status_code == 400
    ok = client.post("/api/profile", json={"collection": coll, "kaynak": "ticari"})
    assert ok.status_code == 200
    assert client.get("/api/profile", params={"collection": coll}).json().get("kaynak") == "ticari"
    # boş string temizleme için izinli olmalı (400 DEĞİL)
    clear = client.post("/api/profile", json={"collection": coll, "kaynak": ""})
    assert clear.status_code == 200
    assert client.get("/api/profile", params={"collection": coll}).json().get("kaynak") == ""


def test_git_update_status_idle_shape():
    """Qdrant gerekmez — sadece boşta iken beklenen şekli döndürdüğünü doğrular."""
    import pathlib as _pl
    import sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    from services.common import STATE
    assert (STATE.get("git_update_job") or {"phase": "idle"}).get("phase") in ("idle", "done", "running", "error", "starting")


@needs_data
def test_symbol_endpoints(client):
    # Tip/fonksiyon adları da CANLI çekilir — sabit "TCRConnection"/"SplitString"
    # başka bir korpusta yok ve test, ucun bozukluğunu değil korpus farkını
    # raporlardı (koleksiyon adını gömmekle aynı hatanın diğer yüzü).
    type_name = _first_name(client, "type", "connection class")
    assert type_name, "koleksiyonda hiç 'type' chunk'ı yok"
    h = client.post("/api/mcp/get_type_hierarchy",
                    json={"collection": COLL, "type_name": type_name}).json()
    assert "descendants" in h and isinstance(h["descendants"], list)

    func_name = _first_name(client, "method", "split string")
    assert func_name, "koleksiyonda hiç 'method' chunk'ı yok"
    r = client.post("/api/mcp/find_references", json={"collection": COLL, "name": func_name}).json()
    assert r["definitions"], f"{func_name} tanımı bulunmalıydı (aramadan geldi, var olmalı)"


@needs_qdrant
def test_impact_requires_git(client):
    # Var OLMAYAN bir koleksiyon için zarif hata bekleriz, 500 değil.
    # Adın gerçekten yok olduğu ÖNCE doğrulanır: biri o adda bir koleksiyon
    # oluşturursa test sessizce hata yolunu sınamayı bırakır ve yanlış sebeple
    # yeşil yanardı (sessiz yeşil, kırmızıdan kötüdür).
    assert MISSING_COLL not in [c["name"] for c in client.get("/api/health").json()["collections"]],         f"{MISSING_COLL} gercekten var — bu test artik hata yolunu sinamiyor"
    r = client.get("/api/impact", params={"collection": MISSING_COLL})
    assert r.status_code in (200, 400)
    assert "error" in r.json() or "changed_units" in r.json()


@needs_qdrant
def test_internal_collections_protected(client):
    r = client.delete("/api/collection", params={"collection": "_index_profiles"})
    assert r.status_code == 400


# ---------------- 1b) SSE AKIŞ ZARFI (Ollama'sız) ----------------
# /api/ask/stream ve /api/research/stream'in gövdesi LLM token akışı ürettiği
# için burada koşulmaz (yavaş/kararsız). Ama HER İKİSİ de var-olmayan bir
# koleksiyonda retrieval.search()'ün {"error": ...} döndürdüğü yolu paylaşır —
# bu, Ollama'ya hiç dokunmadan SSE zarfının (event: .../data: .../\n\n) uçtan
# uca doğru üretildiğini kanıtlamaya yeter.
@needs_qdrant
def test_ask_stream_sse_envelope_on_search_error(client):
    r = client.post("/api/ask/stream", json={"q": "test", "collections": ["__kesinlikle_yok_boyle_bir_koleksiyon"]})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "event: error\ndata: " in r.text
    assert "Hiçbir seçili koleksiyonda" in r.text


@needs_qdrant
def test_ask_stream_sse_envelope_cached_answer(client):
    """Önbellekli yol (cached=true) Ollama'ya hiç gitmez — meta/data/done üçlüsü tek seferde akar."""
    import pathlib as _pl, sys as _sys
    _sys.path.insert(0, str(_pl.Path(__file__).resolve().parent.parent / "src"))
    from api import search_routes
    import retrieval
    fake_req = search_routes.AskReq(q="__sse_cache_test_query__", collections=[MISSING_COLL], model="test-model")
    search_routes._ans_put(fake_req, "önbellekten test yanıtı", [], 0)
    key = search_routes._ans_key(fake_req)
    try:
        r = client.post("/api/ask/stream", json={"q": "__sse_cache_test_query__", "collections": [MISSING_COLL], "model": "test-model"})
        assert r.status_code == 200
        assert "event: meta\ndata: " in r.text
        assert '"cached": true' in r.text
        assert "önbellekten test yanıtı" in r.text
        assert "event: done\ndata: " in r.text
    finally:
        from qdrant_client import models as _m
        retrieval.cl.delete(retrieval.ANSWER_COLL, points_selector=_m.PointIdsList(points=[key]))


@needs_qdrant
def test_research_stream_sse_envelope_on_search_error(client):
    r = client.post("/api/research/stream", json={"q": "test", "collections": ["__kesinlikle_yok_boyle_bir_koleksiyon"]})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "event: step\ndata: " in r.text
    assert "event: error\ndata: " in r.text


# ---------------- 1c) Sıra 8 (kullanıcı): derin araştırma pipeline karşılaştırması ----------------
# ask_stream() vs research_stream() karşılaştırılırken (fonksiyonel akıl yürütme,
# testten ÖNCE) bulunan GERÇEK asimetri: ask_stream arama adımını
# ("isinstance(sr, JSONResponse)") kontrol ediyordu ama research_stream
# get_context_pack()'i (4 ayrı qdrant çağrısı: search + get_relations +
# get_type_hierarchy + get_unit_deps) ÇIPLAK çağırıyordu — bir istisna akışı
# sessizce çökertirdi. Aşağıdaki test bunun GERİ GELMEDİĞİNİ kanıtlar
# (stabilite: hata olasılığı — Ollama'ya hiç gitmeden, get_context_pack
# taklit edilerek).
@needs_qdrant
def test_research_stream_sse_envelope_on_context_pack_exception(client, monkeypatch):
    # ÖNEMLİ: search_routes.py `from .. import retrieval` ile YÜKLENİYOR (src.panel
    # üstünden) — testin kendi `import retrieval`'ı (sys.path'e "src" eklenmiş)
    # AYRI bir modül nesnesi olurdu (sys.modules'ta "retrieval" != "src.retrieval"),
    # monkeypatch SESSİZCE etkisiz kalırdı (canlı testte ilk denemede tam bu oldu).
    # Doğrusu: search_routes'un KENDİ bağladığı modül nesnesini yamalamak.
    from src.api import search_routes

    def _boom(*a, **kw):
        raise RuntimeError("qdrant bağlantısı koptu (taklit)")
    monkeypatch.setattr(search_routes.retrieval, "get_context_pack", _boom)
    r = client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL]})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "event: error\ndata: " in r.text
    assert "qdrant bağlantısı koptu" in r.text
    # akış YARIDA KESİLMEMİŞ, düzgün biten bir zarf — "event: done" hiç
    # gelmemesi BEKLENİR (hata sonrası return), ama "event: meta" da gelmemeli
    # (context pack hiç kurulamadı, sahte/eksik meta yayınlanmamalı)
    assert "event: meta\ndata: " not in r.text
    assert "event: done\ndata: " not in r.text


# ---------------- 1d) Sıra 6 (kullanıcı): "derin"de ilgili kayıt sayısı ----------------
# related_k'nin gerçekten get_context_pack'e ULAŞTIĞININ kanıtı (canlı curl
# doğrulamasının otomatik testli karşılığı) — Ollama'ya gitmeden, get_context_pack
# taklit edilip ÇAĞRI ARGÜMANLARI yakalanarak.
@needs_qdrant
def test_research_stream_passes_related_k_through(client, monkeypatch):
    from src.api import search_routes
    captured = {}

    def _fake_pack(task, collections=None, token_budget=8000, include_relations=True, related_k=5):
        captured["related_k"] = related_k
        return {"task": task, "collections": collections or [], "sections": [], "omitted": []}
    monkeypatch.setattr(search_routes.retrieval, "get_context_pack", _fake_pack)
    r = client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL], "related_k": 12})
    assert r.status_code == 200
    assert captured["related_k"] == 12
    # boş sections -> "eşleşme yok" mesajıyla düzgün biter (hata değil)
    assert "event: done\ndata: " in r.text


# ---------------- 1e) Sıra 4 (kullanıcı, ekran görüntüsüyle bulunan gerçek hata):
# "Derin"de cevap yarım/eksik kalıyor ----------------
# Ollama'nın kendi done_reason="length" alanı (token sınırına takıldı) SSE
# "done" olayına "truncated" olarak yansımalı — Ollama'ya hiç gitmeden, sahte
# bir NDJSON akışı taklit edilerek (proje kuralı: yavaş/kararsız gerçek LLM'e
# dayanmaz).
@needs_qdrant
def test_research_stream_reports_truncation_from_done_reason(client, monkeypatch):
    from src.api import search_routes

    def _fake_pack(*a, **kw):
        return {"task": "x", "collections": [], "sections": [
            {"kind": "primary", "title": "t", "text": "code", "collection": "c", "id": 1, "unit": "u.pas", "line_start": 1}],
            "omitted": []}
    monkeypatch.setattr(search_routes.retrieval, "get_context_pack", _fake_pack)

    class _FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self):
            yield b'{"response":"merhaba","done":false}\n'
            yield b'{"response":"","done":true,"done_reason":"length"}\n'
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", lambda *a, **kw: _FakeResp())

    r = client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL]})
    assert r.status_code == 200
    assert '"truncated": true' in r.text


@needs_qdrant
def test_research_stream_no_truncation_flag_on_natural_stop(client, monkeypatch):
    from src.api import search_routes

    def _fake_pack(*a, **kw):
        return {"task": "x", "collections": [], "sections": [
            {"kind": "primary", "title": "t", "text": "code", "collection": "c", "id": 1, "unit": "u.pas", "line_start": 1}],
            "omitted": []}
    monkeypatch.setattr(search_routes.retrieval, "get_context_pack", _fake_pack)

    class _FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self):
            yield b'{"response":"merhaba","done":false}\n'
            yield b'{"response":"","done":true,"done_reason":"stop"}\n'
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", lambda *a, **kw: _FakeResp())

    r = client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL]})
    assert r.status_code == 200
    assert '"truncated": false' in r.text


# ---------------- 1e-2) Kullanıcı (ekran görüntüsü): kaynak kartında fonksiyon
# adının yanında gereksiz "(unit.pas)" yazıyordu ----------------
# get_context_pack() section title'ı LLM prompt bağlamı İÇİN "isim (unit)"
# kurar (retrieval.py add() çağrıları) — bu title'ın UI'ya giden "name" alanına
# BİREBİR kopyalanması hataydı, çünkü unit zaten meta satırında ayrıca
# gösteriliyor (srcCard). meta_hits'teki "name" artık bilinen " (unit)" son
# ekini soymalı; unit alanının KENDİSİ (ayrı gösterilen) etkilenmemeli.
@needs_qdrant
def test_research_stream_meta_name_strips_redundant_unit_suffix(client, monkeypatch):
    from src.api import search_routes

    def _fake_pack(*a, **kw):
        return {"task": "x", "collections": [], "sections": [
            {"kind": "primary", "title": "Split (SynPDF/SynCommons.pas)", "text": "code",
             "collection": "c", "id": 1, "unit": "SynPDF/SynCommons.pas", "line_start": 1},
            # unit boş / title unit'le bitmiyorsa DOKUNULMAMALI (yanlış pozitif kırpma olmasın)
            {"kind": "related", "title": "özel bölüm başlığı", "text": "code2",
             "collection": "c", "id": 2, "unit": "", "line_start": 1},
        ], "omitted": []}
    monkeypatch.setattr(search_routes.retrieval, "get_context_pack", _fake_pack)

    class _FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self):
            yield b'{"response":"x","done":true,"done_reason":"stop"}\n'
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", lambda *a, **kw: _FakeResp())

    r = client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL]})
    assert r.status_code == 200
    meta_line = next(line for line in r.text.split("\n") if line.startswith("data: ") and '"hits"' in line)
    hits = json.loads(meta_line[len("data: "):])["hits"]
    assert hits[0]["name"] == "Split"                       # " (SynPDF/SynCommons.pas)" soyuldu
    assert hits[0]["unit"] == "SynPDF/SynCommons.pas"        # unit alanı KENDİSİ etkilenmedi
    assert hits[1]["name"] == "özel bölüm başlığı"           # unit boşsa dokunulmadı


# ---------------- 1f) 3. tur, Madde 6 (kullanıcı): sohbet uçları için Ollama
# URL geçersiz kılma ----------------
# ollama_url alanının GERÇEKTEN urlopen'e giden isteğin hedef adresine
# yansıdığının kanıtı — boşsa sunucunun varsayılan OLLAMA'sı kullanılmalı.
@needs_qdrant
def test_research_stream_uses_custom_ollama_url_when_provided(client, monkeypatch):
    from src.api import search_routes
    captured = {}

    def _fake_pack(*a, **kw):
        return {"task": "x", "collections": [], "sections": [
            {"kind": "primary", "title": "t", "text": "code", "collection": "c", "id": 1, "unit": "u.pas", "line_start": 1}],
            "omitted": []}
    monkeypatch.setattr(search_routes.retrieval, "get_context_pack", _fake_pack)

    class _FakeResp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def __iter__(self):
            yield b'{"response":"x","done":true,"done_reason":"stop"}\n'
    def _fake_urlopen(req, timeout=600):
        captured["url"] = req.full_url
        return _FakeResp()
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", _fake_urlopen)

    client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL], "ollama_url": "http://10.0.0.5:11500"})
    assert captured["url"] == "http://10.0.0.5:11500/api/generate"

    client.post("/api/research/stream", json={"q": "test", "collections": [MISSING_COLL]})
    assert captured["url"] == search_routes.OLLAMA + "/api/generate"   # boşsa sunucu varsayılanı


# ---------------- 1f-2) Codex dış analizi (2026-07-25): GERÇEK SSRF ----------------
# ollama_url hiç doğrulanmadan sunucu tarafında urlopen()'e veriliyordu — "read"
# rollü uzak bir API anahtarı (veya anahtarsız kurulumda herkes) sunucuyu keyfi
# bir iç ağ adresine (ör. bulut metadata servisi) istek yaptırabilirdi. Artık
# _sanitize_ollama_url() iki savunma katmanı uyguluyor: (1) yalnız localhost/
# admin-rollü istekler (trusted_client) alanı geçerli sayar, (2) güvenilir bir
# çağrı için bile şema http/https olmalı ve bulut metadata/link-local
# (169.254.0.0/16, 0.0.0.0) hedeflenemez; yol/sorgu istemciden asla taşınmaz.
# Saf fonksiyon testleri — Qdrant/Ollama'ya hiç gitmeden.
def test_sanitize_ollama_url_ignored_when_client_not_trusted():
    from src.api.search_routes import _sanitize_ollama_url
    assert _sanitize_ollama_url("http://10.0.0.5:11500", trusted=False) == ""


def test_sanitize_ollama_url_honored_when_client_trusted():
    from src.api.search_routes import _sanitize_ollama_url
    assert _sanitize_ollama_url("http://10.0.0.5:11500", trusted=True) == "http://10.0.0.5:11500"


def test_sanitize_ollama_url_blocks_cloud_metadata_even_when_trusted():
    from src.api.search_routes import _sanitize_ollama_url
    assert _sanitize_ollama_url("http://169.254.169.254/latest/meta-data/", trusted=True) == ""
    assert _sanitize_ollama_url("http://169.254.0.1:80", trusted=True) == ""
    assert _sanitize_ollama_url("http://0.0.0.0:11434", trusted=True) == ""


def test_sanitize_ollama_url_rejects_non_http_scheme():
    from src.api.search_routes import _sanitize_ollama_url
    assert _sanitize_ollama_url("file:///etc/passwd", trusted=True) == ""
    assert _sanitize_ollama_url("ftp://internal-host/", trusted=True) == ""
    assert _sanitize_ollama_url("gopher://internal-host/", trusted=True) == ""


def test_sanitize_ollama_url_strips_client_supplied_path_and_query():
    from src.api.search_routes import _sanitize_ollama_url
    assert _sanitize_ollama_url("http://10.0.0.5:11500/../../admin?x=1", trusted=True) == "http://10.0.0.5:11500"


def test_sanitize_ollama_url_empty_is_noop():
    from src.api.search_routes import _sanitize_ollama_url
    assert _sanitize_ollama_url("", trusted=True) == ""
    assert _sanitize_ollama_url("", trusted=False) == ""


# ---------------- 1g) Stabilite/Performans karşılaştırma tablosu (kullanıcı isteği)
# ---------------- Cevap kutusundaki kaynaklardan (>=2) tek bir LLM çağrısıyla
# stabilite/performans puanı + gerekçe istenir — Ollama'ya hiç gitmeden, sahte
# bir /api/generate yanıtı taklit edilerek.
@needs_qdrant
def test_compare_requires_at_least_two_hits(client):
    r = client.post("/api/compare", json={"q": "split", "hits": [{"name": "Split", "code": "x"}]})
    assert r.status_code == 400
    assert "error" in r.json()


@needs_qdrant
def test_compare_returns_parsed_rows_from_llm_json(client, monkeypatch):
    from src.api import search_routes

    class _FakeResp:
        def read(self):
            import json as _json
            fake_llm_output = ('Ise yarayacak tablo:\n```json\n' + _json.dumps([
                {"i": 1, "name": "Split", "stability": 8, "performance": 6, "reason": "try/except var"},
                {"i": 2, "name": "SplitFast", "stability": 5, "performance": 9, "reason": "bounds check yok"},
            ]) + '\n```')
            return _json.dumps({"response": fake_llm_output}).encode()
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", lambda *a, **kw: _FakeResp())

    hits = [
        {"name": "Split", "unit": "StrUtils.pas", "collection": MISSING_COLL, "line_start": 10, "code": "function Split..."},
        {"name": "SplitFast", "unit": "FastStr.pas", "collection": "Jedi", "line_start": 20, "code": "function SplitFast..."},
    ]
    r = client.post("/api/compare", json={"q": "string split", "hits": hits})
    assert r.status_code == 200
    rows = r.json()["rows"]
    assert len(rows) == 2
    assert rows[0]["name"] == "Split" and rows[0]["stability"] == 8
    assert rows[1]["performance"] == 9


@needs_qdrant
def test_compare_returns_502_when_model_output_is_not_json(client, monkeypatch):
    from src.api import search_routes

    class _FakeResp:
        def read(self):
            import json as _json
            return _json.dumps({"response": "üzgünüm, bir tablo üretemedim"}).encode()
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", lambda *a, **kw: _FakeResp())

    hits = [{"name": "A", "unit": "a.pas", "collection": "c", "code": "x"},
            {"name": "B", "unit": "b.pas", "collection": "c", "code": "y"}]
    r = client.post("/api/compare", json={"q": "test", "hits": hits})
    assert r.status_code == 502
    assert "error" in r.json()


@needs_qdrant
def test_compare_uses_custom_ollama_url_when_provided(client, monkeypatch):
    from src.api import search_routes
    captured = {}

    class _FakeResp:
        def read(self):
            import json as _json
            return _json.dumps({"response": "[]"}).encode()

    def _fake_urlopen(req, timeout=180):
        captured["url"] = req.full_url
        return _FakeResp()
    monkeypatch.setattr(search_routes.urllib.request, "urlopen", _fake_urlopen)

    hits = [{"name": "A", "unit": "a.pas", "collection": "c", "code": "x"},
            {"name": "B", "unit": "b.pas", "collection": "c", "code": "y"}]
    client.post("/api/compare", json={"q": "test", "hits": hits, "ollama_url": "http://10.0.0.5:11500"})
    assert captured["url"] == "http://10.0.0.5:11500/api/generate"

    client.post("/api/compare", json={"q": "test", "hits": hits})
    assert captured["url"] == search_routes.OLLAMA + "/api/generate"


# ---------------- 1h) 4. tur — dış analiz (Codex, 2026-07-25): check-then-set
# ---------------- yarış durumu (iş başlatma uçları) ----------------
# STATE üzerinde kontrol+atama önceden kilitsizdi — iki eşzamanlı istek ikisi
# de kontrolü GEÇİP iki ayrı arka plan iş'i (thread) başlatabiliyordu. Bunu
# GERÇEK OS thread'leriyle (threading.Barrier ile aynı ana zorlanmış) kanıtlar:
# STATE_LOCK doğru çalışıyorsa TAM OLARAK biri 200, diğeri 409 dönmeli.
@needs_qdrant
def test_index_start_concurrent_requests_reject_second(client, monkeypatch):
    import threading
    import time
    from src.api import index_routes

    def _fake_run_index(r):
        time.sleep(0.3)   # STATE "starting" fazında yeterince kalsın — ikinci istek onu görsün
    monkeypatch.setattr(index_routes, "_run_index", _fake_run_index)
    index_routes.STATE["index_job"] = None
    try:
        barrier = threading.Barrier(2)
        results = [None, None]
        def _call(i):
            barrier.wait()
            results[i] = client.post("/api/index/start", json={"collection": "__race_test_idx"}).status_code
        t1 = threading.Thread(target=_call, args=(0,))
        t2 = threading.Thread(target=_call, args=(1,))
        t1.start(); t2.start(); t1.join(timeout=5); t2.join(timeout=5)
        assert sorted(results) == [200, 409], f"yarış durumu hâlâ var — ikisi de kontrolü geçmiş olabilir: {results}"
    finally:
        time.sleep(0.4)   # arka plan thread'inin bitmesini bekle (STATE'i temiz bırak)
        index_routes.STATE["index_job"] = None


@needs_qdrant
def test_duplicates_start_concurrent_requests_reject_second(client, monkeypatch):
    import threading
    import time
    from src.api import index_routes

    def _fake_run_dup_scan(r):
        time.sleep(0.3)
    monkeypatch.setattr(index_routes, "_run_dup_scan", _fake_run_dup_scan)
    index_routes.STATE["dup_job"] = None
    try:
        barrier = threading.Barrier(2)
        results = [None, None]
        def _call(i):
            barrier.wait()
            results[i] = client.post("/api/duplicates/start", json={"collection": COLL}).status_code
        t1 = threading.Thread(target=_call, args=(0,))
        t2 = threading.Thread(target=_call, args=(1,))
        t1.start(); t2.start(); t1.join(timeout=5); t2.join(timeout=5)
        assert sorted(results) == [200, 409], f"yarış durumu hâlâ var — ikisi de kontrolü geçmiş olabilir: {results}"
    finally:
        time.sleep(0.4)
        index_routes.STATE["dup_job"] = None


# ---------------- 2) SÖZLEŞME: MCP <-> REST paritesi ----------------
def test_mcp_rest_parity():
    """Her MCP tool'unun /api/mcp/<ad> REST test ucu olmalı (ve tersi) — tool
    tanımları 4 yerde elle çoğaltıldığı için kaymayı burada yakalarız."""
    import asyncio
    from src import mcp_server, panel
    tools = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    def all_paths(routes):
        # FastAPI 0.139+ include_router'ı _IncludedRouter olarak sarar — içine in
        for r in routes:
            p = getattr(r, "path", None)
            if p:
                yield p
            inner = getattr(r, "original_router", None)
            if inner is not None:
                yield from all_paths(inner.routes)
    rest = {p.removeprefix("/api/mcp/") for p in all_paths(panel.app.routes)
            if p.startswith("/api/mcp/")}
    missing_rest = tools - rest
    missing_tool = rest - tools
    assert not missing_rest, f"REST test ucu olmayan MCP tool'ları: {missing_rest}"
    assert not missing_tool, f"MCP karşılığı olmayan REST uçları: {missing_tool}"
