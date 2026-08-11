"""Stabilite/Performans puanlarının sıralamaya etkisi — regresyon testleri.

Saf testler: Qdrant/Ollama gerektirmez (Qdrant istemcisi sahte bir nesneyle
değiştirilir, yalnızca eşleme/kırpma mantığı sınanır).

KULLANICI İSTEĞİ (madde 2): "Karşılaştırma tablosundaki puanlar arama
sıralamasını etkilesin."

KULLANICI KARARI (bu oturumda açıkça soruldu ve seçildi):
  - etki ZAYIF olsun, yalnızca eşitlik bozucu,
  - YALNIZCA puanlanan chunk'a uygulansın (aynı isimli diğerlerine değil).
Gerekçe: bu puanlar gerçek profiling DEĞİL, kod okumaya dayalı LLM tahminidir
(/api/compare prompt'u bunu modele de söylüyor). Güçlü bir çarpan, yanlış bir
tahminin alakalı sonucu aşağı itmesi demek olurdu. Aşağıdaki sınır testleri bu
kararı kilitler: bandı sessizce genişleten bir değişiklik testi düşürür.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import pytest

import retrieval
from retrieval import (CMP_SCORE_NEUTRAL, CMP_SCORE_WEIGHT, _cmp_multiplier,
                       _cmp_point_id, _cmp_scores, clear_compare_scores,
                       delete_compare_score, list_compare_scores,
                       save_compare_scores)


class FakeQdrant:
    """upsert/scroll/delete'i bellekte modelleyen sahte istemci — gerçek sunucu
    gerekmez, ama silme testleri gerçek çağrı şeklini (points_selector) kullanır."""

    def __init__(self):
        self.points = []        # upsert çağrılarının HAM kaydı (id tekrarı dahil)
        self.store = {}         # id -> point (gerçek koleksiyon durumu)
        self.created = []

    def collection_exists(self, name):
        return name in self.created

    def create_collection(self, name, **kw):
        self.created.append(name)

    def upsert(self, name, points):
        self.points.extend(points)
        for p in points:
            self.store[p.id] = p

    def scroll(self, name, limit=1000, offset=None, with_payload=True, **kw):
        return list(self.store.values()), None

    def delete(self, name, points_selector=None):
        ids = getattr(points_selector, "points", None)
        if ids:                                   # PointIdsList — tek/birkaç kayıt
            for i in ids:
                self.store.pop(i, None)
        else:                                     # FilterSelector(boş filtre) — hepsi
            self.store.clear()


@pytest.fixture
def fake_cl(monkeypatch):
    fake = FakeQdrant()
    monkeypatch.setattr(retrieval, "cl", fake)
    monkeypatch.setattr(retrieval, "_cmp_cache_at", 0.0)
    return fake


HITS = [
    {"collection": "mORMot2", "id": 111, "name": "CompressMem", "unit": "core.pas"},
    {"collection": "mORMot2", "id": 222, "name": "Compress", "unit": "core.pas"},
]


# ---------------- çarpanın şekli (kullanıcı kararı) ----------------

def test_midpoint_score_has_no_effect_on_ranking():
    """Ölçeğin ortası puanlanmamış adayla EŞİT olmalı — yoksa tabloyu bir kez
    üretmek, puanı vasat çıkan her şeyi topluca aşağı/yukarı iterdi."""
    assert _cmp_multiplier(CMP_SCORE_NEUTRAL) == pytest.approx(1.0)


def test_effect_stays_a_weak_tiebreaker():
    """Kullanıcı kararı: etki zayıf. Band 1 ± CMP_SCORE_WEIGHT dışına çıkamaz."""
    for score in (1.0, 3.0, 5.5, 7.0, 10.0):
        m = _cmp_multiplier(score)
        assert 1.0 - CMP_SCORE_WEIGHT - 1e-9 <= m <= 1.0 + CMP_SCORE_WEIGHT + 1e-9, score
    assert CMP_SCORE_WEIGHT <= 0.2, "band tie-breaker olmaktan cikmis"


def test_higher_score_outranks_lower_for_otherwise_equal_candidates():
    base = 0.5
    assert base * _cmp_multiplier(9.0) > base * _cmp_multiplier(4.0)


def test_a_good_score_cannot_overturn_a_clearly_better_match():
    """ZAYIF olmanın asıl anlamı: yanlış bir LLM tahmini, füzyonun açıkça daha
    alakalı bulduğu sonucu tepeden indirememeli."""
    strong_but_unscored = 1.00
    weak_but_top_scored = 0.80 * _cmp_multiplier(10.0)
    assert strong_but_unscored > weak_but_top_scored


# ---------------- kalıcılaştırma eşlemesi ----------------

def test_scores_are_keyed_to_the_actual_hit_not_the_model_echo(fake_cl):
    """Model "name" alanına dosya/satır bilgisi karıştırabiliyor (canlı görüldü);
    koleksiyon/id her zaman asıl hit'ten alınmalı."""
    rows = [{"i": 1, "name": "Split (mORMot/SynCommons.pas L3193)", "stability": 8, "performance": 6}]
    assert save_compare_scores(rows, HITS, "q") == 1
    payload = fake_cl.points[0].payload
    assert (payload["collection"], payload["chunk_id"]) == ("mORMot2", 111)
    assert payload["combined"] == pytest.approx(7.0)


def test_rescoring_the_same_chunk_overwrites_instead_of_accumulating(fake_cl):
    """Deterministik nokta id'si: aynı chunk ikinci kez puanlanınca üzerine
    yazılmalı, yoksa çelişen kayıtlar birikir ve hangisinin geçerli olduğu
    belirsizleşirdi."""
    first = save_compare_scores([{"i": 1, "stability": 9, "performance": 9}], HITS)
    second = save_compare_scores([{"i": 1, "stability": 2, "performance": 2}], HITS)
    assert first == second == 1
    assert fake_cl.points[0].id == fake_cl.points[1].id == _cmp_point_id("mORMot2", 111)


def test_out_of_range_model_output_is_clamped(fake_cl):
    """Model 1-10 dışına çıkabiliyor; kırpılmazsa çarpan bandı delinir."""
    save_compare_scores([{"i": 1, "stability": 99, "performance": -5}], HITS)
    p = fake_cl.points[0].payload
    assert p["stability"] == 10.0 and p["performance"] == 1.0
    assert 1.0 - CMP_SCORE_WEIGHT <= _cmp_multiplier(p["combined"]) <= 1.0 + CMP_SCORE_WEIGHT


def test_bogus_row_index_is_skipped_not_crashed(fake_cl):
    """Model bazen var olmayan bir sıra numarası uyduruyor — tablo düşmemeli."""
    rows = [{"i": 99, "stability": 8, "performance": 8},
            {"i": "x", "stability": 8, "performance": 8},
            {"i": 2, "stability": 7, "performance": 7}]
    assert save_compare_scores(rows, HITS) == 1
    assert fake_cl.points[0].payload["chunk_id"] == 222


# ---------------- puanı geri alma (kullanıcı isteği) ----------------
# Puan sıralamayı etkilediği için geri alınabilir OLMALI: yanlış bir LLM tahmini
# bir chunk'ı aşağı ittiyse, tek çare "yeniden karşılaştırma üretip üzerine
# yazmak" olmamalı.

def test_deleting_one_score_leaves_the_others_alone(fake_cl):
    save_compare_scores([{"i": 1, "stability": 9, "performance": 9},
                         {"i": 2, "stability": 2, "performance": 2}], HITS)
    assert delete_compare_score("mORMot2", 111) == 1
    remaining = [(s["collection"], s["chunk_id"]) for s in list_compare_scores()]
    assert remaining == [("mORMot2", 222)]


def test_deleted_score_stops_affecting_ranking_immediately(fake_cl):
    """Silme ÖNBELLEĞİ de geçersiz kılmalı — yoksa kullanıcı sildiğini görür
    ama sıralama TTL dolana kadar eski puanla çalışmaya devam ederdi."""
    save_compare_scores([{"i": 1, "stability": 10, "performance": 10}], HITS)
    assert _cmp_scores().get(("mORMot2", 111)) == 10.0
    delete_compare_score("mORMot2", 111)
    assert ("mORMot2", 111) not in _cmp_scores()


def test_clearing_returns_ranking_to_its_no_scores_state(fake_cl):
    save_compare_scores([{"i": 1, "stability": 9, "performance": 9},
                         {"i": 2, "stability": 3, "performance": 3}], HITS)
    assert clear_compare_scores() == 2
    assert list_compare_scores() == [] and _cmp_scores() == {}


def test_deleting_a_score_that_does_not_exist_is_harmless(fake_cl):
    save_compare_scores([{"i": 1, "stability": 9, "performance": 9}], HITS)
    assert delete_compare_score("mORMot2", 999999) == 0
    assert len(list_compare_scores()) == 1


def test_delete_never_raises_when_qdrant_is_down(monkeypatch):
    class Broken:
        def collection_exists(self, *a, **k):
            raise RuntimeError("qdrant yok")
    monkeypatch.setattr(retrieval, "cl", Broken())
    assert delete_compare_score("c", 1) == 0
    assert clear_compare_scores() == 0
    assert list_compare_scores() == []


def test_saving_never_raises_when_qdrant_is_down(monkeypatch):
    """Puan saklamak bir iyileştirme — tabloyu düşürmemeli."""
    class Broken:
        def collection_exists(self, *a, **k):
            raise RuntimeError("qdrant yok")
    monkeypatch.setattr(retrieval, "cl", Broken())
    assert save_compare_scores([{"i": 1, "stability": 8, "performance": 8}], HITS) == 0
