# Arquitetura do MesaDock

Este documento explica como o MesaDock é montado por dentro: o que acontece no
boot, como a linha de comando conversa com o app, como as docks lembram a tela e
onde fica cada parte do código. Para o dia a dia de desenvolvimento, veja
[CONTRIBUTING](CONTRIBUTING.md).

## Princípios

- **Windows de verdade**: as docks ficam na camada da área de trabalho (Progman /
  WorkerW), com DPI por monitor e transparência real, via `ctypes`.
- **Sem rede**: nenhuma requisição, conta, telemetria ou verificação de
  atualização. Todos os dados ficam em `%APPDATA%\MesaDock`.
- **Uma instância**: o app roda uma vez por sessão do Windows; o CLI pede ações a
  essa instância em vez de abrir uma segunda.
- **Tkinter puro**: a interface é um `Toplevel` sem moldura por dock e um
  Gerenciador; nenhum toolkit extra.

## Mapa de módulos

```
launcher.py          ponto de entrada do exe (PyInstaller)
mesadock/
├── app_boot.py      instância única, DPI, log, erros fatais, handshake do CLI
├── cli.py           doctor, list, add, restore, autostart, export/import,
│                    quit, restart, reset-positions
├── core/            lógica sem interface
│   ├── models.py    DockFolder, DockItem, Settings, Profile (pydantic)
│   ├── store.py     documento JSON em SQLite, perfis, versões
│   ├── layout.py    tiles, grades, snap, clamp nos monitores
│   ├── archive.py   itens arquivados e devolvidos à área de trabalho
│   ├── backup.py    zip de backup e restauração
│   ├── portal.py    "pastas portal" vistas ao vivo
│   ├── rules.py     regras de entrada automática por nome
│   ├── search.py    busca de itens
│   ├── icons.py     ícones desenhados (Pillow)
│   ├── i18n.py      textos PT/EN
│   └── ipc.py       nomes e mensagens compartilhados com o CLI
├── win32/           chamadas ao Windows
│   ├── monitors.py  EnumDisplayMonitors, MONITORINFOEXW (szDevice)
│   ├── desktop.py   Progman/WorkerW, grade de ícones, camada de desktop
│   ├── layered.py   janelas com alfa por pixel
│   ├── drops.py     arrastar e soltar nativo (WM_DROPFILES)
│   ├── shell.py     atalhos .lnk, abrir/editar itens, ícones do sistema
│   ├── probe.py     janelas/processos/mutex de outro processo
│   └── dpi.py       consciência de DPI por monitor
└── ui/              interface
    ├── app.py       MesaDockApp: ciclo de vida, monitores, bandeja, salvar
    ├── app_docks.py     mixin: criar/renomear/estilizar docks e itens
    ├── app_portals.py   mixin: pastas portal
    ├── app_desktop.py   mixin: itens novos na área de trabalho, duplo clique
    ├── app_panels.py    mixin: abrir/fechar painéis, laço do ponteiro
    ├── app_profiles.py  mixin: perfis, backup, restauração
    ├── dockwindow.py    a dock recolhida (ícone único + rótulo)
    ├── panel.py         o leque de itens aberto
    ├── manager.py       janela do Gerenciador
    ├── manager_docks.py     mixin: aba do dock e árvore de itens
    ├── manager_settings.py  mixin: aba de ajustes, backup, sobre
    ├── manager_common.py    helpers das abas (sem import circular)
    ├── tray.py         ícone da bandeja e bomba de mensagens WM_USER
    ├── search.py       janela de busca
    ├── images.py       cache de ícones
    ├── paint.py        texto, sombras e formas
    ├── theme.py        cores e fontes
    └── measure.py      largura das docks sem Tk (app e CLI)
```

## Boot

1. `launcher.py` chama `app_boot.run()`.
2. `ensure_streams()` e o log (`%APPDATA%\MesaDock\logs\mesadock.log`) são
   preparados; o exe é `--windowed`, então `print` e tracebacks vão para o log.
3. DPI por monitor é ativado **antes** de qualquer janela ser criada.
4. O mutex `Local\MesaDock.SingleInstance` é adquirido. Um mutex órfão só é
   aceito se uma janela do MesaDock estiver viva (`win32.probe`); senão o app o
   assume, para uma instância morta não bloquear o usuário para sempre.
5. `MesaDockApp` carrega o store, enumera os monitores e cria uma `DockWindow`
   por pasta do perfil ativo.
6. A bandeja é criada com uma janela de classe `MesaDockTrayWindow`; a bomba de
   mensagens roda na thread do Tk com `root.after(50)`.
7. Laços periódicos cuidam de monitores, portais, itens novos, duplo clique na
   área de trabalho e do ponteiro sobre os painéis.

## Instância única e handshake do CLI

O app e o CLI são processos separados. O CLI nunca abre o store do app que está
rodando para "consertar" nada; ele pede uma ação:

- `PostMessageW` para a janela da bandeja (`WM_SHOW_MANAGER`, `WM_QUIT_APP`,
  `WM_RESET_POSITIONS`), quando o remetente tem integridade suficiente.
- Arquivos de reserva em `%APPDATA%\MesaDock` (`show-manager.request`,
  `quit.request`, `reset-positions.request`), gravados de forma atômica
  (`.tmp` + `os.replace`), com `pid` e horário. O app os lê no mesmo laço da
  bandeja. Um pedido com mais de 60 s é ignorado, para um arquivo esquecido não
  fechar o app que o usuário acabou de abrir.
- Os nomes e números ficam em `core/ipc.py`, um único lugar para os dois lados.

Detalhe importante de empacotamento: um processo iniciado a partir de uma pasta
com rótulo de integridade **Low** (por exemplo, um `.exe` dentro de uma pasta
marcada) não consegue enviar mensagens nem gravar em `%APPDATA%` de um app
**Medium**. Nesse cenário só o arquivo de reserva ainda funciona. Por isso
`build.ps1 -Install` fecha o app pelo próprio exe instalado, não pelo Python do
ambiente de build.

## Dados

- Um único documento JSON em `store.db` (SQLite), com `schema`,
  `active_profile`, `settings` e `profiles`.
- `DockFolder` guarda `position` (pixel absoluto), `monitor` (nome do dispositivo,
  ex. `\\.\DISPLAY1`) e `offset` (posição relativa ao canto do monitor). A
  memória por tela é o par `monitor` + `offset`; `position` é o último ponto
  conhecido e serve de migração para stores antigos.
- `DockItem` guarda alvo, argumentos, aba, ícone e origem; itens removidos vão
  para o arquivo do app, não para a lixeira.
- Cada perfil tem suas docks. O backup é um zip do banco + pastas de dados;
  restaurar substitui o store e recria as docks vivas.

## Telas e coordenadas

- Coordenadas são absolutas na área de trabalho virtual e podem ser negativas
  (monitor à esquerda ou acima do principal).
- `monitor.rect` é o retângulo inteiro da tela; `monitor.work` exclui a barra de
  tarefas. Grades de recuperação usam `work`; posição lembrada usa `rect`.
- `DockWindow.position()` resolve nesta ordem:
  1. `preferred_position()`: monitor conectado + offset, limitado ao retângulo
     com a janela inteira (rótulo incluído);
  2. a `position` absoluta, se estiver sobre alguma tela;
  3. uma grade de recuperação na tela principal, sem apagar a memória.
- Um store antigo (só `position`) aprende `monitor` + `offset` quando o ponto cai
  em exatamente uma tela conectada. Em monitores duplicados (clone) ninguém
  adivinha: a dock segue a posição absoluta.
- Arrastar grava sempre a memória (`monitor` + `offset`); recuperar/recolocar na
  tela principal não sobrescreve a memória, exceto pelo comando explícito
  `reset-positions`, que é justamente "esqueça a tela antiga".
- DPI é por monitor (`per-monitor-v2`); tiles, rótulos e ícones são medidos na
  escala da tela em que a dock está.

## Interface e threads

- Tudo que toca Tk roda na thread principal. Callbacks vindos da bandeja, de
  outras threads ou de mensagens do Windows são enfileirados com
  `app._enqueue_tk` e drenados com `root.after`.
- `MesaDockApp` é a fachada; os mixins de `ui/app_*.py` agrupam dock, portal,
  área de trabalho, painel e perfil. `DockWindow` desenha um único ícone com
  rótulo; `Panel` abre o leque; `ManagerWindow` edita tudo.
- O desenho das janelas é uma imagem RGBA composta com Pillow e entregue ao
  Windows por `win32.layered` (alfa por pixel, com fallback por cor-chave).

## Build e empacotamento

- `build.ps1` cria um ambiente isolado `.venv-build`, roda os testes, copia só os
  assets versionados para `build\assets_stage` e gera um **onedir**
  (`dist\MesaDock\MesaDock.exe` + `_internal\`). O zip da release acompanha os
  READMEs.
- `-Install` fecha o app instalado, troca a pasta inteira de uma vez (mantendo a
  anterior até a nova abrir e listar docks) e reabre. Trocar arquivo por arquivo
  deixa uma instalação pela metade se algo falhar.
- O exe instalado normalmente em `%LOCALAPPDATA%\Programs\MesaDock` roda em
  integridade Medium; evite executar o build a partir de pastas marcadas como
  Low.

## Testes e CI

- `tests/` roda com `MESADOCK_NO_DESKTOP=1` e um `MESADOCK_HOME` temporário: os
  testes nunca mexem na área de trabalho real. Testes de Tk criam janelas de
  verdade e são pulados se o Tk não estiver disponível.
- O CI (`.github/workflows/ci.yml`) roda em Windows com Python 3.12 e 3.14:
  ruff (`E,W,F,I,B,UP`), mypy em todo o pacote e pytest com piso de
  cobertura de 80%.
- O job `smoke` gera o exe e roda `tools/smoke_exe.py`: `doctor`,
  `doctor --windows` e um boot real de GUI com `quit` pelo CLI. É o que pega
  módulo ou asset faltando no pacote antes da release.
- A UI também entra no mypy. Os mixins herdam `AppBase`/`ManagerBase`
  (`ui/app_base.py`, `ui/manager_base.py`), que declaram atributos e métodos
  compartilhados dentro de `if TYPE_CHECKING:` — em runtime a classe é vazia,
  então nada muda no app; para o mypy, cada mixin tem um contrato completo.

## Receitas rápidas

- **Novo comando de CLI**: `mesadock/cli.py` + `mesadock/__main__.py`
  (`CLI_COMMANDS`). Se ele precisar falar com o app rodando, adicione uma
  mensagem/arquivo em `core/ipc.py`, trate na bandeja e exponha em `app_boot`.
- **Novo ajuste**: `core/models.py` (com default), UI em
  `manager_settings.py`, e uso em quem lê o ajuste.
- **Nova ação sobre docks**: comece por `ui/app_docks.py`; se a janela precisar
  mudar, `ui/dockwindow.py`.
- **Novo módulo de UI**: prefira um mixin quando ele só precisar de `self.app`;
  imports circulares são o único motivo para um arquivo `*_common.py`.
