"""4.1 beta 2: correções do relatório de QA (EGT-xxx). Cada teste cita o ID do achado."""
import json
import os
import sqlite3
import sys
import time

import pytest
from fastapi.testclient import TestClient

from egt import demo, safeio, userscript
from egt.app import AppController
from egt.config import Settings, apply_changes, set_engine_enabled
from egt.db import Database
from egt.glossary import Glossary
from egt.ocr_script import parse_ocr_output
from egt.profiles import Profile, ProfileStore, slug
from egt.server.app import create_app
from egt.translate import TranslationCache, TranslationManager
from egt.translate.base import TranslationError, Translator
from egt.userscript import ScriptError, execute, parse_output, strip_unsafe

PY = sys.executable
TOKEN = "t0k3n-de-teste"
H = {"x-egt-token": TOKEN}


@pytest.fixture(autouse=True)
def _clean_notices():
    safeio.NOTICES.clear()
    yield
    safeio.NOTICES.clear()


def bads(path):
    return safeio.bad_copies(path)


# ------------------------------------------------------------------ EGT-001: seção com tipo errado
@pytest.mark.parametrize("section", ["box", "capture", "ui", "filters", "translation", "ai", "hotkeys", "ocr"])
@pytest.mark.parametrize("value", [None, 5, [], "x", [1, 2]])
def test_egt001_section_wrong_type_opens_with_defaults(tmp_path, section, value):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({section: value, "last_profile": "Meu jogo"}))
    s = Settings(f)                                          # antes: AttributeError no boot
    assert isinstance(s.get(section), dict)
    assert s.get("last_profile") == "Meu jogo"               # o resto do arquivo continua valendo
    assert bads(f), "o original deve ficar guardado como .bad-<data>"
    assert any(n["code"] == "file_repaired" for n in safeio.notices())


# ------------------------------------------------------------------ EGT-004: um valor ruim não apaga tudo
def test_egt004_one_bad_value_keeps_everything_else_and_keys(tmp_path):
    f = tmp_path / "settings.json"
    s = Settings(f)
    s.set_secret("translation.deepl_key", "chave-secreta-123")
    apply_changes(s, {"ui.language": "en", "translation.enabled": ["google", "mymemory"], "box.font_size": 21})
    data = json.loads(f.read_text())
    data["filters"]["stable_ms"] = "abc"
    data["capture"]["interval"] = "rapido"
    f.write_text(json.dumps(data))
    s2 = Settings(f)
    assert s2.get("filters.stable_ms") == 450 and s2.get("capture.interval") == 1.0    # só os campos ruins
    assert s2.get("ui.language") == "en" and s2.get("box.font_size") == 21
    assert s2.get("translation.enabled") == ["google", "mymemory"]
    assert s2.secret("translation.deepl_key") == "chave-secreta-123"                 # chave cifrada preservada
    on_disk = json.loads(f.read_text())
    assert on_disk["ui"]["language"] == "en"                                          # não regravou com padrões
    assert len(bads(f)) == 1 and json.loads(bads(f)[0].read_text())["filters"]["stable_ms"] == "abc"


def test_egt004_numbers_out_of_range_are_clamped_not_reset(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"capture": {"interval": 99}, "filters": {"min_chars": -4}, "ui": {"language": "es"}}))
    s = Settings(f)
    assert s.get("capture.interval") == 5.0 and s.get("filters.min_chars") == 1 and s.get("ui.language") == "es"
    assert not bads(f)                                       # limitar não é "arquivo danificado"


# ------------------------------------------------------------------ EGT-005: BOM / UTF-16 / lixo
def test_egt005_bom_and_utf16_are_read(tmp_path):
    f = tmp_path / "settings.json"
    f.write_bytes(b"\xef\xbb\xbf" + json.dumps({"ui": {"language": "ja"}}).encode())
    assert Settings(f).get("ui.language") == "ja"
    f.write_bytes(json.dumps({"ui": {"language": "ko"}}).encode("utf-16"))
    assert Settings(f).get("ui.language") == "ko"
    assert not bads(f)


@pytest.mark.parametrize("body", [b"", b"{lixo", b"[]", b"null", b"\x00\x01\x02"])
def test_egt005_unreadable_settings_get_backup_and_notice(tmp_path, body):
    f = tmp_path / "settings.json"
    f.write_bytes(body)
    s = Settings(f)
    assert s.get("ui.language") == "auto"
    copies = bads(f)
    assert len(copies) == 1 and copies[0].read_bytes() == body
    assert safeio.notices()[0]["code"] == "file_repaired" and safeio.notices()[0]["file"] == "settings.json"


def test_bad_backups_are_capped_and_wiped_with_keys(tmp_path):
    f = tmp_path / "settings.json"
    for _ in range(6):
        f.write_text("{lixo")
        Settings(f)
        time.sleep(0.01)
    assert len(bads(f)) <= safeio.BAD_KEEP
    s = Settings(f)
    s.set_secret("ai.gemini_key", "abc")
    s.set_secret("ai.gemini_key", "")                        # "remover chave" apaga também as cópias .bad-*
    assert not bads(f)


# ------------------------------------------------------------------ EGT-021
def test_egt021_script_enabled_string_false_is_false(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"script": {"enabled": "false"}}))
    assert Settings(f).get("script.enabled") is False


# ------------------------------------------------------------------ verificação automática × desligados pelo usuário
class Fake(Translator):
    def __init__(self, eid, result="Olá, aventureiro! O portão está fechado.", ok=True):
        self.id, self.name, self.result, self.ok, self.calls = eid, eid, result, ok, 0

    def available(self):
        return (self.ok, "")

    def translate(self, text, src, tgt):
        self.calls += 1
        return self.result


@pytest.fixture()
def ctrl(tmp_path):
    c = AppController(settings=Settings(tmp_path / "settings.json"), db=Database(tmp_path / "db.sqlite"),
                      profiles=ProfileStore(tmp_path / "profiles"), glossary=Glossary(tmp_path / "gloss.json"))
    yield c
    c.pipeline.stop(wait=True)


def test_user_disabled_is_remembered_and_autocheck_never_reenables(ctrl, monkeypatch):
    monkeypatch.delenv("EGT_NO_AUTOCHECK", raising=False)
    fakes = {e: Fake(e) for e in ("mymemory", "google", "bing", "yandex", "deepl")}
    import egt.app as appmod
    monkeypatch.setattr(appmod, "engine_factories", lambda settings, timeout=None: {k: (lambda v=v: v) for k, v in fakes.items()})
    ctrl.settings.set("translation.order", list(fakes))
    ctrl.settings.set("translation.enabled", ["mymemory", "google", "bing", "deepl"])
    set_engine_enabled(ctrl.settings, "bing", False)                      # usuário desligou
    apply_changes(ctrl.settings, {"translation.enabled": ["mymemory", "google"]})   # e o DeepL (pago) pela lista
    assert set(ctrl.settings.get("translation.user_disabled")) == {"bing", "deepl"}
    st = ctrl.run_autocheck()
    assert st["activated"] == ["yandex"]                                  # nunca desligado → pode ligar
    assert ctrl.settings.get("translation.enabled") == ["mymemory", "google", "yandex"]
    assert fakes["bing"].calls == 0 and fakes["deepl"].calls == 0          # nem testa (não gasta cota paga)
    set_engine_enabled(ctrl.settings, "bing", True)                       # religou → volta a valer a verificação
    assert "bing" not in ctrl.settings.get("translation.user_disabled")
    assert ctrl.settings.get("translation.enabled") == ["mymemory", "google", "bing", "yandex"]


def test_user_disabled_migration_seeds_only_paid_providers(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"translation": {"enabled": ["mymemory", "deepl"]}, "migrations": ["mymemory_first"]}))
    s = Settings(f)
    ud = s.get("translation.user_disabled")
    assert "deepl" not in ud                                  # estava ligado: continua podendo ser verificado
    assert {"microsoft", "gcloud", "baidu", "youdao", "niutrans"} <= set(ud)
    assert not ({"google", "bing", "yandex", "mozhi", "apertium", "libre", "argos"} & set(ud))   # grátis: nunca
    assert "user_disabled" in json.loads(f.read_text())["migrations"]
    assert Settings(tmp_path / "novo.json").get("translation.user_disabled") == []     # instalação nova: nada


def test_user_disabled_not_editable_and_toggle_api(ctrl):
    demo.install(ctrl)
    with TestClient(create_app(ctrl, TOKEN), base_url="http://127.0.0.1") as c:
        r = c.patch("/api/settings", json={"changes": {"translation.user_disabled": []}}, headers=H)
        assert r.status_code == 422
        r = c.post("/api/translation/toggle", json={"engine": "google", "on": False}, headers=H)
        assert r.status_code == 200 and "google" not in ctrl.settings.get("translation.enabled")
        assert "google" in r.json()["settings"]["translation"]["user_disabled"]
        assert c.post("/api/translation/toggle", json={"engine": "nada", "on": True}, headers=H).status_code == 422
        snap = c.get("/api/state", headers=H).json()
        assert "notices" in snap


# ------------------------------------------------------------------ EGT-002: banco corrompido
@pytest.mark.parametrize("kind", ["garbage", "header", "dir"])
def test_egt002_corrupt_database_is_recreated(tmp_path, kind):
    p = tmp_path / "egt.sqlite3"
    if kind == "garbage":
        p.write_bytes(b"isto nao e um banco" * 100)
    elif kind == "header":
        p.write_bytes(b"SQLite format 3\x00" + b"\xff" * 80)
    else:
        p.mkdir()
    db = Database(p)
    db.execute("INSERT INTO history(ts, original, translated) VALUES (1, 'a', 'b')") if _has_history_cols(db) else None
    assert db.path in (str(p), ":memory:")
    assert bads(p)
    assert any(n["code"] == "db_reset" for n in safeio.notices())
    db.close()


def _has_history_cols(db):
    cols = {r[1] for r in db.execute("PRAGMA table_info(history)")}
    return {"ts", "original", "translated"} <= cols


def test_egt002_healthy_database_untouched(tmp_path):
    p = tmp_path / "egt.sqlite3"
    Database(p).close()
    Database(p).close()
    assert not bads(p) and not safeio.notices()


# ------------------------------------------------------------------ EGT-019: glossário
def test_egt019_one_bad_rule_does_not_wipe_glossary(tmp_path):
    f = tmp_path / "glossary.json"
    f.write_bytes(b"\xef\xbb\xbf" + json.dumps({"rules": [None, {"find": "HP", "replace": "PV"}, 5],
                                                 "keep": ["Nina", None]}).encode())
    g = Glossary(f)
    assert [r["find"] for r in g.rules] == ["HP"] and g.keep == ["Nina"]
    assert bads(f) and safeio.notices()[0]["file"] == "glossary.json"
    g.set_data(g.rules + [{"find": "MP", "replace": "PM"}], g.keep)       # salvar (atômico) mantém o que valia
    d = json.loads(f.read_text(encoding="utf-8"))
    assert [r["find"] for r in d["rules"]] == ["HP", "MP"] and d["keep"] == ["Nina"]


def test_egt019_invalid_glossary_json_backed_up(tmp_path):
    f = tmp_path / "glossary.json"
    f.write_text("{quebrado")
    g = Glossary(f)
    assert g.rules == [] and bads(f)


# ------------------------------------------------------------------ EGT-022: arquivo "profiles"
def test_egt022_profiles_file_instead_of_folder(tmp_path):
    p = tmp_path / "profiles"
    p.write_text("x")
    store = ProfileStore(p)
    assert p.is_dir() and bads(p)
    store.save(Profile(name="Jogo"))
    assert store.list() == ["Jogo"]


# ------------------------------------------------------------------ EGT-010 / 011: perfis
def test_egt010_similar_names_are_different_profiles(tmp_path):
    st = ProfileStore(tmp_path / "profiles")
    for n in ("Jogo 1", "Jogo_1", "FF VII!", "FF VII?", "🎮", "🔥🔥", "   x"):
        p = Profile(name=n)
        p.interval = 1.5
        st.save(p)
    assert sorted(st.list()) == sorted(["Jogo 1", "Jogo_1", "FF VII!", "FF VII?", "🎮", "🔥🔥", "   x"])
    assert st.delete("Jogo 1") and "Jogo_1" in st.list() and "Jogo 1" not in st.list()
    assert st.load("FF VII?").name == "FF VII?"


def test_egt010_profile_named_last_session_does_not_clobber_session(tmp_path):
    st = ProfileStore(tmp_path / "profiles")
    sess = Profile(name="Sessão")
    sess.target = "es"
    st.save_last(sess)
    st.save(Profile(name="_last_session"))
    assert st.load_last().name == "Sessão" and "_last_session" in st.list()


def test_egt011_windows_reserved_names_and_case(tmp_path):
    for n in ("CON", "con", "nul", "COM1", "lpt9", "aux.txt", "Jogo."):
        s = slug(n)
        assert s.split(".")[0].upper() not in {"CON", "PRN", "AUX", "NUL", "COM1", "LPT9"} and not s.endswith(".")
    st = ProfileStore(tmp_path / "profiles")
    st.save(Profile(name="Jogo"))
    st.save(Profile(name="jogo"))                            # mesmo perfil (sem diferenciar maiúsculas)
    assert len(st.list()) == 1 and st.exists("JOGO")


# ------------------------------------------------------------------ EGT-012: sessão salva sem fechar o app
def test_egt012_session_saved_shortly_after_change(ctrl, monkeypatch):
    monkeypatch.setattr(AppController, "SESSION_DEBOUNCE", 0.1)
    assert ctrl.set_region("uni", [10, 10, 300, 120])
    f = ctrl.profiles.dir / "_last_session.json"
    for _ in range(50):
        if f.exists():
            break
        time.sleep(0.05)
    assert json.loads(f.read_text())["region_single"] == [10, 10, 300, 120]
    ctrl.update_profile(target="ja")
    time.sleep(0.4)
    assert json.loads(f.read_text())["target"] == "ja"


# ------------------------------------------------------------------ EGT-008 / 007: execução dos scripts
def _script(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(body, encoding="utf-8")
    return p


def test_egt008_timeout_holds_when_script_never_reads_big_stdin(tmp_path):
    p = _script(tmp_path, "dorme.py", "import time\ntime.sleep(30)\nprint('tarde')\n")
    t0 = time.time()
    with pytest.raises(ScriptError) as e:
        execute(str(p), {"blob": "A" * 3_000_000}, timeout=1.0)        # 3 MB: enche o pipe do stdin
    assert e.value.code == "timeout" and time.time() - t0 < 6


@pytest.mark.skipif(os.name == "nt", reason="usa sleep do POSIX")
def test_egt007_grandchild_holding_stdout_does_not_lose_output(tmp_path):
    p = _script(tmp_path, "neto.py", "import json, subprocess, sys\nsys.stdin.read()\n"
                "print(json.dumps({'outputs': ['ok']}), flush=True)\n"
                "subprocess.Popen(['sleep', '20'])\n")
    out, _err, _ms = execute(str(p), {"x": 1}, timeout=8)
    assert parse_output(out, 1)[0] == ["ok"]


# ------------------------------------------------------------------ EGT-023: só `{"` conta como JSON
def test_egt023_broken_json_is_error_but_braces_text_is_text():
    with pytest.raises(ScriptError) as e:
        parse_output('{"outputs": ["a",', 1)
    assert e.value.code == "bad_output"
    assert parse_output("{player} venceu", 1) == (["{player} venceu"], "text")
    assert parse_output('{ "outputs": ["ok"] }', 1) == (["ok"], "json")
    with pytest.raises(ScriptError):
        parse_ocr_output('{"outputs": ["Hello there"],}', 1)
    assert parse_ocr_output("{HP} 100", 1) == ([("{HP} 100", None)], "text")


# ------------------------------------------------------------------ EGT-006: reaprovar não mostra "alterado"
def test_egt006_reapprove_after_same_size_edit(tmp_path):
    p = _script(tmp_path, "a.py", "print('VERSAO_A')\n")
    st = os.stat(p)
    h_a = userscript.inspect(str(p))["sha256"]
    assert userscript.current_hash(str(p)) == h_a
    p.write_text("print('VERSAO_B')\n", encoding="utf-8")              # mesmo tamanho
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))                    # mesma data
    h_b = userscript.inspect(str(p))["sha256"]                          # a confirmação relê de verdade
    assert h_b != h_a and userscript.current_hash(str(p)) == h_b       # e o cache acompanha (sem falso "alterado")


# ------------------------------------------------------------------ EGT-037: controles e overrides de direção
def test_egt037_strip_controls_and_bidi_overrides_only():
    s = "a\u202eb\u2066c\u2069\x00d\x1be\x7f\u200dZWJ\u200cZWNJ\u200eLRM\u200fRLM\n\tok"
    out = strip_unsafe(s)
    assert out == "abcde\u200dZWJ\u200cZWNJ\u200eLRM\u200fRLM\n\tok"
    assert parse_output("\u202eolleh", 1)[0] == ["olleh"]
    assert parse_output('{"outputs": ["a\\u0000b\\u202ec\\u001b[31m"]}', 1)[0] == ["abc[31m"]     # escapado no JSON
    assert parse_ocr_output('{"outputs": [{"text": "x\\u202ey", "confidence": 90}]}', 1)[0] == [("xy", 90.0)]


# ------------------------------------------------------------------ EGT-015: MyMemory com memória "fuzzy"
def test_egt015_mymemory_rejects_fuzzy_memory_of_other_sentence():
    from egt.translate.mymemory import pick_match
    q = "The quick brown fox jumps over the lazy"
    data = {"responseData": {"translatedText": "A rápida raposa marrom pula sobre o cachorro preguiçoso", "match": 0.96},
            "matches": [{"segment": q + " dog", "translation": "A rápida raposa marrom pula sobre o cachorro preguiçoso",
                         "created-by": "Public_Corpora", "match": 0.96}]}
    assert pick_match(q, data) == ""
    data["matches"].append({"segment": q, "translation": "A rápida raposa marrom pula sobre o preguiçoso",
                            "created-by": "MT!", "match": 0.85})
    assert pick_match(q, data) == "A rápida raposa marrom pula sobre o preguiçoso"
    exact = {"responseData": {"translatedText": "Pressione qualquer tecla", "match": 1},
             "matches": [{"segment": "Press any key", "translation": "Pressione qualquer tecla", "created-by": "MateCat", "match": 1}]}
    assert pick_match("Press any key", exact) == "Pressione qualquer tecla"


def test_egt015_low_quality_does_not_bench_the_engine():
    class LowQ(Fake):
        def translate(self, text, src, tgt):
            self.calls += 1
            raise TranslationError("baixa qualidade", "low_quality")
    a, b = LowQ("mymemory"), Fake("google", "dois")
    m = TranslationManager(TranslationCache(Database()), lambda: [a, b])
    assert m.translate("Hello there friend", "en", "pt").engine == "google"
    m.translate("Another sentence here", "en", "pt")
    assert a.calls == 2                                     # continua 1º da fila na frase seguinte
