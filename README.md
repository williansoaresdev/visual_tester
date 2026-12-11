<p align="center">
  <img src="web/img/splash.webp" alt="Visual Tester" width="640">
</p>

<h1 align="center">Visual Tester</h1>

Ambiente local (Windows) para automação de testes de aplicações web, com **dashboard visual em tempo real**.
Motor: Playwright (Python). Configuração 100% em arquivos JSON.

> **Status:** todas as 8 fases do plano concluídas (base, executor Playwright, API + SSE, dashboard visual,
> webhooks, acabamento, espera/screenshots por passo, agendamento). Ideias futuras estão no final do [PLANO.md](PLANO.md).

## Agendamento

Cada projeto pode rodar sozinho: no editor, seção **Agendamento**, marque *Agendamento ativo* e escolha o modo:

- **A cada N minutos** (conta a partir de quando o app abre);
- **Diário, em horários fixos** (`09:00, 14:30`) e dias da semana;
- **Expressão cron** de 5 campos (`*/30 8-18 * * mon-fri`).

O botão **Ver próximas execuções** mostra os próximos horários antes de salvar. Regras:

- O agendador roda **dentro do app**: só funciona enquanto o `run.bat` (a janela) estiver aberto. Não usa o Agendador
  de Tarefas do Windows e **não recupera horários perdidos** (app fechado ou PC dormindo = ignorado).
- **Fila única:** uma execução por vez no app todo (manual ou agendada); as demais aparecem como "na fila".
- Se o projeto ainda estiver rodando ou na fila no horário, a nova execução é **pulada** e registrada no histórico como "pulada".
- Execuções agendadas aparecem com ⏰ no histórico; os webhooks funcionam normalmente.
- **Pausar tudo:** o botão na barra superior ("⏰ N agendamentos ativos — pausar") pausa e retoma todos os agendamentos
  (a pausa fica salva); execuções manuais continuam funcionando.
- **Uma instância só** por pasta de projetos: abrir o app de novo avisa onde a outra instância está rodando.
- O painel acompanha tudo sozinho: se um teste agendado começar com a página aberta, ela passa a mostrar o progresso
  ao vivo (sem clicar em nada), avisa com uma notificação e atualiza o histórico ao terminar.

## Espera e screenshots por passo

Tudo **desligado por padrão**; ajuste no editor do projeto quando precisar:

| Campo (projeto) | Padrão | O que faz |
|---|---|---|
| `step_delay_s` | `0` | Espera (s) depois de cada passo, útil para acompanhar o teste na tela |
| `screenshot_every_step` | `false` | Tira um screenshot depois de cada passo, mesmo com sucesso |
| `screenshot_quality` | `50` | Qualidade do JPEG (10–95); menor = menos disco |
| `keep_screenshots_runs` | `20` | Só as últimas N execuções guardam as imagens dos passos |
| `keep_runs` | `50` | Só as últimas N execuções ficam no histórico; as mais antigas são apagadas do JSON **e** da pasta de imagens |

Em cada passo é possível sobrescrever: `wait_s` (espera depois deste passo; `0` desliga) e `screenshot` (`true`/`false`).
O passo `wait` espera `wait_s` segundos (o botão Parar interrompe a espera na hora). Todas as imagens são JPEG
só da área visível, exceto as de falha e as do passo `screenshot`, que pegam a página inteira.

No **Histórico**, o botão **▶ Apresentação** abre as imagens da execução em sequência: avançar/voltar pelos botões ou
setas do teclado (`Home`/`End` pulam para o início/fim, `Espaço` liga o modo automático, `Esc` fecha), legenda com
teste, passo e erro, e faixa de miniaturas. Abre no primeiro passo que falhou, se houver.
As imagens de falha ficam enquanto a execução estiver no histórico (`keep_runs`); as dos passos seguem a retenção acima.

## Dashboard

Ao rodar `python visual-tester.py` (ou `run.bat`), o navegador abre em `http://127.0.0.1:8765`:

- **Projetos:** cards com último resultado, taxa de sucesso, duração e botão ▶ Executar (atualiza sozinho).
- **Execução ao vivo:** `10% · 12/120`, barra de progresso, cronômetro, passo atual, ✔/✖ por passo, motivo da falha
  e link para o screenshot. Se você abrir a página no meio de uma execução, ela reconecta e mostra o que já aconteceu.
- **Histórico:** tabela por projeto com status, duração, passos/testes ok e a falha.
- **Editor:** modo *Visual* (formulário com passos reordenáveis) ou *JSON* (edição direta); variáveis secretas mascaradas.
- **Identidade visual:** o logo `assets/logo.png` aparece como *splash* no centro da tela ao abrir a raiz do app
  (clique para pular) e depois some com um fade, ficando só o ícone no canto superior esquerdo; também é o favicon.
  Links diretos (`#/p/...`) não mostram o splash. As imagens leves ficam em `web/img/` e são geradas por
  `python tools/make_assets.py` (precisa de `pip install pillow`, só para quem trocar o logo).

## O que vai fazer

- Sobe um dashboard web local (ex.: `http://127.0.0.1:8765`) com os projetos de teste.
- Cria projetos: URL inicial, o que validar para saber que a página carregou, e a sequência de passos
  (preencher, selecionar, clicar, validar...). Falhou um passo, o teste para.
- Mostra o andamento ao vivo (`10% · 12/120`), sucesso/falha e qual passo falhou.
- Guarda o histórico de execuções em JSON por projeto.
- Avisa por webhook (Slack ou Teams) o resultado e o tempo total.
- Navegador visível ou headless, configurável por projeto; suporta login e reutilização de sessão.

## Dados e segredos

Cada projeto é um arquivo em `projects/` (`<slug>.json`, `<slug>.history.json`). A pasta `projects/`
**não é versionada** (webhooks, senhas e sessões ficam só na sua máquina). Exemplos sem segredos ficarão em `examples/`.

## Formato do projeto

Veja [examples/exemplo.json](examples/exemplo.json). Cada projeto tem `tests`, e cada teste uma lista de `steps`.
Tipos de passo: `goto`, `wait_for`, `fill`, `select`, `click`, `check`, `press`, `assert_visible`,
`assert_text`, `assert_url`, `screenshot`, `save_session`, `wait` (usa `wait_s`). Use `{{variavel}}` para valores definidos em
`variables` (`{{start_url}}` já existe); variáveis com `"secret": true` são mascaradas nas mensagens de erro.
Seletores aceitos nos passos (Playwright): CSS (`#id`, `.classe`), `text=Entrar`, `[data-testid=x]` e **XPath**
(qualquer seletor que comece com `//` ou `..`, ou com o prefixo `xpath=`). No JSON, escape as aspas duplas
(`\"`) ou use aspas simples dentro do XPath: `//*[@id='app']/section[2]/div/a[1]`.
**Achar por texto:** escrever só `Enviar` no seletor **não funciona** (é lido como CSS, uma tag `<Enviar>`).
Use o prefixo:
- `text=Enviar`: elemento que contém o texto (sem diferenciar maiúsculas; aceita texto parcial).
- `text="Enviar"`: texto exato (com aspas).
- `button:has-text("Enviar")` / `a:has-text("Enviar")`: só botões / só links (mais seguro quando o texto se repete).

Se vários elementos casarem, vale o **primeiro na ordem do HTML** (mesmo que esteja oculto, caso em que o clique
espera e dá timeout). Por isso, prefira `button:has-text(...)` ou um seletor mais específico quando o texto aparece em mais de um lugar.
**Executar JavaScript:** o passo `run_js` roda código na própria página, no mesmo contexto do sistema testado
(enxerga as funções e variáveis globais dele). O código é o corpo de uma função assíncrona: aceita `await` e
`return`, mas o retorno é opcional.
```json
{ "type": "run_js", "value": "ExecutarClickMenu('MnuCalculo');" }
{ "type": "run_js", "value": "return document.title", "expect": "Cálculo" }
```
Se o código lançar exceção (ou a função não existir) o passo falha com a mensagem; com `expect`, o retorno (como
texto) precisa ser igual. Aceita `{{variaveis}}` e respeita `timeout_ms`. No editor visual o código é uma linha;
para vários comandos use `;` ou o modo JSON (`
`). O código tem acesso total à página: só rode projetos em que
você confia (principalmente JSONs importados).
**Alert / confirm / prompt:** os diálogos do JavaScript são capturados em cada teste (aparecem no histórico, no passo
que os causou, como `💬 alert: CPF inválido`) e, por padrão, **aceitos** automaticamente.
- `assert_dialog`: valida a mensagem (contém o texto). Vem **depois** do passo que dispara o diálogo e espera até o
  timeout; cada diálogo só é validado uma vez. `{ "type": "assert_dialog", "value": "CPF inválido" }`
- `on_dialog`: define como responder os diálogos seguintes (vem **antes** da ação): `"value": "dismiss"` recusa
  (Cancelar), `"accept"` aceita; em `prompt()` o `expect` é o texto digitado. Vale até o fim do teste ou até outro
  `on_dialog`. `{ "type": "on_dialog", "value": "dismiss" }`
Um teste com `"reuse_session": true` começa já logado com a sessão gravada por um passo `save_session`.
Cada teste abre uma aba nova e isolada. Com `"continue_page": true`, o teste **reaproveita a aba do teste
anterior** (mesma página, sem recarregar), então não precisa de `goto` no início. Se o teste anterior falhou,
o teste que continua é marcado como falha ("Teste anterior não terminou com sucesso") e seus passos são pulados.

Arquivos gerados por projeto em `projects/`: `<slug>.json` (config), `<slug>.history.json` (histórico),
`<slug>.session.json` (sessão salva) e `<slug>.shots/` (screenshots de falha).

## Exportar e importar projetos

- **Exportar** (botão na página do projeto): baixa `<slug>.json` **sem segredos** (variáveis secretas e URL do webhook
  saem em branco), seguro para compartilhar. Para incluir tudo: `/api/projects/<slug>/export?secrets=true`.
- **Importar JSON** (tela de projetos): cria um projeto a partir de um arquivo e abre o editor para você preencher
  senhas e webhook. Se o nome já existir, o slug ganha sufixo (`-2`).
- O histórico mantém as últimas `keep_runs` execuções (padrão 50); os screenshots das execuções descartadas são apagados,
  assim como todas as imagens quando o projeto é excluído.

## Webhooks (Slack e Teams)

No editor do projeto, escolha o tipo, cole a URL e marque quando notificar (sucesso e/ou falha).
Use **Testar webhook** para enviar uma mensagem de exemplo antes de salvar. Ao fim de cada execução é enviado:
projeto, status, **tempo total**, passos ok/total, testes ok/total e, se falhou, o teste, o passo e o erro.

- **Slack:** URL de *Incoming Webhook* (`https://hooks.slack.com/services/...`).
- **Teams:** URL do webhook do **Workflows** ("Quando uma solicitação de webhook for recebida"); a mensagem é um Adaptive Card.
  Os antigos conectores *Incoming Webhook* do Teams foram descontinuados pela Microsoft.
- Execuções interrompidas por você (Parar) não notificam.
- O envio ocorre depois do fim do teste (não atrasa o dashboard), tenta de novo uma vez em erro de rede/5xx, e o
  resultado fica registrado no histórico (📣 enviado, 📣✖ falhou, com o motivo ao passar o mouse).

## API (base `http://127.0.0.1:8765`)

| Método | Rota | Descrição |
|---|---|---|
| GET | `/api/projects` | Lista projetos com resumo (último resultado, taxa de sucesso, se está rodando) |
| POST | `/api/projects` | Cria projeto (JSON no formato acima); o slug vem do nome |
| GET / PUT / DELETE | `/api/projects/{slug}` | Lê, atualiza, exclui (409 se estiver rodando) |
| POST | `/api/webhook/test` | Envia mensagem de exemplo (`{"type": "slack\|teams", "url": "..."}`) |
| GET | `/api/projects/{slug}/export` | Baixa o JSON do projeto (sem segredos; `?secrets=true` inclui) |
| GET | `/api/projects/{slug}/history` | Histórico de execuções |
| POST | `/api/projects/{slug}/run` | Inicia execução (409 se já houver uma) |
| POST | `/api/projects/{slug}/stop` | Pede a parada (efetiva ao fim do passo atual) |
| GET | `/api/projects/{slug}/events` | SSE: `queued`, `run_start`, `test_start`, `step_start`, `step_ok`, `step_fail`, `test_end`, `run_end` (reenvia os eventos já ocorridos) |
| GET | `/api/events` | SSE global: `run_queued`, `run_started`, `run_finished`, `run_skipped`, `scheduler_changed` |
| GET | `/api/scheduler` | Estado do agendador (pausado?, jobs com próxima execução) |
| POST | `/api/scheduler/pause` · `/resume` | Pausa / retoma todos os agendamentos |
| POST | `/api/schedule/preview` | Próximas 5 execuções de um agendamento (corpo = objeto `schedule`) |
| GET | `/api/projects/{slug}/screenshots/{arquivo}` | Screenshot de falha |

A variável de ambiente `VT_PROJECTS_DIR` aponta o app para outra pasta de projetos (útil para testes).

Variáveis marcadas como `secret` voltam como `***` na API; enviar `***` de volta num PUT mantém o valor salvo.

## Testes do projeto

Precisam do Chromium (`playwright install chromium`) e rodam contra um site local de demonstração.
Todos usam pastas temporárias e não tocam em `projects/`. Para rodar tudo de uma vez:

```powershell
python tests\run_all.py        # suíte completa com resumo
python tests\smoke_core.py     # modelos, storage, variáveis, export (sem navegador)
python tests\smoke_runner.py   # executor
python tests\smoke_screens.py  # espera por passo, screenshots JPEG, retenção, Parar durante espera
python tests\smoke_schedule.py # agendamento: validação, próximas execuções, fila única, sobreposição, pausa, trava
python tests\smoke_continue.py  # continue_page: reaproveitar a aba do teste anterior
python tests\smoke_js.py        # run_js: executar JavaScript na página
python tests\smoke_dialog.py    # alert/confirm/prompt: captura, assert_dialog, on_dialog
python tests\smoke_api.py      # API + SSE (usa pasta temporária, não toca em projects/)
python tests\smoke_webhook.py  # webhooks Slack/Teams contra um servidor de captura local
```

## Como rodar

Requisito: Python 3.10+ instalado no Windows (comando `py`).

Opção simples: duplo clique em `run.bat` (cria o venv, instala dependências, baixa o Chromium
na primeira vez e inicia). Argumentos são repassados, ex.: `run.bat --port 9000 --no-browser`.

Opção manual, no PowerShell, na pasta do projeto:

```powershell
py -3 -m venv .venv                 # uma vez
.\.venv\Scripts\Activate.ps1        # sempre que abrir um terminal novo
pip install -r requirements.txt     # uma vez / ao atualizar
playwright install chromium         # uma vez
python visual-tester.py
```

Opções de `visual-tester.py`: `--host` (padrão 127.0.0.1), `--port` (padrão 8765; se ocupada, usa a
próxima livre) e `--no-browser` (não abre o navegador).

Se o PowerShell bloquear a ativação: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
Sem ativar o venv: `.\.venv\Scripts\python.exe visual-tester.py`.

## Roadmap

1. ✅ Base (estrutura, venv, launcher)
2. ✅ Núcleo (executor Playwright, histórico, sessão)
3. ✅ API + tempo real
4. ✅ Dashboard
5. ✅ Webhooks Slack/Teams
6. ✅ Acabamento (exportar/importar, limpeza de screenshots, suíte de testes)
7. ✅ Espera e screenshot por passo (JPEG), apresentação de imagens no histórico
8. ✅ Agendamento (embutido no app), fila única, painel que se atualiza sozinho

Detalhes em [PLANO.md](PLANO.md).
