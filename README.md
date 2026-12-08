# Visual Tester

Ambiente local (Windows) para automação de testes de aplicações web, com **dashboard visual em tempo real**.
Motor: Playwright (Python). Configuração 100% em arquivos JSON.

> **Status:** Fases 1 e 2 concluídas (base + núcleo de execução). O executor Playwright já roda
> projetos via código; API, tempo real e dashboard completo vêm nas próximas fases. Veja o [PLANO.md](PLANO.md).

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
`assert_text`, `assert_url`, `screenshot`, `save_session`. Use `{{variavel}}` para valores definidos em
`variables` (`{{start_url}}` já existe); variáveis com `"secret": true` são mascaradas nas mensagens de erro.
Um teste com `"reuse_session": true` começa já logado com a sessão gravada por um passo `save_session`.

Arquivos gerados por projeto em `projects/`: `<slug>.json` (config), `<slug>.history.json` (histórico),
`<slug>.session.json` (sessão salva) e `<slug>.shots/` (screenshots de falha).

## Testes do projeto

```powershell
python tests\smoke_runner.py   # roda o executor contra um site local de demonstração (precisa do Chromium)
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
3. API + tempo real
4. Dashboard
5. Webhooks Slack/Teams
6. Acabamento

Detalhes em [PLANO.md](PLANO.md).
