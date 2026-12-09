# Plano de ação — Visual Tester

Ambiente local (Windows) de testes de aplicações web, com dashboard em tempo real.
Comando de entrada: `python visual-tester.py`.

## Decisões fechadas

| Tema | Decisão |
|---|---|
| Motor | Playwright (Python), Chromium |
| Navegador | Configurável por projeto (`headless: true/false`), padrão visível |
| Login | Suportado: passos de login + reutilização de sessão salva |
| Execução | Somente manual (agendamento fica para o futuro) |
| Servidor | FastAPI + Uvicorn, progresso ao vivo via SSE |
| Frontend | HTML/CSS/JS puro (sem build), tema escuro moderno |
| Dados | `projects/<slug>.json` (config) + `projects/<slug>.history.json` (histórico) |
| Segredos | Webhooks, senhas e sessões só em arquivos locais, ignorados pelo git |
| Launcher | `run.bat` (duplo clique): cria venv, instala deps, sobe o app |

## Estrutura de pastas prevista

```
visual_tester/
├─ visual-tester.py        # entrada: sobe servidor e abre o navegador
├─ run.bat                 # launcher Windows
├─ requirements.txt
├─ app/
│  ├─ server.py            # FastAPI: API + SSE + estáticos
│  ├─ storage.py           # leitura/escrita atômica dos JSON
│  ├─ runner.py            # executor Playwright (passos, progresso, parada)
│  ├─ notifier.py          # Slack / Teams
│  └─ models.py            # validação (pydantic)
├─ web/                    # dashboard (index.html, app.js, style.css)
├─ examples/               # projeto de exemplo SEM segredos (versionado)
└─ projects/               # JSON reais, sessões e screenshots (NÃO versionado)
```

## Modelo do projeto (`projects/<slug>.json`)

```json
{
  "name": "Meu Site",
  "start_url": "https://exemplo.com",
  "headless": false,
  "default_timeout_ms": 10000,
  "webhook": { "type": "slack|teams", "url": "...", "notify_on": ["success", "failure"] },
  "variables": { "usuario": "x", "senha": { "value": "y", "secret": true } },
  "tests": [
    {
      "name": "Login e dashboard",
      "reuse_session": true,
      "steps": [
        { "type": "goto", "url": "{{start_url}}" },
        { "type": "wait_for", "selector": "#login-form" },
        { "type": "fill", "selector": "#user", "value": "{{usuario}}" },
        { "type": "fill", "selector": "#pass", "value": "{{senha}}" },
        { "type": "click", "selector": "button[type=submit]" },
        { "type": "assert_visible", "selector": ".dashboard" }
      ]
    }
  ]
}
```

Tipos de passo (v1): `goto`, `wait_for`, `fill`, `select`, `click`, `check`,
`press`, `assert_visible`, `assert_text`, `assert_url`, `screenshot`, `save_session`.
Seletores: CSS, `text=`, `data-testid`. Variáveis `{{nome}}` substituídas na execução.

Regra de execução: passo falhou → o teste para, tira screenshot, registra passo e motivo.
Cada teste do projeto roda em sequência; a falha de um teste não impede os demais
(configurável: `stop_on_first_failure`).

## Histórico (`projects/<slug>.history.json`)

Lista de execuções: id, início, fim, duração, status, totais (passos ok/falhos),
teste e passo que falharam, mensagem de erro, caminho do screenshot.
Escrita atômica (arquivo temporário + rename) e limite configurável de execuções guardadas.

## Dashboard

- **Projetos:** cards com nome, URL, último resultado, taxa de sucesso e botão ▶ Executar.
- **Criar/editar projeto:** formulário + editor de passos (adicionar, reordenar, remover),
  campo de webhook, botão "testar webhook", alternar headless.
- **Execução ao vivo:** barra de progresso `10% · 12/120`, passo atual, lista de passos com
  ✔/✖, cronômetro, botão Parar. Atualiza via SSE.
- **Histórico:** tabela de execuções por projeto, detalhe da falha com screenshot.

## Webhooks

Slack (incoming webhook) e Teams (webhook/Workflows). Mensagem ao final: projeto, status,
tempo total, passos ok/total e, em caso de falha, qual teste/passo e o erro.

## Fase 7 — Espera e screenshot por passo (decisões)

- **Espera:** `step_delay_s` no projeto (padrão **0**), sobrescrito por `wait_s` em cada passo; passo avulso `wait`.
  A espera é fatiada para o botão Parar responder na hora.
- **Screenshot por passo:** `screenshot_every_step` no projeto (padrão **desligado**), sobrescrito por `screenshot: true/false`
  em cada passo. Tirado depois da espera, em **JPEG** (qualidade `screenshot_quality`, padrão 50, só a área visível).
  Screenshots de falha e do passo `screenshot` são de página inteira, também em JPEG.
- **Retenção:** `keep_screenshots_runs` (padrão **20**): só as últimas N execuções mantêm as imagens dos passos;
  as de falha ficam enquanto a execução estiver no histórico (`keep_runs`, padrão 50).
- **Histórico:** cada execução guarda a lista de passos (status, duração, screenshot) e ganha o botão
  **▶ Apresentação**: visualizador sequencial com avançar/voltar (botões e setas), legenda, miniaturas e autoplay.

## Fase 8 — Agendamento (decisões)

- **Agendador embutido no app** (APScheduler 3.x, fuso horário local): roda enquanto o `run.bat` estiver aberto.
  Sem Agendador de Tarefas do Windows e **sem recuperar horários perdidos** (app fechado/PC dormindo = ignorado).
- **Configuração** no JSON do projeto (`schedule`): `enabled`, `mode` = `interval` (a cada N min, contado a partir da
  abertura do app) | `daily` (horários HH:MM + dias da semana) | `cron` (5 campos). Prévia das próximas execuções no editor.
- **Fila única:** uma execução por vez no app todo (manual ou agendada); as demais ficam "na fila".
- **Sobreposição:** se o projeto ainda estiver rodando/na fila no horário, a nova é **pulada** e registrada no histórico.
- **Uma instância só:** trava em `projects/.lock`; abrir o app de novo avisa onde a outra instância está.
- **Painel ao vivo:** canal SSE global (`/api/events`) avisa início/fim/pulada; telas atualizam sozinhas e a página do
  projeto passa a acompanhar uma execução agendada sem clique. Botão global para pausar/retomar agendamentos.

## Fases (todas concluídas)

1. **Base** — estrutura, `requirements.txt`, `.gitignore`, README, `run.bat`, `visual-tester.py` mínimo.
2. **Núcleo** — modelos, storage, executor Playwright, histórico, sessão salva.
3. **API + tempo real** — CRUD de projetos, iniciar/parar, SSE de progresso.
4. **Dashboard** — telas de projetos, editor, execução ao vivo, histórico.
5. **Webhooks** — Slack e Teams, com tempo total.
6. **Acabamento** — screenshots de falha, exportar/importar projeto, testes automatizados do próprio projeto.
7. **Espera e screenshots por passo** — ver a seção "Fase 7" acima.
8. **Agendamento** — ver a seção "Fase 8" acima.

Cada fase termina com README atualizado.

## Riscos e cuidados

- Segredos nunca no git; no dashboard, variáveis `secret` aparecem mascaradas.
- Servidor escuta só em `127.0.0.1` (sem exposição na rede).
- Um teste por vez por projeto (evita execuções concorrentes no mesmo JSON).
- Nome de arquivo do projeto é um slug sanitizado (evita path traversal).

## Futuro (fora do escopo agora)

Agendamento, execução paralela, comparação visual de screenshots, outros navegadores.
