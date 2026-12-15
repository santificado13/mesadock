# Estado do projeto MesaDock

Atualizado em **14/12/2026**. Este arquivo resume o que foi feito, em que estágio
o projeto está e o que falta. O desenho técnico está em
[ARCHITECTURE](ARCHITECTURE.md); o fluxo de desenvolvimento, em
[CONTRIBUTING](CONTRIBUTING.md); o histórico detalhado, em
[CHANGELOG](CHANGELOG.md).

## Resumo

- **Repositório**: https://github.com/santificado13/mesadock (público, branch `main`)
- **Versão**: 1.2.1
- **Último commit de código**: `11c2374` — "Mantem o selo de contagem sobre o
  icone"
- **App instalado**: `%LOCALAPPDATA%\Programs\MesaDock\MesaDock.exe` (build da
  mesma árvore, 8 docks visíveis na máquina de desenvolvimento)
- **Estado**: funcional e estável para uso diário; qualidade acima da média para
  um projeto de um autor; distribuição ainda sem assinatura e sem instalador.

## O que é o MesaDock

Organizador de atalhos da área de trabalho para Windows: cada pasta vira um
ícone fixo (dock) que abre um leque com seus atalhos, arquivos e links. Tem
perfis, abas, regras de entrada automática, pastas portal, busca, backup e uma
linha de comando de diagnóstico. **Não usa rede**: nada sai do computador.

## O que foi feito nesta série (13/12/2026)

### Fase 1 — docks invisíveis (`29398d3`)

- Causa: as docks salvavam posições absolutas de um segundo monitor
  desconectado; ficavam vivas, mas fora de todas as telas.
- Correção: posição fora de qualquer monitor cai numa grade na tela principal,
  uma tile ao lado da outra, e é salva assim.
- CLI nova: `doctor [--windows]`, `quit`, `restart`, `reset-positions`.
- Handshake CLI ↔ app por mensagem na bandeja (`WM_USER`) e arquivo de reserva
  (`.request`), com validade de 60 s e escrita atômica.
- `build.ps1 -Install` passou a fechar o app pelo exe instalado (integridade
  Medium) e trocar a pasta inteira com rollback.

### Fase 2 — memória por monitor (`517ddc6`)

- Cada dock guarda `monitor` (nome do dispositivo, ex. `\\.\DISPLAY1`) e
  `offset` relativo ao canto da tela, além do pixel absoluto legado.
- Desconectar um monitor mostra a dock na principal **sem apagar a memória**;
  reconectar devolve ao mesmo lugar, mesmo com o arranjo mudado.
- Store antigo aprende a tela pela posição absoluta assim que ela está
  conectada; em monitores duplicados (clone) ninguém adivinha.
- Posição lembrada é limitada pela janela inteira, rótulo incluído; todo drop é
  limitado à tela, com ou sem snap.
- `doctor --windows` resolve pela memória e mostra `(absent)` quando a tela
  preferida não está conectada.

### Fase 3 — arquitetura e gates (`a4961f1`)

- `ui/app.py` (1.587 linhas) e `ui/manager.py` (1.126) divididos em mixins:
  `app_docks`, `app_portals`, `app_desktop`, `app_panels`, `app_profiles`,
  `manager_docks`, `manager_settings` e `manager_common`. Nenhum método perdido
  (conferido por AST).
- Ruff passou a cobrir `E,W,F,I,B,UP`; mypy ganhou configuração e gate no CI;
  pytest ganhou cobertura com piso no CI.

### Fase 4 — exe empacotado e documentação (`98597b3`)

- `tools/smoke_exe.py` e job `smoke` no CI: gera o exe, roda `doctor`,
  `doctor --windows`, abre a GUI e a fecha por `quit`, num home temporário.
- O teste achou e corrigiu dois bugs reais: `doctor --windows` caía com app
  fechado (handle nulo do ctypes virava `None`) e a primeira execução do CLI
  numa pasta nova perdia a saída por falta de `logs\`.
- `ARCHITECTURE.md` e `CONTRIBUTING.md` criados; READMEs PT/EN atualizados.

### Frentes 1 e 2 — tipagem da UI e testes nativos (`1cab554`)

- UI no mypy: contratos `AppBase`/`ManagerBase` só com declarações em
  `if TYPE_CHECKING:` (zero efeito em runtime); 403 erros → 0 em 48 arquivos.
- Lambdas que capturavam valores de laço viraram `functools.partial`;
  `Image.LANCZOS` virou `Image.Resampling.LANCZOS`.
- Testes com dublês de ctypes/Tk para `probe`, `monitors`, `desktop`, `drops`,
  `tray`, `dpi`, `capture`, `extras` e o handshake do `app_boot`, sem tocar na
  área de trabalho real.
- Suite: **304 → 531 testes**; cobertura **68,7% → 82,6%**; piso do CI **80%**.
- Bug real corrigido: arrastar arquivos para uma dock não fazia nada (o alvo era
  zerado antes de checar a soltura). Agora os arquivos entram na dock, com teste
  para soltar sobre e fora dela.

### Ajuste posterior — selo de contagem (`11c2374`)

- O número de itens era posicionado pela borda direita da janela inteira, que
  cresce com o nome; em docks de nome longo ele flutuava no vazio ao lado do
  ícone. Passou a ser ancorado no canto do tile (`layout.badge_position`), com
  testes para nome curto e longo.

## Qualidade hoje

| Item | Valor |
|---|---|
| Testes | 533 passando, 2 pulados (Tk indisponível) |
| Cobertura | 82,7% (piso de 80% no CI) |
| mypy | 48 arquivos, zero erros |
| ruff | `E,W,F,I,B,UP`, zero avisos |
| CI | Windows, Python 3.12 e 3.14; lint, tipos, testes com cobertura e job de fumaça do exe |
| Empacotamento | PyInstaller onedir; assets versionados; `build.ps1 -Install` com troca atômica |
| Rede | nenhuma requisição, telemetria ou atualização automática |

## Onde ficam as coisas

- Dados do app: `%APPDATA%\MesaDock` (`store.db`, `items\`, `archived\`,
  `backups\`, `logs\mesadock.log`).
- Instalação: `%LOCALAPPDATA%\Programs\MesaDock`.
- Código: `mesadock\` (`core\`, `win32\`, `ui\`), testes em `tests\`,
  ferramentas em `tools\`, fotos em `docs\`.
- Limpeza de 13/12/2026: `build\`, `dist\`, `.venv-build\`, caches,
  `backups\` (cópia com dados) e sobras de teste foram **movidos** (não
  apagados) para `PROGRAMAS\_LIXO\2026-12-13_MESADOCK_limpeza`. São
  regeneráveis: `build.ps1` recria o ambiente e o exe.

## Como usar e diagnosticar

```powershell
MesaDock.exe doctor --windows   # estado do app, docks e monitores
MesaDock.exe reset-positions    # traz todas as docks para a tela principal
MesaDock.exe restart            # fecha e reabre salvando tudo
```

Se um dock sumir: `reset-positions`. Se o app não abrir: veja
`%APPDATA%\MesaDock\logs\mesadock.log`. Para desenvolver:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check mesadock tests tools launcher.py
.venv\Scripts\python -m mypy mesadock
```

## Pendências e próximos passos

1. **Assinatura do exe** (certificado ou Azure Trusted Signing) — SmartScreen
   ainda assusta em máquina nova.
2. **Instalador** (Inno Setup/MSI) e manifesto no `winget`.
3. **CI no Python 3.10**, a versão mínima declarada (hoje 3.12 e 3.14).
4. **Teste em Windows 10 real** e em máquina limpa sem Python.
5. **Diagnóstico empacotado** (`mesadock diag`: log + monitores + esquema, sem
   dados pessoais).
6. `tools/lint_refs.py` não entende mixins e tropeça em BOM; não está no CI.
   Consertar ou aposentar.
7. Rodar em máquinas de outras pessoas e corrigir o que aparecer.

## Decisões que não devem ser desfeitas sem motivo

- Sem rede, por princípio.
- Memória da dock é monitor + offset; recuperação nunca sobrescreve a memória, só
  o comando explícito `reset-positions`.
- Instalação troca a pasta inteira, nunca arquivo por arquivo.
- O CLI fala com o app por mensagem **e** arquivo de reserva; um sozinho falha em
  cenários de integridade baixa ou de janela ausente.
- Testes nunca tocam a área de trabalho real (`MESADOCK_NO_DESKTOP=1`, home
  temporário).
