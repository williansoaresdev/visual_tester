"""Notificações por webhook (Slack e Teams)."""

from typing import Optional

import httpx

from .models import Webhook

COLORS = {"success": "#2eb67d", "failed": "#e01e5a", "error": "#e01e5a", "stopped": "#8d97b3"}
EMOJI = {"success": "✅", "failed": "❌", "error": "⚠️", "stopped": "⏹️"}
LABEL = {"success": "Sucesso", "failed": "Falhou", "error": "Erro", "stopped": "Interrompido"}


def fmt_duration(s: float) -> str:
    if s < 60:
        return f"{s:.1f}s"
    m = int(s // 60)
    return f"{m}m {round(s - m * 60):02d}s"


def should_notify(webhook: Optional[Webhook], status: str) -> bool:
    if not webhook or not webhook.url.strip():
        return False
    if status == "success":
        return "success" in webhook.notify_on
    if status in ("failed", "error"):
        return "failure" in webhook.notify_on
    return False  # execuções interrompidas pelo usuário não notificam


def _summary(project_name: str, run: dict) -> dict:
    t = run.get("totals", {})
    failure = None
    for test in run.get("tests", []):
        f = test.get("failed_step")
        if f:
            failure = f"{test['name']} › passo {f['index'] + 1} ({f['type']}): {f['error']}" \
                if f["index"] >= 0 else f"{f['error']}"
            break
    return {
        "name": project_name,
        "status": run.get("status", "error"),
        "duration": fmt_duration(run.get("duration_s", 0)),
        "steps": f"{t.get('steps_ok', 0)}/{t.get('steps_total', 0)}",
        "tests": f"{t.get('tests_ok', 0)}/{t.get('tests_total', 0)}",
        "started": run.get("started_at", ""),
        "failure": failure,
    }


def _slack_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_slack(project_name: str, run: dict) -> dict:
    s = _summary(project_name, run)
    title = f"{EMOJI[s['status']]} {s['name']} — {LABEL[s['status']]}"
    lines = [f"*{_slack_escape(title)}*",
             f"⏱ Tempo total: *{s['duration']}*  ·  Passos: *{s['steps']}*  ·  Testes: *{s['tests']}*"]
    if s["failure"]:
        lines.append(f"Falha: `{_slack_escape(s['failure'])}`")
    # Sem "text" no nível raiz: ele apareceria como uma linha extra acima do anexo (título duplicado).
    # O `fallback` do anexo é o que aparece em notificações push e clientes sem suporte a anexos.
    return {
        "attachments": [{"fallback": title, "color": COLORS[s["status"]], "mrkdwn_in": ["text"],
                         "text": "\n".join(lines)}],
    }


def build_teams(project_name: str, run: dict) -> dict:
    """Mensagem com Adaptive Card (formato do webhook 'Workflows' do Teams)."""
    s = _summary(project_name, run)
    color = {"success": "Good", "failed": "Attention", "error": "Attention"}.get(s["status"], "Default")
    body = [
        {"type": "TextBlock", "size": "Large", "weight": "Bolder", "color": color, "wrap": True,
         "text": f"{EMOJI[s['status']]} {s['name']} — {LABEL[s['status']]}"},
        {"type": "FactSet", "facts": [
            {"title": "Tempo total", "value": s["duration"]},
            {"title": "Passos", "value": s["steps"]},
            {"title": "Testes", "value": s["tests"]},
            {"title": "Início (UTC)", "value": s["started"]},
        ]},
    ]
    if s["failure"]:
        body.append({"type": "TextBlock", "wrap": True, "color": "Attention", "text": f"Falha: {s['failure']}"})
    return {
        "type": "message",
        "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "contentUrl": None,
            "content": {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                        "type": "AdaptiveCard", "version": "1.4", "body": body},
        }],
    }


def build_payload(webhook_type: str, project_name: str, run: dict) -> dict:
    return build_slack(project_name, run) if webhook_type == "slack" else build_teams(project_name, run)


def send(webhook_type: str, url: str, payload: dict, timeout: float = 10.0) -> dict:
    """Envia o payload. Nunca levanta: devolve {"ok": bool, "status"?: int, "error"?: str}."""
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        return {"ok": False, "error": "URL do webhook deve começar com http:// ou https://"}
    last_error = "falha desconhecida"
    for attempt in range(2):  # 1 nova tentativa em falha de rede / 5xx
        try:
            resp = httpx.post(url, json=payload, timeout=timeout)
            if resp.status_code < 300:
                return {"ok": True, "status": resp.status_code}
            last_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
            if resp.status_code < 500:
                break
        except httpx.HTTPError as exc:
            last_error = f"{type(exc).__name__}: {str(exc).replace(url, '<webhook>')}"
    return {"ok": False, "error": last_error}


def notify_run(webhook: Optional[Webhook], project_name: str, run: dict) -> Optional[dict]:
    """Notifica se a configuração pedir. Devolve o resultado do envio ou None se não enviou."""
    status = run.get("status", "error")
    if not should_notify(webhook, status):
        return None
    return send(webhook.type, webhook.url, build_payload(webhook.type, project_name, run))


def sample_run() -> dict:
    """Execução fictícia para o botão 'testar webhook'."""
    return {"status": "success", "duration_s": 12.3, "started_at": "teste",
            "totals": {"steps_ok": 8, "steps_total": 8, "tests_ok": 1, "tests_total": 1}, "tests": []}
