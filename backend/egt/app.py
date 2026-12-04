"""Controlador central (sem interface): serviços, perfil atual, pipeline e eventos.

Headless controller: services + current profile + pipeline. A camada HTTP/WebSocket
(`egt.server`) e os testes só falam com esta classe.
"""
from __future__ import annotations

import logging
import re
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Callable, Optional

from . import ocr as ocr_mod
from . import paths, safeio
from .capture.screen import ScreenGrabber, list_monitors, normalize_bbox
from .config import Settings
from .db import Database
from .glossary import Glossary
from .history import HistoryStore
from .languages import ALPHABETS, TARGET_LANGUAGES, alphabet as alphabet_info, detect_any, detect_source, smart_join_lines
from .pipeline import Event, Pipeline, PipelineConfig
from .preprocess import PreprocessOptions
from .profiles import Profile, ProfileStore
from .translate import TranslationCache, TranslationManager, build_engines
from .translate.base import TranslationResult
from .translate.manager import engine_factories
from .userscript import ScriptError, ScriptRunner
from .ocr_script import OcrScriptBackend, sweep_temp
from .pipeline import SCRIPT_ENGINE

log = logging.getLogger(__name__)

REGION_ATTR = {"uni": "region_single", "a": "region_a", "b": "region_b"}


class AppController:
    def __init__(self, settings: Optional[Settings] = None, db: Optional[Database] = None,
                 profiles: Optional[ProfileStore] = None, glossary: Optional[Glossary] = None,
                 grabber: Optional[ScreenGrabber] = None):
        self.settings = settings or Settings()
        self._components = None
        try:                                    # pasta de componentes do usuário (opcional; nunca atrapalha o que já funciona)
            from .components.store import get_store, setup_environment
            setup_environment(get_store())
        except Exception:  # noqa: BLE001
            log.warning("pasta de componentes indisponível", exc_info=True)
        self.db = db or Database(paths.database_file())
        self.cache = TranslationCache(self.db)
        self.history = HistoryStore(self.db)
        self.glossary = glossary or Glossary(paths.glossary_file())
        self.profiles = profiles or ProfileStore()
        self.grabber = grabber or ScreenGrabber()
        self.ocr = ocr_mod.OcrRegistry(lambda: self.settings.section("ocr"))
        self.manager = TranslationManager(
            self.cache, lambda: build_engines(self.settings),
            lambda: bool(self.settings.get("translation.cache_only", False)))
        # 4.1 beta: script de OCR do usuário (motor "script", exclusivo com os motores embutidos)
        self.ocr_script = OcrScriptBackend(self.settings, lambda: self.profile.preprocess.to_dict())
        try:
            sweep_temp()
        except Exception:  # noqa: BLE001
            pass
        self.pipeline = Pipeline(self.grabber.grab, self.ocr_provider, self.translate_pipeline_text,
                                 replace_fn=self.glossary.apply_replacements)
        self.script = ScriptRunner(self.settings)
        self.pipeline.batch_fn = self.translate_script_batch       # modo Scripts: canal A + B numa chamada só
        self.pipeline.batch_active = self.script.active
        self.autocheck_state: dict = {"state": "idle", "done": 0, "total": 0, "passed": [], "failed": [],
                                      "activated": [], "running": []}
        self._ac_lock = threading.Lock()
        self._session_timer: Optional[threading.Timer] = None
        self._session_lock = threading.Lock()
        self.running = False
        self.last_error = ""
        self.last_translation: dict = {}
        self.net = "unknown"            # online | offline | cache | unknown
        self._net_checked = 0.0
        self._started = time.time()
        # 4.1 beta 3: motor que o usuário pediu mas não está instalado (só na memória). O perfil fica com um que lê; o
        # gerenciador de componentes mostra o pedido como "faltando" e, ao instalar, o app passa para ele sozinho.
        self.ocr_wanted: Optional[str] = None
        # 4.1 beta 5 — modo correção (só na memória: reiniciar o backend sempre volta ao automático)
        self.correction = False
        self.profile: Profile = (self.profiles.load_last() or Profile())
        self.profile.interval = float(self.settings.get("capture.interval", self.profile.interval))
        self._pick_default_engine()
        self.sync()

    def _pick_default_engine(self) -> None:
        """Compatibilidade: ver ensure_usable_engine()."""
        self.ensure_usable_engine()

    def ensure_usable_engine(self, persist: bool = True) -> bool:
        """4.1 beta 3 — OCR sem configuração no primeiro uso: se o motor do perfil não está utilizável de verdade
        (instalação nova sem Tesseract, Tesseract desinstalado…), o perfil passa para o primeiro motor utilizável e
        isso é salvo, para a interface mostrar o motor que realmente lê. A escolha do usuário por um motor utilizável
        nunca é trocada, e o script de OCR (ocr_script.enabled) não é tocado. Devolve True se trocou."""
        try:
            wanted = getattr(self, "ocr_wanted", None)
            if wanted and self.ocr.usable(wanted):          # o motor pedido foi instalado: passa a usar ele
                self.ocr_wanted = None
                if wanted != self.profile.ocr_engine:
                    self.profile.ocr_engine = wanted
                    if persist and hasattr(self, "pipeline"):
                        self.sync()
                        self.schedule_session_save()
                    return True
            if self.ocr.usable(self.profile.ocr_engine):
                return False
            alt = self.ocr.first_usable(self.profile.ocr_engine)
        except Exception:  # noqa: BLE001
            return False
        if not alt or alt == self.profile.ocr_engine:
            return False                       # nenhum motor instalado: mantém a escolha (a aba OCR mostra como instalar)
        log.info("OCR '%s' indisponível; padrão agora é '%s'", self.profile.ocr_engine, alt)
        self.profile.ocr_engine = alt
        if persist and hasattr(self, "pipeline"):
            self.sync()
            self.schedule_session_save()
        return True

    def ocr_status(self) -> list[dict]:
        """Motores de OCR com detecção real (instalados primeiro) para a aba OCR e a barra de opções."""
        return self.ocr.status()

    # ------------------------------------------------------------ OCR (embutido ou script)
    def ocr_provider(self, engine_id: str):
        """Motor do pipeline: "script" = script de OCR do usuário; senão o motor embutido (com reserva)."""
        if engine_id == SCRIPT_ENGINE:
            return self.ocr_script
        return self.ocr.get_or_fallback(engine_id)

    def active_ocr_engine(self) -> str:
        """O motor que o pipeline usa agora: "script" se o script de OCR estiver ligado; senão o do perfil."""
        return SCRIPT_ENGINE if self.ocr_script.active() else self.profile.ocr_engine

    def read_image(self, img, pre=None, channel: str = "uni"):
        """Lê UMA imagem com o motor ativo (prévia da aba OCR). Devolve OcrResult; levanta OcrError."""
        from .preprocess import preprocess as _pre
        pre = pre if pre is not None else _pre(img, self.profile.preprocess)
        eid = self.active_ocr_engine()
        if eid == SCRIPT_ENGINE:
            return self.ocr_script.recognize(pre, self.profile.alphabet, raw=img, channel=channel)
        return self.ocr.get_or_fallback(eid).recognize(pre, self.profile.alphabet)

    # ------------------------------------------------------------ configuração
    def build_config(self) -> PipelineConfig:
        p, s = self.profile, self.settings
        f = s.section("filters")
        return PipelineConfig(
            channels=p.channels(), interval=p.interval, alphabet=p.alphabet, target=p.target,
            ocr_engine=self.active_ocr_engine(), preprocess=p.preprocess, stable_ms=f["stable_ms"],
            max_wait_ms=f["max_wait_ms"], min_chars=f["min_chars"], min_alnum_ratio=f["min_alnum_ratio"],
            min_confidence=f["min_confidence"], diff_mean=f["diff_mean"], similarity=f["similarity"])

    def sync(self) -> None:
        """Empurra o perfil/configurações atuais para o pipeline."""
        self.pipeline.set_config(self.build_config())

    def apply_profile(self, profile: Profile) -> None:
        self.set_correction(False)                 # trocar de perfil sempre volta ao automático
        self.profile = profile
        self.ocr_wanted = None
        self._pick_default_engine()
        self.settings.set("capture.interval", profile.interval, save=False)
        self.sync()
        self.pipeline.refresh("full")              # troca de perfil: novas regiões/idioma/OCR, reprocessa já
        self.schedule_session_save()

    def save_session(self) -> None:
        with self._session_lock:
            if self._session_timer is not None:
                self._session_timer.cancel()
                self._session_timer = None
        try:
            self.profiles.save_last(self.profile)
            self.settings.save()
        except OSError as exc:
            log.warning("não salvou a sessão: %s", exc)

    SESSION_DEBOUNCE = 1.0      # s — 4.1 beta 2: a sessão é salva logo depois de cada mudança (não só ao fechar)

    def schedule_session_save(self) -> None:
        """Salva a sessão (região, idiomas, motor…) ~1 s depois da última mudança: queda do app, antivírus ou
        desligar o PC não fazem mais perder a região escolhida."""
        def run():
            with self._session_lock:
                self._session_timer = None
            try:
                self.profiles.save_last(self.profile)
            except Exception as exc:  # noqa: BLE001
                log.warning("não salvou a sessão: %s", exc)
        with self._session_lock:
            if self._session_timer is not None:
                self._session_timer.cancel()
            t = threading.Timer(self.SESSION_DEBOUNCE, run)
            t.daemon = True
            self._session_timer = t
            t.start()

    # -- mudanças rápidas (UI)
    def set_region(self, channel: str, bbox) -> bool:
        attr = REGION_ATTR.get(channel)
        if not attr:
            return False
        self.set_correction(False)                 # região nova = texto novo: volta ao automático
        if bbox is None:
            setattr(self.profile, attr, None)
            self.sync()
            self.schedule_session_save()
            return True
        box = normalize_bbox(bbox)
        if not box:
            return False
        setattr(self.profile, attr, list(box))
        self.sync()
        self.schedule_session_save()
        return True

    def update_profile(self, **kw) -> list[str]:
        """Atualiza campos do perfil atual com validação. Retorna os campos alterados."""
        p = self.profile
        changed = []
        for k, v in kw.items():
            if v is None and k not in ("box_geometry",):
                continue
            if k == "mode":
                new_mode = "dual" if v == "dual" else "single"
                if new_mode != p.mode:
                    self.set_correction(False)     # canal único ↔ duplo: volta ao automático (nada fica meio manual)
                p.mode = new_mode
            elif k == "alphabet":
                if v not in ALPHABETS:
                    raise ValueError("alfabeto inválido")
                p.alphabet = v
            elif k == "target":
                if v not in dict(TARGET_LANGUAGES):
                    raise ValueError("idioma inválido")
                p.target = v
            elif k == "ocr_engine":
                if v == SCRIPT_ENGINE:            # escolher "Script" = ligar o script de OCR (precisa estar aprovado)
                    try:
                        self.ocr_script.runner.check()
                    except ScriptError as exc:
                        raise ValueError(f"script de OCR indisponível: {exc.code}") from None
                    if not self.ocr_script.active():
                        self.settings.set("ocr_script.enabled", True)
                    changed.append(k)
                    continue
                if v not in ocr_mod.BACKENDS:
                    raise ValueError("motor de OCR desconhecido")
                if not self.ocr.usable(v):         # 4.1 beta 3: motor não instalado não fica selecionado
                    # mantém o motor atual se ele lê; senão o primeiro utilizável; sem nenhum instalado, aceita a escolha
                    alt = p.ocr_engine if self.ocr.usable(p.ocr_engine) else self.ocr.first_usable(v)
                    self.ocr_wanted = v if alt else None
                    v = alt or v
                else:
                    self.ocr_wanted = None
                p.ocr_engine = v
                if self.ocr_script.active():      # modos exclusivos: escolher um motor embutido desliga o script de OCR
                    self.settings.set("ocr_script.enabled", False)
            elif k == "interval":
                p.interval = max(0.2, min(5.0, float(v)))
                self.settings.set("capture.interval", p.interval, save=False)
            elif k == "font_size":
                p.font_size = max(8, min(72, int(v)))
            elif k == "font_family":
                ff = str(v or "default")
                p.font_family = ff if re.fullmatch(r"[a-z0-9_-]{1,32}", ff) else "default"
            elif k == "preprocess":
                merged = p.preprocess.to_dict()
                merged.update(v or {})
                p.preprocess = PreprocessOptions.from_dict(merged)
            elif k == "box_geometry":
                p.box_geometry = str(v or "")
            elif k == "box_open":
                p.box_open = bool(v)
            else:
                continue
            changed.append(k)
        self.sync()
        if changed:
            self.schedule_session_save()
        return changed

    def settings_changed(self, reset_ocr: bool = False, paths: Optional[list] = None) -> None:
        """Aplica configurações e, se o pipeline estiver rodando, reprocessa na hora o que mudou."""
        if reset_ocr:
            self.ocr.reset()
        self.manager.reset_backoff()
        self.sync()
        paths = paths or []
        if reset_ocr or any(p.startswith(("ocr.", "ocr_script.")) for p in paths):
            self.pipeline.refresh("full")          # motor/idiomas/GPU do OCR: recaptura e refaz o OCR
        elif any(p.startswith(("translation.", "ai.", "script.")) for p in paths):
            self.pipeline.refresh("translate")     # motores, ordem, modo somente-cache, IA: só retraduz

    # ------------------------------------------------------------ componentes (ajuda opcional para instalar itens)
    def components_usage(self) -> dict:
        p, s = self.profile, self.settings
        try:
            hint = ALPHABETS[p.alphabet].hint
        except KeyError:
            hint = "en"
        return {"ocr_engine": self.ocr_wanted or p.ocr_engine, "alphabet": p.alphabet, "src_lang": hint, "tgt": p.target,
                "translation_enabled": list(s.get("translation.enabled", []) or []),
                "ai_enabled": s.get("ai.mode", "off") != "off", "ai_provider": s.get("ai.mode", "off"),
                "gemini_key": bool(s.gemini_key()), "ollama_model": s.get("ai.ollama_model", "")}

    def _components_changed(self, comp_id: str) -> None:
        if comp_id in ("tesseract", "tessdata", "rapidocr", "easyocr", "paddleocr", "winocr", "opencv"):
            self.settings_changed(reset_ocr=True, paths=["ocr.components"])   # reconhece o que acabou de ser instalado
        elif comp_id in ("argos", "ollama", "gemini"):
            self.manager.reset_backoff()

    def components(self):
        if self._components is None:
            from .components.service import ComponentService
            from .components.store import get_store
            self._components = ComponentService(get_store(), get_setting=self.settings.get,
                                                usage=self.components_usage, on_changed=self._components_changed)
        return self._components

    def glossary_changed(self) -> None:
        self.pipeline.refresh("full")              # regras de substituição agem sobre o texto do OCR

    # ------------------------------------------------------------------ ações
    def start(self) -> bool:
        if not self.profile.channels():
            self.last_error = "no_region"
            return False
        self.manager.reset_backoff()
        self.set_correction(False)                 # Iniciar sempre volta ao automático
        self.sync()
        ok = self.pipeline.start()
        self.running = self.pipeline.running
        return ok

    def stop(self) -> None:
        self.pipeline.stop()
        self.running = False

    def toggle(self) -> bool:
        if self.pipeline.running:
            self.stop()
            return False
        return self.start()

    def translate_now(self) -> bool:
        if self.correction:                        # no modo correção só o botão "Traduzir" traduz
            self.last_error = "correction"
            return False
        if not self.profile.channels():
            self.last_error = "no_region"
            return False
        self.sync()
        self.pipeline.translate_now()
        return True

    def poll_events(self, limit: int = 60, timeout: float = 0.0) -> list[Event]:
        """Remove eventos do pipeline; grava histórico e atualiza estado.

        Com `timeout`, espera até esse tempo pelo primeiro evento (thread do hub).
        """
        events: list[Event] = []
        if timeout > 0:
            import queue as _q
            try:
                events.append(self.pipeline.events.get(timeout=timeout))
            except _q.Empty:
                return events
        events += self.pipeline.drain(limit)
        for ev in events:
            if ev.kind == "translation":
                d = ev.data
                if d.get("ok"):
                    self.last_translation = d
                    if not d.get("cached"):
                        self.net = "online" if self._is_online_engine(d.get("engine", "")) else self.net
                    try:
                        row = self.history.add(d["original"], d["translated"], channel=ev.channel,
                                               src=d.get("src", ""), tgt=d.get("tgt", ""),
                                               engine=d.get("engine", ""), from_cache=bool(d.get("cached")),
                                               profile=self.profile.name)
                        d["history"] = row
                    except Exception:
                        log.exception("falha ao gravar histórico")
                else:
                    self._net_checked = 0.0     # força nova checagem de rede
            elif ev.kind == "state":
                self.running = bool(ev.data.get("running")) and self.pipeline.running
            elif ev.kind == "error":
                self.last_error = ev.data.get("message", "")
        return events

    @staticmethod
    def _is_online_engine(eid: str) -> bool:
        return eid not in ("argos", "")

    # -------------------------------------------------------------- tradução
    def translate_script_batch(self, inputs: list[str], src: str, tgt: str,
                               channels: Optional[list[str]] = None) -> list[TranslationResult]:
        """Modo Scripts: entrega 1 ou 2 textos ao script do usuário e recebe 1 ou 2 textos. Sem cache e sem a fila
        de tradutores (nenhum serviço recebe o texto). Nunca levanta: erro vira resultado com ok=False."""
        t0 = time.perf_counter()
        try:
            r = self.script.run(inputs, src, tgt, channels)
            ms = (time.perf_counter() - t0) * 1000
            return [TranslationResult(o, engine="script", src=src, tgt=tgt, elapsed_ms=ms) for o in r.outputs]
        except ScriptError as exc:
            log.warning("script: %s", exc)
            msg = exc.user_message()
        except Exception as exc:  # noqa: BLE001
            log.exception("erro inesperado no script")
            msg = f"Script [start]: {type(exc).__name__}"
        ms = (time.perf_counter() - t0) * 1000
        return [TranslationResult("", engine="script", ok=False, error=msg, src=src, tgt=tgt, elapsed_ms=ms)
                for _ in inputs]

    def translate_pipeline_text(self, text: str, src: str, tgt: str) -> TranslationResult:
        """Glossário (protege nomes) → cache/cadeia de motores → restaura nomes. Modo Scripts: só o script."""
        if self.script.active():
            return self.translate_script_batch([(text or "").strip()], src, tgt, ["uni"])[0]
        prot, mapping = self.glossary.protect(text)
        res = self.manager.translate(prot, src, tgt)
        if res.ok:
            res.text = self.glossary.restore(res.text, mapping)
        return res

    def translate_manual(self, text: str, tgt: str, src: str = "") -> TranslationResult:
        """Tradução da janela manual (detecta o idioma de origem se `src` vazio)."""
        return self.translate_pipeline_text(text, src or detect_any(text), tgt)

    # ------------------------------------------------------------ modo correção (4.1 beta 5)
    def set_correction(self, on: bool) -> bool:
        """Liga/desliga o modo correção. Ligado: o pipeline fica em espera (não captura/lê/traduz sozinho e descarta
        traduções que estavam na fila), então o texto editado pelo usuário nunca é trocado. Desligado: volta ao automático
        exatamente como antes e, se a captura estiver rodando, relê a tela na hora. Devolve True se mudou."""
        on = bool(on)
        if on == self.correction:
            return False
        self.correction = on
        self.pipeline.hold = on
        self.pipeline._post("correction", data={"active": on})
        if not on:
            self.pipeline.refresh("full")
        return True

    def translate_correction(self, texts: dict) -> dict:
        """Traduz o texto corrigido à mão pelo MESMO caminho do pipeline: regras de substituição → junção de linhas e
        detecção do idioma → fila de tradutores / IA (com glossário e cache) ou o modo Scripts (canal A + B numa chamada
        só, mantendo o mapeamento). Cada resultado vira um evento "translation" normal (vai para a tela e o histórico)."""
        cfg = self.pipeline.config
        names = ["a", "b"] if self.profile.mode == "dual" else ["uni"]     # canal duplo: sempre A e B, nessa ordem
        texts = {k: str(v or "") for k, v in (texts or {}).items() if k in ("uni", "a", "b")}
        al = alphabet_info(cfg.alphabet)
        prepped: dict[str, tuple[str, str, str]] = {}      # canal → (texto mostrado, texto para traduzir, idioma)
        for n in names:
            raw = texts.get(n, "")
            fixed = self.glossary.apply_replacements(raw).strip() if raw.strip() else ""
            src_text = smart_join_lines(fixed, al.cjk) if (cfg.join_lines and fixed) else fixed
            src = (detect_source(src_text, cfg.alphabet) if cfg.detect_source else al.hint) if src_text else ""
            prepped[n] = (fixed, src_text, src)
        results: dict[str, TranslationResult] = {}
        if self.script.active():                            # modo Scripts: todos os canais numa chamada (A, B)
            src = next((prepped[n][2] for n in names if prepped[n][2]), "")
            out = self.translate_script_batch([prepped[n][1] for n in names], src, cfg.target, names)
            results = dict(zip(names, out))
        else:
            for n in names:
                if prepped[n][1]:
                    results[n] = self.translate_pipeline_text(prepped[n][1], prepped[n][2], cfg.target)
        reply = {}
        for n in names:
            fixed, src_text, src = prepped[n]
            res = results.get(n)
            if not src_text or res is None:
                reply[n] = {"ok": True, "original": fixed, "translated": "", "skipped": True}
                continue
            data = {"original": fixed, "translated": res.text if res.ok else "", "ok": bool(res.ok),
                    "error": "" if res.ok else (res.error or "falha na tradução"), "engine": res.engine,
                    "cached": bool(getattr(res, "cached", False)) if res.ok else False,
                    "src": (res.src or src) if res.ok else src, "tgt": cfg.target, "ms": res.elapsed_ms, "manual": True}
            self.pipeline._post("translation", n, data)
            reply[n] = {k: data[k] for k in ("ok", "original", "translated", "error", "engine")}
        return reply

    # ------------------------------------------------------------ diagnóstico
    def ocr_self_test(self, engine_id: str, alphabet_key: str = "abc(EN)") -> tuple[bool, str]:
        """Lê uma imagem de exemplo gerada com PIL (usar em thread)."""
        from PIL import Image, ImageDraw, ImageFont
        try:
            backend = self.ocr.get(engine_id)
            if not backend.supports(alphabet_key):
                return False, "motor não suporta esse alfabeto"
            font = None
            for name in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial.ttf"):
                try:
                    font = ImageFont.truetype(name, 38)
                    break
                except OSError:
                    continue
            font = font or ImageFont.load_default()
            img = Image.new("RGB", (460, 78), (250, 250, 250))
            ImageDraw.Draw(img).text((12, 14), "Hello World 123", font=font, fill=(10, 10, 10))
            from .preprocess import preprocess
            t0 = time.perf_counter()
            res = backend.recognize(preprocess(img, self.profile.preprocess), alphabet_key)
            ms = (time.perf_counter() - t0) * 1000
            ok = "hello" in res.text.lower()
            return ok, f"'{res.text.strip()}'  ({ms:.0f} ms, conf {res.confidence if res.confidence is not None else '-'})"
        except Exception as exc:
            return False, str(exc)

    def check_network(self, force: bool = False) -> str:
        """online | offline | cache. Checa por socket (barato) no máximo a cada 20 s."""
        if self.settings.get("translation.cache_only", False):
            self.net = "cache"
            return self.net
        now = time.monotonic()
        if not force and now - self._net_checked < 20.0 and self.net in ("online", "offline"):
            return self.net
        self._net_checked = now
        for host in (("1.1.1.1", 443), ("8.8.8.8", 53)):
            try:
                with socket.create_connection(host, timeout=1.5):
                    self.net = "online"
                    return self.net
            except OSError:
                continue
        self.net = "offline"
        return self.net

    # ---------------------------------------------------------------- estado
    def metrics(self) -> dict:
        st = self.pipeline.last_stats or {}
        stats = dict(self.manager.stats)
        return {
            "running": bool(self.pipeline.running),
            "busy": bool(self.pipeline.busy()),
            "fps": round(float(st.get("fps", 0.0)), 2),
            "ocr_ms": round(float(st.get("ocr_ms", 0.0)), 1),
            "cycle_ms": round(float(st.get("cycle_ms", 0.0)), 1),
            "latency_ms": round(float(self.manager.last_latency_ms), 1),
            "hit_rate": round(self.manager.hit_rate, 3),
            "cache_count": self.cache.count(),
            "stats": stats,
            "ocr_engine": self.active_ocr_engine(),
            "net": self.net,
            "engines": self.manager.engine_status(),
            "uptime": round(time.time() - self._started),
        }

    def translation_engines(self) -> list[dict]:
        """Todos os motores comuns com metadados (tipo, limites, privacidade, campos), disponibilidade,
        ordem, estado de espera e o último erro. Nada de rede aqui."""
        from .translate.providers import BY_ID
        tr = self.settings.section("translation")
        facts = engine_factories(self.settings)
        order = [e for e in tr["order"] if e in facts] + [e for e in facts if e not in tr["order"]]
        status = self.manager.engine_status()
        probes = self.manager.probe_status()
        out = []
        for eid in order:
            try:
                eng = facts[eid]()
                ok, why = eng.available()
                name, online = eng.name, eng.online
            except Exception as exc:
                ok, why, name, online = False, str(exc), eid, True
            stt = status.get(eid, {})
            prov = BY_ID.get(eid)
            meta = prov.public() if prov else {}
            if prov:
                name = prov.name
                meta["key_state"] = {f"translation.{f.key}": self.settings.secret_state(f"translation.{f.key}")
                                     for f in prov.fields if f.kind in ("secret", "email")}
            out.append({"id": eid, "name": name, "online": bool(online), "available": bool(ok), "detail": why,
                        "enabled": eid in tr["enabled"], "cooldown": round(stt.get("cooldown", 0.0)),
                        "error": stt.get("error", ""), "code": stt.get("code", ""),
                        "last_ok": stt.get("last_ok", 0.0), "probe": probes.get(eid), "meta": meta})
        return out

    def test_engine(self, eid: str, text: str, src: str, tgt: str) -> dict:
        """Testa um motor (mesmo desligado) com as configurações salvas. Só esse serviço recebe o texto."""
        facts = engine_factories(self.settings)
        if eid not in facts:
            return {"engine": eid, "ok": False, "code": "config", "message": "motor desconhecido", "text": "", "ms": 0}
        eng = facts[eid]()
        if eid == "libre":   # o servidor responde? (GET /languages não gasta cota) — mensagem clara antes de traduzir
            from .translate.base import TranslationError
            try:
                ok, _ = eng.available()
                if ok:
                    eng.languages()
            except TranslationError as exc:
                self.manager._fail(eid, exc)
                return {"engine": eid, "ok": False, "code": exc.code, "message": str(exc), "text": "", "ms": 0}
        res = self.manager.test_engine(eng, text, src, tgt)
        if eid == "mozhi" and res.get("ok"):
            res["instance"] = getattr(eng, "last_instance", "")
        return res

    # ------------------------------------------------------------ verificação automática ao abrir
    AUTOCHECK_TIMEOUT = 6.0        # por serviço (segundos)
    AUTOCHECK_TOTAL = 20.0         # teto da verificação inteira

    def autocheck_skip_reason(self) -> str:
        if os.environ.get("EGT_NO_AUTOCHECK") == "1":
            return "disabled_env"
        if not self.settings.get("translation.autocheck", True):
            return "disabled"
        if self.script.active():
            return "script"
        if self.settings.get("translation.cache_only", False):
            return "cache_only"
        return ""

    def run_autocheck(self, on_update: Optional[Callable[[dict], None]] = None, force: bool = False) -> dict:
        """Testa em paralelo (texto de exemplo fixo, tempo curto) cada tradutor que PODE funcionar — os grátis, os com
        chave salva, o LibreTranslate com servidor e o Argos instalado — e LIGA os que traduzirem. Os desligados que
        falharem continuam desligados; os ligados que falharem ficam em espera (a fila pula). Nunca levanta."""
        notify = on_update or (lambda st: None)
        if not self._ac_lock.acquire(blocking=False):
            return dict(self.autocheck_state)
        try:
            why = "" if force and os.environ.get("EGT_NO_AUTOCHECK") != "1" else self.autocheck_skip_reason()
            if why:
                self.autocheck_state = {"state": "skipped", "reason": why, "done": 0, "total": 0, "passed": [],
                                        "failed": [], "activated": [], "running": []}
                notify(dict(self.autocheck_state))
                return dict(self.autocheck_state)
            facts = engine_factories(self.settings, timeout=self.AUTOCHECK_TIMEOUT)
            skip = set(self.settings.get("translation.user_disabled") or [])   # nem testa (não gasta cota paga)
            cands = []
            for eid, fac in facts.items():
                if eid in skip:
                    continue
                try:
                    eng = fac()
                    if eng.available()[0]:
                        cands.append((eid, eng))
                except Exception:  # noqa: BLE001
                    continue
            tgt = self.profile.target or "pt"
            text, src = ("Olá, aventureiro! O portão está fechado.", "pt") if tgt.startswith("en") \
                else ("Hello, adventurer! The gate is closed.", "en")
            st = {"state": "running", "done": 0, "total": len(cands), "passed": [], "failed": [], "activated": [],
                  "running": [e for e, _ in cands], "started": time.time()}
            self.autocheck_state = st
            notify(dict(st))
            lock = threading.Lock()

            def one(eid, eng):
                try:
                    r = self.manager.test_engine(eng, text, src, tgt)
                except Exception:  # noqa: BLE001
                    r = {"ok": False, "code": "http"}
                self.manager.record_probe(eid, r, "auto")
                with lock:
                    (st["passed"] if r.get("ok") else st["failed"]).append(eid)
                    st["done"] += 1
                    if eid in st["running"]:
                        st["running"].remove(eid)
                notify(dict(st))
                return r

            ex = ThreadPoolExecutor(max_workers=8, thread_name_prefix="egt-autocheck")
            futs = [ex.submit(one, eid, eng) for eid, eng in cands]
            wait(futs, timeout=self.AUTOCHECK_TOTAL)
            ex.shutdown(wait=False, cancel_futures=True)
            with lock:
                passed = list(st["passed"])
            tr = self.settings.section("translation")
            enabled = list(tr.get("enabled", []))
            user_off = set(tr.get("user_disabled") or [])      # desligado pelo usuário: nunca religa sozinho
            new = [e for e in passed if e not in enabled and e not in user_off]
            if new:
                order = [e for e in tr.get("order", []) if e in facts] + [e for e in facts if e not in tr.get("order", [])]
                en = set(enabled) | set(new)
                self.settings.set("translation.enabled", [e for e in order if e in en] +
                                  [e for e in enabled if e not in order])
            st.update(state="done", activated=new, finished=time.time())
            log.info("verificação dos tradutores: ok=%s falharam=%s ligados agora=%s", passed, st["failed"], new)
            notify(dict(st))
            return dict(st)
        except Exception:  # noqa: BLE001
            log.exception("falha na verificação automática dos tradutores")
            self.autocheck_state = {**self.autocheck_state, "state": "error"}
            notify(dict(self.autocheck_state))
            return dict(self.autocheck_state)
        finally:
            self._ac_lock.release()

    def profile_dict(self) -> dict:
        d = self.profile.to_dict()
        d["channels"] = {k: list(v) for k, v in self.profile.channels().items()}
        return d

    def snapshot(self) -> dict:
        from . import APP_AUTHOR, APP_NAME, __version__
        from .config import public_view
        return {
            "app": {"name": APP_NAME, "version": __version__, "author": APP_AUTHOR},
            "profile": self.profile_dict(),
            "profiles": self.profiles.list(),
            "settings": public_view(self.settings),
            "running": bool(self.pipeline.running),
            "correction": bool(self.correction),
            "ocr": self.ocr_status(),
            "alphabets": [{"key": a.key, "title": a.title, "tesseract": a.tesseract, "cjk": a.cjk}
                          for a in ALPHABETS.values()],
            "languages": [{"code": c, "name": n} for c, n in TARGET_LANGUAGES],
            "monitors": list_monitors(),
            "engines": self.translation_engines(),
            "autocheck": dict(self.autocheck_state),
            "script": self.script.info(),
            "ocr_script": self.ocr_script.info(),
            "metrics": self.metrics(),
            "notices": safeio.notices(),       # 4.1 beta 2: arquivos recuperados na abertura (a UI avisa uma vez)
        }

    def shutdown(self) -> None:
        try:
            self.pipeline.stop(wait=True)
            self.save_session()
            self.grabber.close()
            self.db.close()
        except Exception:
            log.exception("erro ao encerrar")
