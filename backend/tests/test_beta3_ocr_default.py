"""4.1 beta 3: OCR sem configuração no primeiro uso.

- a detecção dos motores é real (Tesseract = pytesseract + executável);
- a lista mostra os instalados primeiro e mantém os outros como "não instalado";
- se o motor do perfil não lê (instalação nova, Tesseract desinstalado), o perfil passa para o primeiro utilizável
  e isso é salvo; a escolha do usuário por um motor que funciona nunca é trocada; o script de OCR não é tocado.
"""
import json
import time

import pytest
from fastapi.testclient import TestClient

from egt import ocr
from egt.app import AppController
from egt.config import Settings
from egt.db import Database
from egt.glossary import Glossary
from egt.profiles import Profile, ProfileStore
from egt.server.app import create_app

TOKEN = "t0k3n-de-teste"
H = {"x-egt-token": TOKEN}


def _only(monkeypatch, usable: set, tesseract_exe: bool = False):
    """Simula quais motores estão instalados (e se o executável do Tesseract existe)."""
    for cls in ocr.BACKENDS.values():
        ok = cls.id in usable
        monkeypatch.setattr(cls, "availability", classmethod(lambda c, ok=ok: (ok, "ok" if ok else "não instalado")))
    monkeypatch.setattr(ocr, "find_tesseract", lambda configured="": "/fake/tesseract" if tesseract_exe else None)


def _ctrl(tmp_path, profile: Profile | None = None):
    store = ProfileStore(tmp_path / "profiles")
    if profile is not None:
        store.save_last(profile)
    return AppController(settings=Settings(tmp_path / "settings.json"), db=Database(tmp_path / "db.sqlite"),
                         profiles=store, glossary=Glossary(tmp_path / "gloss.json"))


@pytest.fixture(autouse=True)
def _fast_session(monkeypatch):
    monkeypatch.setattr(AppController, "SESSION_DEBOUNCE", 0.05)


def _wait_session(c, key, value):
    f = c.profiles.dir / "_last_session.json"
    for _ in range(60):
        if f.exists() and json.loads(f.read_text()).get(key) == value:
            return True
        time.sleep(0.05)
    return False


def test_status_lists_installed_first_and_keeps_the_others(monkeypatch):
    _only(monkeypatch, {"tesseract", "rapidocr"})            # pytesseract presente, mas sem o executável
    st = ocr.status()
    ids = [e["id"] for e in st]
    assert ids[0] == "rapidocr" and set(ids) == set(ocr.BACKENDS)          # todos continuam na lista
    tess = next(e for e in st if e["id"] == "tesseract")
    assert tess["available"] is False and "executável" in tess["detail"] and tess["pip_hint"]
    avail = [e["available"] for e in st]
    assert avail == sorted(avail, reverse=True)                            # instalados antes dos não instalados


def test_status_with_real_tesseract_keeps_it_on_top(monkeypatch):
    _only(monkeypatch, {"tesseract", "rapidocr"}, tesseract_exe=True)
    assert [e["id"] for e in ocr.status()][:2] == ["tesseract", "rapidocr"]


def test_fresh_install_without_tesseract_switches_and_persists(tmp_path, monkeypatch):
    _only(monkeypatch, {"tesseract", "rapidocr"})
    c = _ctrl(tmp_path)
    try:
        assert c.profile.ocr_engine == "rapidocr"
        assert c.metrics()["ocr_engine"] == "rapidocr" and c.build_config().ocr_engine == "rapidocr"
        assert c.snapshot()["ocr"][0]["id"] == "rapidocr"
        assert _wait_session(c, "ocr_engine", "rapidocr")                 # salvo: a próxima abertura já vem certa
        assert c.settings.get("ocr_script.enabled") is False               # o script de OCR não é tocado
    finally:
        c.pipeline.stop(wait=True)


def test_tesseract_installed_stays_default(tmp_path, monkeypatch):
    _only(monkeypatch, {"tesseract", "rapidocr"}, tesseract_exe=True)
    c = _ctrl(tmp_path)
    try:
        assert c.profile.ocr_engine == "tesseract"
    finally:
        c.pipeline.stop(wait=True)


def test_user_choice_of_a_usable_engine_is_kept(tmp_path, monkeypatch):
    _only(monkeypatch, {"tesseract", "rapidocr", "easyocr"}, tesseract_exe=True)
    c = _ctrl(tmp_path, Profile(ocr_engine="easyocr"))
    try:
        assert c.profile.ocr_engine == "easyocr"                          # não volta para o Tesseract
        assert c.ensure_usable_engine() is False and c.profile.ocr_engine == "easyocr"
    finally:
        c.pipeline.stop(wait=True)


def test_tesseract_uninstalled_later_switches_on_rescan(tmp_path, monkeypatch):
    _only(monkeypatch, {"tesseract", "rapidocr"}, tesseract_exe=True)
    c = _ctrl(tmp_path)
    try:
        assert c.profile.ocr_engine == "tesseract"
        _only(monkeypatch, {"tesseract", "rapidocr"}, tesseract_exe=False)     # usuário desinstalou o Tesseract
        with TestClient(create_app(c, TOKEN), base_url="http://127.0.0.1") as cl:
            eng = cl.get("/api/ocr/engines", headers=H).json()
            assert eng[0]["id"] == "rapidocr" and eng[-1]["available"] is False
            assert cl.get("/api/profile", headers=H).json()["ocr_engine"] == "rapidocr"
        assert _wait_session(c, "ocr_engine", "rapidocr")
    finally:
        c.pipeline.stop(wait=True)


def test_picking_a_not_installed_engine_keeps_the_one_that_reads(tmp_path, monkeypatch):
    _only(monkeypatch, {"rapidocr"})
    c = _ctrl(tmp_path)
    try:
        assert c.profile.ocr_engine == "rapidocr"
        c.update_profile(ocr_engine="easyocr")
        assert c.profile.ocr_engine == "rapidocr"
        c.update_profile(ocr_engine="rapidocr")
        assert c.profile.ocr_engine == "rapidocr"
    finally:
        c.pipeline.stop(wait=True)


def test_no_engine_installed_keeps_choice(tmp_path, monkeypatch):
    _only(monkeypatch, set())
    c = _ctrl(tmp_path)
    try:
        assert c.profile.ocr_engine == "tesseract"                        # nada a trocar: a aba mostra como instalar
        c.update_profile(ocr_engine="easyocr")
        assert c.profile.ocr_engine == "easyocr"
    finally:
        c.pipeline.stop(wait=True)


def test_loading_old_profile_with_missing_engine_switches(tmp_path, monkeypatch):
    _only(monkeypatch, {"rapidocr"})
    c = _ctrl(tmp_path)
    try:
        c.apply_profile(Profile(name="velho", ocr_engine="tesseract"))
        assert c.profile.ocr_engine == "rapidocr"
    finally:
        c.pipeline.stop(wait=True)


def test_ocr_script_on_is_not_touched(tmp_path, monkeypatch):
    _only(monkeypatch, {"rapidocr"})
    s = Settings(tmp_path / "settings.json")
    s.set("ocr_script.enabled", True)
    c = AppController(settings=s, db=Database(tmp_path / "db.sqlite"), profiles=ProfileStore(tmp_path / "profiles"),
                      glossary=Glossary(tmp_path / "gloss.json"))
    try:
        assert c.settings.get("ocr_script.enabled") is True
        assert c.profile.ocr_engine == "rapidocr"                         # o motor embutido guardado fica utilizável
    finally:
        c.pipeline.stop(wait=True)


def test_wanted_engine_shows_as_missing_and_is_used_once_installed(tmp_path, monkeypatch):
    _only(monkeypatch, {"rapidocr"})
    c = _ctrl(tmp_path)
    try:
        assert c.components_usage()["ocr_engine"] == "rapidocr"           # instalação nova: nada "faltando"
        c.update_profile(ocr_engine="tesseract")                          # usuário pediu o Tesseract (não instalado)
        assert c.profile.ocr_engine == "rapidocr"
        assert c.components_usage()["ocr_engine"] == "tesseract"          # o gerenciador oferece instalar
        assert c.ensure_usable_engine() is False                          # ainda não instalado: nada muda
        _only(monkeypatch, {"rapidocr", "tesseract"}, tesseract_exe=True)  # instalou pelo gerenciador
        assert c.ensure_usable_engine() is True
        assert c.profile.ocr_engine == "tesseract" and c.ocr_wanted is None
        assert _wait_session(c, "ocr_engine", "tesseract")
        c.update_profile(ocr_engine="rapidocr")                           # escolha explícita de um que funciona
        assert c.ensure_usable_engine() is False and c.profile.ocr_engine == "rapidocr"
    finally:
        c.pipeline.stop(wait=True)
