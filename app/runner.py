"""Executor de testes com Playwright.

Regra: passo falhou -> o teste para (screenshot + motivo). Por padrão os demais
testes do projeto continuam; com `stop_on_first_failure` a execução inteira para.
O progresso é emitido por callback `on_event(dict)`.
"""

import json
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from . import storage
from .models import Project, Step

EventCb = Callable[[dict], None]


class StepError(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _render(text: Optional[str], variables: dict[str, str]) -> Optional[str]:
    """Substitui {{nome}} pelas variáveis."""
    if text is None:
        return None

    def repl(m: re.Match) -> str:
        key = m.group(1).strip()
        if key not in variables:
            raise StepError(f"Variável não definida: {{{{{key}}}}}")
        return variables[key]

    return re.sub(r"\{\{\s*([^}]+?)\s*\}\}", repl, text)


def _sleep(seconds: float, stop: threading.Event) -> None:
    """Espera em fatias curtas para o botão Parar responder rápido."""
    end = time.monotonic() + seconds
    while not stop.is_set():
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.2, left))


def _require(step: Step, field: str) -> str:
    val = getattr(step, field)
    if val is None or val == "":
        raise StepError(f"O passo '{step.type}' exige o campo '{field}'.")
    return val


def _run_js(page, code: str, expect: Optional[str], timeout_ms: int) -> None:
    """Executa JavaScript no contexto da página (acessa funções/variáveis globais do sistema testado).

    O código vira o corpo de uma função assíncrona: aceita `await` e `return`. Exceção => passo falha.
    """
    script = (
        "() => Promise.race(["
        "(async () => {\n" + code + "\n})(),"
        "new Promise((_, rej) => setTimeout(() => rej(new Error('run_js excedeu o timeout de "
        + str(timeout_ms) + " ms')), " + str(timeout_ms) + "))])"
    )
    try:
        result = page.evaluate(script)
    except PlaywrightError as exc:
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else repr(exc)
        raise StepError(f"Erro no JavaScript: {first}") from None
    if expect is not None:
        got = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        if got != expect:
            raise StepError(f"Retorno do JavaScript {got[:120]!r} diferente do esperado {expect!r}.")


def _dialogs_field(dlg: dict, mark: int) -> dict:
    """Diálogos (alert/confirm/prompt) que apareceram durante o passo, para o histórico."""
    new = [{"type": d["type"], "message": d["message"][:300]} for d in dlg["list"][mark:]]
    return {"dialogs": new} if new else {}


def _exec_step(page, context, step: Step, vars_: dict[str, str], ctx: dict) -> None:
    timeout = step.timeout_ms or ctx["timeout"]
    sel = _render(step.selector, vars_)
    val = _render(step.value, vars_)
    t = step.type

    if t == "goto":
        url = _render(step.url or step.value, vars_)
        if not url:
            raise StepError("O passo 'goto' exige 'url'.")
        page.goto(url, timeout=timeout, wait_until="load")
    elif t == "wait_for":
        _require(step, "selector")
        page.wait_for_selector(sel, state="visible", timeout=timeout)
    elif t == "fill":
        _require(step, "selector")
        page.fill(sel, val or "", timeout=timeout)
    elif t == "select":
        _require(step, "selector")
        _require(step, "value")
        try:
            page.select_option(sel, label=val, timeout=timeout)
        except PlaywrightError:
            page.select_option(sel, value=val, timeout=timeout)
    elif t == "click":
        _require(step, "selector")
        page.click(sel, timeout=timeout)
    elif t == "check":
        _require(step, "selector")
        page.check(sel, timeout=timeout)
    elif t == "press":
        _require(step, "value")
        if sel:
            page.press(sel, val, timeout=timeout)
        else:
            page.keyboard.press(val)
    elif t == "assert_visible":
        _require(step, "selector")
        page.wait_for_selector(sel, state="visible", timeout=timeout)
    elif t == "assert_text":
        _require(step, "selector")
        _require(step, "value")
        page.wait_for_selector(sel, state="visible", timeout=timeout)
        deadline = time.monotonic() + timeout / 1000
        text = ""
        while True:
            text = page.inner_text(sel)
            if val in text:
                break
            if time.monotonic() > deadline:
                raise StepError(f"Texto esperado {val!r} não encontrado em {sel!r} (atual: {text[:120]!r}).")
            time.sleep(0.1)
    elif t == "assert_url":
        _require(step, "value")
        deadline = time.monotonic() + timeout / 1000
        while val not in page.url:
            if time.monotonic() > deadline:
                raise StepError(f"URL esperada contendo {val!r}, atual: {page.url!r}.")
            time.sleep(0.1)
    elif t == "screenshot":
        path = ctx["shot_path"](ctx["tag"])
        page.screenshot(path=str(path), type="jpeg", quality=ctx["quality"], full_page=True)
        ctx["last_shot"] = path.name
    elif t == "wait":
        if step.wait_s is None or step.wait_s <= 0:
            raise StepError("O passo 'wait' exige 'wait_s' maior que 0.")
        _sleep(step.wait_s, ctx["stop"])
    elif t == "save_session":
        context.storage_state(path=str(storage.session_path(ctx["slug"])))
    elif t == "on_dialog":
        mode = (val or "accept").strip().lower()
        if mode in ("accept", "aceitar", "ok"):
            ctx["dialog"]["action"] = "accept"
        elif mode in ("dismiss", "recusar", "cancelar"):
            ctx["dialog"]["action"] = "dismiss"
        else:
            raise StepError("O passo 'on_dialog' aceita 'accept' (aceitar) ou 'dismiss' (recusar).")
        ctx["dialog"]["text"] = _render(step.expect, vars_)
    elif t == "assert_dialog":
        _require(step, "value")
        deadline = time.monotonic() + timeout / 1000
        while True:
            for d in ctx["dialog"]["list"]:
                if not d["consumed"] and val in d["message"]:
                    d["consumed"] = True
                    return
            if time.monotonic() > deadline:
                seen = [d["message"][:80] for d in ctx["dialog"]["list"]]
                raise StepError(f"Nenhum alert/confirm/prompt contendo {val!r} (apareceram: {seen})."
                                if seen else f"Nenhum alert/confirm/prompt apareceu (esperado: {val!r}).")
            page.wait_for_timeout(100)  # processa os eventos de diálogo
    elif t == "run_js":
        _require(step, "value")
        _run_js(page, val, _render(step.expect, vars_), timeout)
    else:  # pragma: no cover - o Literal já valida
        raise StepError(f"Tipo de passo desconhecido: {t}")


def run_project(
    slug: str,
    project: Project,
    on_event: Optional[EventCb] = None,
    stop_event: Optional[threading.Event] = None,
    save_history: bool = True,
    source: str = "manual",
) -> dict:
    """Executa o projeto e devolve o registro da execução (também gravado no histórico)."""
    emit = on_event or (lambda e: None)
    stop_event = stop_event or threading.Event()

    variables = project.resolved_variables()
    plain = {k: v.value for k, v in variables.items()}
    plain.setdefault("start_url", project.start_url)
    secrets = [v.value for v in variables.values() if v.secret and v.value]

    def mask(msg: str) -> str:
        for s in secrets:
            msg = msg.replace(s, "***")
        return msg

    run_id = uuid.uuid4().hex[:12]
    started = time.monotonic()
    started_at = _now()
    total = project.total_steps()
    shots = storage.screenshots_dir(slug)
    done = ok = failed = skipped = 0
    tests_out: list[dict] = []
    status = "success"
    aborted = False

    def shot_path(tag: str):
        shots.mkdir(parents=True, exist_ok=True)
        return shots / f"{run_id}-{tag}-{int(time.time() * 1000)}.jpg"

    emit({"event": "run_start", "run_id": run_id, "slug": slug, "total_steps": total,
          "total_tests": len(project.tests), "source": source})

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=project.headless)
            context = page = None
            prev_status = None
            dlg = {"list": [], "action": "accept", "text": None}

            def on_dialog(d):  # alert/confirm/prompt: registra e responde (sem isso o Playwright os fecha em silêncio)
                dlg["list"].append({"type": d.type, "message": d.message, "consumed": False})
                try:
                    if dlg["action"] == "dismiss":
                        d.dismiss()
                    elif d.type == "prompt" and dlg["text"] is not None:
                        d.accept(dlg["text"])
                    else:
                        d.accept()
                except PlaywrightError:
                    pass
            try:
                for ti, test in enumerate(project.tests):
                    if aborted or stop_event.is_set():
                        break
                    cont = test.continue_page and ti > 0
                    if cont and prev_status != "success":
                        # página anterior em estado incerto: não continua
                        err = "Teste anterior não terminou com sucesso; não há página para continuar."
                        n = len(test.steps)
                        emit({"event": "test_start", "test_index": ti, "name": test.name, "steps": n})
                        tests_out.append({"name": test.name, "status": "failed", "steps_total": n,
                                          "steps_ok": 0, "steps": [],
                                          "failed_step": {"index": -1, "type": "continue_page",
                                                          "name": "continuar página", "error": err,
                                                          "screenshot": None}})
                        skipped += n
                        done += n
                        emit({"event": "step_fail", "test_index": ti, "step_index": -1,
                              "type": "continue_page", "name": "continuar página", "error": err,
                              "screenshot": None, "skipped": n, "done": done, "total": total})
                        emit({"event": "test_end", "test_index": ti, "name": test.name,
                              "status": "failed"})
                        status = "failed"
                        prev_status = "failed"
                        if project.stop_on_first_failure:
                            aborted = True
                        continue
                    if not cont or context is None:
                        if context is not None:
                            context.close()
                        ctx_kwargs = {}
                        sess = storage.session_path(slug)
                        if test.reuse_session and sess.exists():
                            ctx_kwargs["storage_state"] = str(sess)
                        context = browser.new_context(**ctx_kwargs)
                        page = context.new_page()
                        page.on("dialog", on_dialog)
                    ctx = {"timeout": project.default_timeout_ms, "slug": slug, "shot_path": shot_path,
                           "quality": project.screenshot_quality, "stop": stop_event,
                           "tag": "", "last_shot": None, "dialog": dlg}
                    dlg.update(list=[], action="accept", text=None)

                    t_rec = {"name": test.name, "status": "success", "steps_total": len(test.steps),
                             "steps_ok": 0, "failed_step": None, "steps": []}
                    emit({"event": "test_start", "test_index": ti, "name": test.name,
                          "steps": len(test.steps)})

                    for si, step in enumerate(test.steps):
                        if stop_event.is_set():
                            t_rec["status"] = "stopped"
                            status = "stopped"
                            aborted = True
                            skipped += len(test.steps) - si
                            break
                        label = step.name or step.type
                        emit({"event": "step_start", "test_index": ti, "step_index": si,
                              "type": step.type, "name": label, "done": done, "total": total})
                        t0 = time.monotonic()
                        ctx["tag"] = f"s{ti}-{si}"
                        ctx["last_shot"] = None
                        dmark = len(dlg["list"])
                        try:
                            _exec_step(page, context, step, plain, ctx)
                        except (StepError, PlaywrightError) as exc:
                            error = mask(str(exc).strip().splitlines()[0] if str(exc).strip() else repr(exc))
                            shot = None
                            try:
                                p = shot_path("fail")
                                page.screenshot(path=str(p), type="jpeg", quality=project.screenshot_quality,
                                                full_page=True)
                                shot = p.name
                            except Exception:
                                pass
                            t_rec["steps"].append({"index": si, "type": step.type, "label": label,
                                                   "status": "fail", "screenshot": shot, "error": error,
                                                   "duration_ms": int((time.monotonic() - t0) * 1000),
                                                   **_dialogs_field(dlg, dmark)})
                            failed += 1
                            done += 1
                            t_rec["status"] = "failed"
                            t_rec["failed_step"] = {"index": si, "type": step.type, "name": label,
                                                    "error": error, "screenshot": shot}
                            remaining = len(test.steps) - si - 1
                            skipped += remaining
                            done += remaining  # pulados contam no progresso
                            emit({"event": "step_fail", "test_index": ti, "step_index": si,
                                  "type": step.type, "name": label, "error": error,
                                  "screenshot": shot, "skipped": remaining,
                                  "done": done, "total": total})
                            status = "failed"
                            if project.stop_on_first_failure:
                                aborted = True
                            break
                        duration_ms = int((time.monotonic() - t0) * 1000)
                        # espera opcional depois do passo (o `wait` já é a própria espera)
                        delay = step.wait_s if step.wait_s is not None else project.step_delay_s
                        if step.type != "wait" and delay > 0:
                            _sleep(delay, stop_event)
                        shot = ctx["last_shot"]  # screenshot manual já tirado
                        capture = step.screenshot if step.screenshot is not None else project.screenshot_every_step
                        if shot is None and capture:
                            try:
                                p = shot_path(ctx["tag"])
                                page.screenshot(path=str(p), type="jpeg", quality=project.screenshot_quality)
                                shot = p.name
                            except Exception:
                                pass
                        t_rec["steps"].append({"index": si, "type": step.type, "label": label,
                                               "status": "ok", "screenshot": shot, "duration_ms": duration_ms,
                                               **_dialogs_field(dlg, dmark)})
                        ok += 1
                        done += 1
                        t_rec["steps_ok"] += 1
                        emit({"event": "step_ok", "test_index": ti, "step_index": si,
                              "type": step.type, "name": label, "duration_ms": duration_ms,
                              "done": done, "total": total, **_dialogs_field(dlg, dmark)})

                    prev_status = t_rec["status"]
                    tests_out.append(t_rec)
                    emit({"event": "test_end", "test_index": ti, "name": test.name,
                          "status": t_rec["status"]})
            finally:
                try:
                    if context is not None:
                        context.close()
                finally:
                    browser.close()
    except Exception as exc:  # falha de infraestrutura (ex.: Chromium não instalado)
        status = "error"
        tests_out.append({"name": "(infraestrutura)", "status": "error", "steps_total": 0,
                          "steps_ok": 0,
                          "failed_step": {"index": -1, "type": "launch",
                                          "name": "iniciar navegador",
                                          "error": mask(str(exc).strip().splitlines()[0] if str(exc).strip() else repr(exc)),
                                          "screenshot": None}})

    if stop_event.is_set() and status == "success":
        status = "stopped"

    run = {
        "id": run_id,
        "started_at": started_at,
        "finished_at": _now(),
        "duration_s": round(time.monotonic() - started, 2),
        "status": status,
        "source": source,
        "totals": {"steps_total": total, "steps_ok": ok, "steps_failed": failed,
                   "steps_skipped": skipped, "tests_total": len(project.tests),
                   "tests_ok": sum(1 for t in tests_out if t["status"] == "success")},
        "tests": tests_out,
    }
    run["screenshots"] = sum(1 for t in tests_out for s in t.get("steps", []) if s.get("screenshot"))
    if save_history:
        storage.append_run(slug, run, limit=project.keep_runs,
                           keep_shots=project.keep_screenshots_runs)
    emit({"event": "run_end", "run": run})
    return run
