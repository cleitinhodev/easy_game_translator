"""4.1 beta 5 — modo correção (ajuste fino do texto capturado).

- com o modo ligado o pipeline não captura/lê/traduz sozinho e descarta traduções que estavam na fila: o texto que o
  usuário edita nunca é trocado; desligar volta ao automático e relê a tela na hora;
- "Traduzir" passa pelo MESMO caminho (substituições → idioma → fila/IA com glossário, ou o modo Scripts com A+B numa
  chamada só) e o resultado vira um evento "translation" normal (tela + histórico);
- nunca fica preso: Iniciar, trocar de perfil, de canal ou de região e reiniciar o backend voltam ao automático.
"""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from egt.app import AppController
from egt.config import Settings
from egt.db import Database
from egt.glossary import Glossary
from egt.pipeline import Pipeline, PipelineConfig
from egt.preprocess import PreprocessOptions
from egt.profiles import Profile, ProfileStore
from egt.server.app import create_app
from egt.translate.base import TranslationResult

from test_pipeline import Cap, FakeOcr, wait_for

TOKEN = "t0k3n-de-teste"
H = {"x-egt-token": TOKEN}


def _ctrl(tmp_path, profile=None):
    store = ProfileStore(tmp_path / "profiles")
    if profile is not None:
        store.save_last(profile)
    c = AppController(settings=Settings(tmp_path / "settings.json"), db=Database(tmp_path / "db.sqlite"),
                      profiles=store, glossary=Glossary(tmp_path / "gloss.json"))
    calls = []

    def fake_translate(text, src, tgt):             # fila de tradutores falsa (sem rede)
        calls.append((text, src, tgt))
        return TranslationResult(f"PT:{text}", engine="fake", src=src or "en", tgt=tgt)
    c.manager.translate = fake_translate
    return c, calls


def _events(c, kind):
    return [e for e in c.poll_events(200) if e.kind == kind]


# ---------------------------------------------------------------- pipeline em espera
def test_hold_stops_capture_ocr_and_translation_then_resumes():
    ocr = FakeOcr(["Hello brave world", "Second line of text", "Third one here"])
    cap = Cap()
    p = Pipeline(cap, lambda eid: ocr, lambda t, s, g: TranslationResult(f"PT:{t}", engine="f", src=s, tgt=g),
                 config=PipelineConfig(channels={"uni": (0, 0, 200, 60)}, interval=0.1, stable_ms=0,
                                       preprocess=PreprocessOptions(scale=1)))
    p.start()
    try:
        assert any(e.kind == "translation" for e in wait_for(p, lambda s: any(e.kind == "translation" for e in s)))
        p.hold = True
        time.sleep(0.25)
        p.drain()
        calls0 = cap.calls
        cap.variant = 3                                  # a tela muda, mas nada é lido nem traduzido
        p.translate_now()
        p.refresh("full")
        time.sleep(0.6)
        assert cap.calls == calls0
        assert not [e for e in p.drain() if e.kind in ("ocr", "translation", "pending", "empty")]
        p.hold = False
        p.refresh("full")                                # sair do modo correção: relê já
        evs = wait_for(p, lambda s: any(e.kind == "translation" for e in s))
        assert any(e.kind == "translation" for e in evs) and cap.calls > calls0
    finally:
        p.stop(wait=True)


def test_translation_in_flight_is_dropped_when_hold_turns_on():
    gate = threading.Event()

    def slow(text, src, tgt):
        gate.wait(2)
        return TranslationResult(f"PT:{text}", engine="f", src=src, tgt=tgt)
    p = Pipeline(Cap(), lambda eid: FakeOcr(["Hello brave world"]), slow,
                 config=PipelineConfig(channels={"uni": (0, 0, 200, 60)}, interval=0.1, stable_ms=0,
                                       preprocess=PreprocessOptions(scale=1)))
    p.start()
    try:
        wait_for(p, lambda s: any(e.kind == "ocr" for e in s))
        p.hold = True                                    # usuário ligou o modo correção com a tradução a caminho
        gate.set()
        time.sleep(0.5)
        assert not [e for e in p.drain() if e.kind == "translation"]
    finally:
        p.stop(wait=True)


# ---------------------------------------------------------------- controlador
def test_set_correction_posts_state_and_pauses_pipeline(tmp_path):
    c, _ = _ctrl(tmp_path)
    try:
        assert c.correction is False and c.snapshot()["correction"] is False
        assert c.set_correction(True) is True and c.pipeline.hold is True
        assert c.set_correction(True) is False                      # idempotente
        ev = _events(c, "correction")
        assert ev and ev[-1].data == {"active": True}
        assert c.snapshot()["correction"] is True
        assert c.translate_now() is False and c.last_error == "correction"   # F6 não traduz no modo correção
        c.set_correction(False)
        assert c.pipeline.hold is False and _events(c, "correction")[-1].data == {"active": False}
    finally:
        c.pipeline.stop(wait=True)


def test_translate_correction_uses_pipeline_path_glossary_and_history(tmp_path):
    c, calls = _ctrl(tmp_path, Profile(region_single=[0, 0, 300, 80], target="pt"))
    try:
        c.glossary.set_data([{"find": "0", "replace": "o"}], ["Nina"], save=False)
        c.set_correction(True)
        c.poll_events(200)
        out = c.translate_correction({"uni": "Hell0 Nina,\nwhere are you going"})
        assert out["uni"]["ok"] and out["uni"]["original"].startswith("Hello Nina")      # substituição aplicada
        sent = calls[-1][0]
        assert "Nina" not in sent and "\n" not in sent       # nome protegido pelo glossário e linhas juntadas
        assert "Nina" in out["uni"]["translated"]           # nome restaurado depois da tradução
        tr = _events(c, "translation")
        assert tr and tr[-1].data["manual"] is True and tr[-1].data["history"]               # foi para o histórico
        assert c.history.recent(5)[0]["original"].startswith("Hello Nina")
    finally:
        c.pipeline.stop(wait=True)


def test_translate_correction_empty_text_is_skipped(tmp_path):
    c, calls = _ctrl(tmp_path, Profile(region_single=[0, 0, 300, 80]))
    try:
        c.set_correction(True)
        out = c.translate_correction({"uni": "   "})
        assert out["uni"]["skipped"] and not calls
    finally:
        c.pipeline.stop(wait=True)


def test_dual_translates_both_channels_keeping_mapping(tmp_path):
    c, calls = _ctrl(tmp_path, Profile(mode="dual", region_a=[0, 0, 300, 80], region_b=[0, 100, 300, 180]))
    try:
        c.set_correction(True)
        c.poll_events(200)
        out = c.translate_correction({"a": "First channel text", "b": "Second channel text", "uni": "ignored"})
        assert set(out) == {"a", "b"}
        assert out["a"]["translated"] == "PT:First channel text" and out["b"]["translated"] == "PT:Second channel text"
        tr = {e.channel: e.data for e in _events(c, "translation")}
        assert tr["a"]["original"] == "First channel text" and tr["b"]["original"] == "Second channel text"
    finally:
        c.pipeline.stop(wait=True)


def test_scripts_mode_gets_a_and_b_in_one_call(tmp_path, monkeypatch):
    c, calls = _ctrl(tmp_path, Profile(mode="dual", region_a=[0, 0, 300, 80], region_b=[0, 100, 300, 180]))
    seen = []

    def batch(inputs, src, tgt, channels=None):
        seen.append((list(inputs), list(channels)))
        return [TranslationResult(f"S:{t}", engine="script", src=src, tgt=tgt) for t in inputs]
    try:
        monkeypatch.setattr(c.script, "active", lambda: True)
        monkeypatch.setattr(c, "translate_script_batch", batch)
        c.set_correction(True)
        out = c.translate_correction({"b": "Bee text here", "a": "Aye text here"})
        assert seen == [(["Aye text here", "Bee text here"], ["a", "b"])] and not calls     # ordem A, B; sem a fila
        assert out["a"]["translated"] == "S:Aye text here" and out["b"]["translated"] == "S:Bee text here"
    finally:
        c.pipeline.stop(wait=True)


@pytest.mark.parametrize("action", ["start", "mode", "region", "profile"])
def test_never_stuck_in_manual(tmp_path, action):
    c, _ = _ctrl(tmp_path, Profile(region_single=[0, 0, 300, 80]))
    try:
        c.set_correction(True)
        if action == "start":
            c.start()
        elif action == "mode":
            c.update_profile(mode="dual")
        elif action == "region":
            c.set_region("uni", [10, 10, 200, 90])
        else:
            c.apply_profile(Profile(name="outro", region_single=[0, 0, 100, 40]))
        assert c.correction is False and c.pipeline.hold is False
    finally:
        c.pipeline.stop(wait=True)


def test_stop_and_target_change_keep_correction(tmp_path):
    c, _ = _ctrl(tmp_path, Profile(region_single=[0, 0, 300, 80]))
    try:
        c.set_correction(True)
        c.stop()
        c.update_profile(target="es")                   # dá para corrigir e traduzir para outro idioma
        assert c.correction is True
    finally:
        c.pipeline.stop(wait=True)


def test_backend_restart_is_automatic(tmp_path):
    c, _ = _ctrl(tmp_path, Profile(region_single=[0, 0, 300, 80]))
    c.set_correction(True)
    c.shutdown()
    c2, _ = _ctrl(tmp_path)
    try:
        assert c2.correction is False and c2.pipeline.hold is False
    finally:
        c2.pipeline.stop(wait=True)


# ---------------------------------------------------------------- API
def test_api_correction_endpoints(tmp_path):
    c, _ = _ctrl(tmp_path, Profile(region_single=[0, 0, 300, 80]))
    try:
        with TestClient(create_app(c, TOKEN), base_url="http://127.0.0.1") as cl:
            assert cl.post("/api/correction", json={"active": True}).status_code == 401
            assert cl.post("/api/correction/translate", headers=H, json={"texts": {"uni": "x"}}).status_code == 409
            r = cl.post("/api/correction", headers=H, json={"active": True}).json()
            assert r["active"] is True
            r = cl.post("/api/correction/translate", headers=H, json={"texts": {"uni": "Hello there friend"}}).json()
            assert r["ok"] and r["results"]["uni"]["translated"] == "PT:Hello there friend"
            assert cl.post("/api/correction/translate", headers=H, json={"texts": {"uni": "x" * 5001}}).status_code == 422
            assert cl.get("/api/state", headers=H).json()["correction"] is True
            assert cl.post("/api/correction", headers=H, json={"active": False}).json()["active"] is False
    finally:
        c.pipeline.stop(wait=True)
