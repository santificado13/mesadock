# Changelog

Todas as mudanças relevantes do MesaDock. Formato inspirado em
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/); versões seguem
[SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado
- Testes de fumaça do executável empacotado (`tools/smoke_exe.py`) e job `smoke`
  no CI: gera o exe, roda `doctor` e `doctor --windows`, abre a interface de
  verdade e a fecha por `quit`, tudo num `MESADOCK_HOME` temporário. Pega módulo
  ou asset faltando no pacote antes da release.
- Testes das camadas nativas com dublês de ctypes e Tk: `probe`, `monitors`,
  `desktop`, `drops`, `tray`, `dpi`, `capture`, `extras` e o handshake do
  `app_boot`, sem tocar na área de trabalho real. A cobertura subiu de 68,7%
  para 82,7% e os 304 testes viraram 531.
- `ARCHITECTURE.md` (boot, handshake do CLI, dados, coordenadas por monitor,
  threads e empacotamento) e `CONTRIBUTING.md` (ambiente, comandos, testes,
  estilo, commits e dados pessoais).
- Cada dock agora lembra **em qual tela** está e a posição dentro dela (offset),
  não só um pixel absoluto. Desconectar um segundo/terceiro monitor mostra a dock
  na tela principal sem apagar a memória; ao reconectar, ela volta sozinha ao
  mesmo lugar, mesmo que o arranjo tenha mudado. Um store antigo aprende a tela
  a partir da posição absoluta assim que essa tela está conectada (não tenta
  adivinhar em monitores duplicados).
- `mesadock doctor --windows` mostra o monitor preferido e marca `(absent)`
  quando a tela daquela dock não está conectada.
- `mesadock quit` e `mesadock restart`: encerram ou reiniciam o app pelo caminho
  normal (salva tudo e fecha as janelas na thread do Tk), por mensagem na janela
  da bandeja e arquivo de reserva. Antes só restava o Gerenciador da Tarefas.
- `mesadock reset-positions` e o botão **Repor os docks na tela principal** no
  Gerenciador: trazem todas as docks para a tela principal numa linha, com o app
  rodando ou parado, usando a mesma grade nos dois caminhos.
- `mesadock doctor --windows`: mostra HWND, posição, monitor e visibilidade de
  cada dock; dock fora de todas as telas aparece marcada como `OFF SCREEN`.
- `build.ps1 -Install`: fecha o MesaDock, troca a pasta instalada de uma vez
  (guardando a anterior até a nova abrir), reabre e lista os docks.

### Corrigido
- O selo com o número de itens agora fica sempre no canto do **ícone**. Antes
  ele era posicionado no canto da janela inteira, que cresce com o nome: em
  docks de nome longo (como `SISTEMA_ENERGIA_SOLAR`) o número flutuava no vazio
  ao lado da pasta.
- Soltar arquivos sobre uma dock não fazia nada: o `DropWatcher` zerava o alvo
  antes de checar a soltura, então o ramo que lê a área de transferência e
  adiciona os arquivos nunca rodava. Agora o alvo é lido no instante da soltura
  e os arquivos entram na dock.
- Docks salvos numa posição de uma tela que saiu (segundo monitor desligado ou
  mudança de resolução/arranjo) ficavam vivos, porém invisíveis: o Gerenciador
  abria e nenhum dock aparecia. Agora uma posição fora de todos os monitores
  volta para a tela principal, uma tile ao lado da outra, e é salva assim.
- Depois de mudar a resolução (ou o DPI) de uma tela, a posição lembrada passou
  a ser limitada pela janela inteira, rótulo incluído: o nome não fica mais
  pendurado fora da tela nem sob a barra de tarefas. O `doctor --windows` mostra
  o mesmo ponto que o app usa.
- `mesadock doctor --windows` não cai mais com traceback quando o MesaDock está
  fechado: um handle nulo vindo do Windows agora vira 0 em vez de `None`.
- A primeira execução pelo CLI numa pasta de dados nova cria `logs\` antes de
  abrir o log; antes a saída ia para o vazio e o comando parecia não ter feito
  nada.

### Alterado
- As constantes do handshake entre processos (classe da bandeja, títulos e
  mensagens WM_USER) agora vivem em `core/ipc.py`, em vez de copiadas no boot,
  na bandeja e no CLI.
- O código da interface foi dividido em módulos coesos: `ui/app.py` (ciclo de
  vida, monitores, bandeja) com `app_docks`, `app_portals`, `app_desktop`,
  `app_panels` e `app_profiles`; `ui/manager.py` com `manager_docks` e
  `manager_settings`. Nenhum comportamento mudou.
- O CI ganhou piso de cobertura de 80%, verificação de tipos (mypy) sobre
  `core`, `win32` e linha de comando, e o ruff passou a cobrir também imports
  fora de ordem, armadilhas comuns e sintaxe moderna do Python 3.10.
- A interface entrou no mypy: os mixins declaram o que esperam do app em
  `AppBase`/`ManagerBase` (dentro de `if TYPE_CHECKING:`, sem efeito em
  runtime), as lambdas que capturavam valores viraram `functools.partial` e o
  `Image.LANCZOS` deu lugar a `Image.Resampling.LANCZOS`. Nenhuma mudança de
  comportamento.

## [1.2.1] - 2026-12-04

### Alterado
- Documentação refeita: README principal em português e `README.en.md` em inglês,
  com fotos novas geradas com dados de exemplo (`docs/screens/pt` e `docs/screens/en`).
  Saíram as fotos antigas, que vinham de uma área de trabalho real.
- `tools/capture_screens.py` monta um fundo próprio e aceita `--lang pt|en`.
- O zip da versão leva os dois READMEs.

### Corrigido
- Um duplo clique (ou um segundo clique impaciente) num item abria o programa duas
  vezes, por exemplo dois servidores na mesma porta. Um novo pedido para abrir o
  mesmo item em menos de 3 segundos agora é ignorado.
- A última mudança feita logo antes de desligar ou reiniciar o Windows podia se
  perder: o salvamento ficava numa fila que o Windows não esperava. Agora o
  MesaDock salva na hora quando o Windows avisa que a sessão vai terminar.
- Um erro inesperado parava para sempre, sem aviso, o abrir dos painéis ao passar
  o mouse ou o reposicionar das docks quando a tela muda. Agora o erro vai para o
  log e o MesaDock continua.
- O ícone da bandeja sumia de vez quando o Explorer reiniciava; agora volta sozinho.
  Ao fechar o MesaDock o ícone sai da bandeja, sem ficar um ícone "fantasma".
- O cache de ícones crescia sem limite em uso de vários dias; as cópias grandes
  agora ficam limitadas às mais recentes.
- Avisos como "1 item adicionado" iam para o log sem data; agora são linhas
  normais do log.
- O `MesaDock.exe` não abria em máquinas onde o Windows bloqueia a pasta
  `%TEMP%`: aparecia a caixa "Error — Could not create temporary directory!",
  que é do bootloader do PyInstaller, antes de qualquer código do programa rodar
  (e por isso nada era gravado no log). O build passou de `--onefile` para
  `--onedir`: o app não se descompacta mais no `%TEMP%` a cada abertura e também
  inicia mais rápido. O pacote agora é a pasta `dist\MesaDock\` (com `_internal\`),
  e o zip leva essa pasta. Quem atualiza precisa substituir a pasta inteira.
- As docks eram puxadas para a grade de ícones do Windows (76x96), menor que uma
  dock grande: ficavam sobrepostas ou longe demais. Agora o alinhamento é fino
  (12 px), pelo centro do ícone, e pode ser desligado nas Configurações.
- O painel fechava sozinho enquanto o menu de clique direito ou uma janela aberta
  a partir dele (nova aba, trocar ícone, confirmar remoção) estava na tela.
- "Aba..." no Gerenciador abre a lista de abas e vale para vários itens de uma vez
  (Ctrl ou Shift + clique na lista).
- `mesadock restore` agora devolve os atalhos arquivados de **todos os perfis**,
  como o botão do Gerenciador; antes cobria só o perfil ativo.
- `mesadock import` não grava mais arquivos fora da pasta de dados.
- A busca rápida abria fora do lugar num segundo monitor.
- A coluna Tipo do Gerenciador cortava o nome da aba.

## [1.2.0] - 2026-11-23

### Alterado
- **Ícone novo do aplicativo:** grade 2x2 colorida sobre vidro escuro, com fundo
  transparente e 10 tamanhos (16 a 256 px). O fonte vetorial está em
  `docs/brand/mesadock-icon.svg`. Saíram do pacote as artes antigas sem uso.

### Adicionado
- **Regras automáticas:** cada dock tem um campo Regras (ex.: `*.pdf, relatorio*`).
  Itens novos na área de trabalho com nome que combina entram sozinhos na dock.
  Downloads em andamento e arquivos devolvidos pelo próprio MesaDock são ignorados.
- **Abas dentro do painel:** "Mover para a aba" no clique direito do item, ou o
  botão "Aba..." no Gerenciador. Vale para Grade, Coluna e Linha.
- **Backup e restauração:** botões na aba Sobre, mais um backup automático por
  dia (ficam os 7 últimos). A restauração confere o backup antes, troca as pastas
  de forma atômica, guarda o estado anterior e ajusta os caminhos se o backup
  veio de outro usuário ou computador.
- **Próximo perfil** com Ctrl+Alt+K.
- **Transparência por pixel:** docks e painéis são compostos como imagem e
  apresentados com alfa real (UpdateLayeredWindow). Bordas lisas em qualquer
  papel de parede, sombra suave e fundo do painel de fato translúcido. Se o
  Windows recusar, volta ao modo antigo com cor-chave.
- **A opacidade das Configurações vale também para as docks:** o vidro do
  ícone e a pílula do nome acompanham o mesmo controle do painel; o desenho,
  a borda e o contador continuam nítidos. Imagens escolhidas por você não mudam.
- **Aparência por dock** no Gerenciador: cor de destaque (7 cores ou
  automática), tamanho (Pequeno, Médio, Grande) e "Tingir os ícones".
- **Animações:** o painel surge com fade e um leve deslize e some com fade,
  inclusive nos estilos Anel e Leque.
- **Dock de pasta:** uma dock que mostra o conteúdo de uma pasta ao vivo
  ("+ Dock de pasta" no Gerenciador ou "Nova dock de pasta..." na bandeja).
  Só lê a pasta, nunca a altera; se a pasta ficar indisponível, os itens e os
  ícones personalizados são mantidos.
- **Busca rápida** (Ctrl+Alt+B): acha e abre qualquer item de qualquer
  dock digitando parte do nome, sem diferenciar acentos ou maiúsculas.
- **Trazer para a frente** (Ctrl+Alt+F): mostra as docks por cima das janelas.
- **Ocultar docks** (Ctrl+Alt+H ou duplo clique no papel de parede; o duplo
  clique pode ser desligado nas Configurações).
- Ícone personalizado por item: "Trocar ícone..." no clique direito do item no
  painel e botão "Ícone..." no Gerenciador (PNG, ICO, JPG, BMP ou EXE). A imagem
  é copiada para a pasta do MesaDock; "Voltar ao ícone original" desfaz.
- CI no GitHub Actions: lint (ruff) e testes no Windows com Python 3.12 e 3.14
  a cada envio; em tags `v*` o exe é gerado e anexado como artefato.

- O log registra como o MesaDock foi fechado: "Quit requested: <origem>"
  (menu da bandeja, botão do Gerenciador, janela principal), fim de sessão do
  Windows, "MesaDock exited normally" e "Process exiting" ao final. Um log que
  termina sem essas linhas indica que o processo foi encerrado de fora.

### Corrigido
- Fechar o Gerenciador logo depois de abrir deixava um erro no log.
- Ao sair, o app espera a thread de fundo e limpa a memória na thread do Tk
  (evita um encerramento abrupto do Tcl).
- A opacidade do painel agora é a mesma em todos os estilos: Anel e Leque
  ignoravam a configuração, e a sombra por baixo do cartão escurecia cada
  formato de um jeito. A dock some só enquanto o disco realmente a cobre.
- Nomes ganham um contorno fino em painéis translúcidos, para continuar
  legíveis sobre fundos movimentados; nome longo na borda do Anel não é mais
  cortado. Passar o mouse repinta só o item afetado.
- Atalhos de apps da web do Chrome/Edge (e outros com ícone próprio) perdiam o
  desenho ao entrar na dock: o ícone era lido do `chrome_proxy.exe`. Agora vale
  o ícone indicado no próprio atalho, e arquivos `.ico` são lidos no tamanho máximo.
- Links web mostram o ícone do navegador padrão em vez do desenho da dock.
- O log crescia sem limite: agora gira em 1 MB e guarda só 3 cópias (no
  máximo ~4 MB). Eventos de passagem do mouse só entram com `MESADOCK_DEBUG=1`.
- Imports e variáveis sem uso apontados pelo ruff.

## [1.1.0] - 2026-11-20

### Adicionado
- Visual novo: tema escuro coeso, Gerenciador reorganizado, ícones das docks em
  vidro com a cor de cada dock e contador de itens, painéis mais limpos.
- Nome da dock sobre uma pílula escura, legível em qualquer papel de parede.
- Ctrl+Shift+M abre o Gerenciador de qualquer lugar do Windows.
- Escolha de idioma (PT | EN) salva nas configurações.
- Persistência em SQLite.
- `tests/test_i18n.py`: falha se algum texto passado a `tr()` não tiver tradução.

### Alterado
- Modo de arquivo padrão agora é "copy": o atalho original fica na área de trabalho.
- `build.ps1` gera o exe num ambiente isolado (27 MB em vez de 48 MB), empacota só
  os assets versionados, falha de verdade quando não consegue substituir o exe e
  gera `dist\MesaDock-<versão>.zip`.

### Corrigido
- Menus da dock, da bandeja, confirmações e mensagens que apareciam em inglês.
- Contador da dock aparecia como um ponto sem número.
- Vazamento de referência COM ao extrair ícones grandes.
- Caminho pessoal fixo no código de início automático.
- Bordas claras em abas e listas no tema escuro; textos cortados nas Configurações.

## [1.0.0]

- Primeira versão pública.

[Não lançado]: https://github.com/santificado13/mesadock/compare/v1.2.1...HEAD
[1.2.1]: https://github.com/santificado13/mesadock/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/santificado13/mesadock/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/santificado13/mesadock/compare/v1.0.0...v1.1.0
