# Visual Tester

Ambiente local (Windows) para automação de testes de aplicações web, com **dashboard visual em tempo real**.
Motor: Playwright (Python). Configuração 100% em arquivos JSON.

> **Status:** Fase 1 concluída (base do projeto). O servidor sobe e mostra uma página de status;
> executor de testes e dashboard completo vêm nas próximas fases. Veja o [PLANO.md](PLANO.md).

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
2. Núcleo (executor Playwright, histórico, sessão)
3. API + tempo real
4. Dashboard
5. Webhooks Slack/Teams
6. Acabamento

Detalhes em [PLANO.md](PLANO.md).
