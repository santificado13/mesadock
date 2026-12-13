# Como contribuir com o MesaDock

Obrigado pelo interesse. O MesaDock é um app Windows em Python/Tkinter; a
[ARCHITECTURE](ARCHITECTURE.md) explica como as partes se encaixam. Este guia
cobre o ambiente, os comandos e o que se espera de uma contribuição.

## Ambiente

- Windows 10/11 (o app usa APIs do Windows via `ctypes`; não roda em Linux/macOS)
- Python 3.10 ou mais novo (o CI testa 3.12 e 3.14)
- Dependências: `pillow`, `pydantic`, `pylnk3`

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Comandos

```powershell
python -m pytest -q                     # testes
python -m pytest -q --cov=mesadock --cov-fail-under=67   # testes + cobertura
python -m ruff check mesadock tests tools launcher.py    # lint
python -m mypy mesadock/core mesadock/win32 mesadock/cli.py mesadock/app_boot.py mesadock/__main__.py
python tools/capture_screens.py --lang pt                # refaz as fotos do README
```

Para testar o app de verdade, rode a partir do código:

```powershell
python launcher.py
```

E para gerar/instalar o executável:

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
powershell -ExecutionPolicy Bypass -File build.ps1 -Install
```

O `-Install` fecha o app em execução, troca a pasta instalada e reabre. Ele
precisa de uma política de execução que permita scripts locais (o arquivo não é
assinado).

Antes de abrir uma contribuição, os três gates precisam passar: ruff, mypy e
pytest com o piso de cobertura. O CI repete tudo em Python 3.12 e 3.14.

## Testes

- Todo teste roda com `MESADOCK_NO_DESKTOP=1` e um `MESADOCK_HOME` temporário
  (fixture `home`): **nunca** aponte um teste para a área de trabalho real nem
  para `%APPDATA%`.
- Testes de interface usam Tk de verdade. No CI alguns podem ser pulados se o Tk
  não inicializar; a fixture de Tk já tenta de novo nos erros conhecidos dos
  runners.
- Prefira testar a lógica em `core/` a simular janelas. Para geometria, use
  monitores falsos (veja `tests/test_ui_smoke.py`) em vez de depender da tela da
  máquina.
- Se o teste precisar do app rodando, use um `MESADOCK_HOME` novo: o mutex de
  instância única é por sessão do Windows, então dois apps não convivem.

## Estilo

- Linha de até 120 colunas; o ruff cobre `E`, `W`, `F`, `I`, `B` e `UP`.
- Comentários e docstrings em inglês no código; READMEs em português e inglês
  (`README.md` e `README.en.md`) e CHANGELOG em português.
- Nada de dependência nova sem necessidade: o exe é onedir e cada pacote
  aumenta o zip.
- O CLI nunca deve iniciar o Tk nem abrir o store de um app em execução por
  conta própria; use o handshake (`core/ipc.py` + `app_boot`). Veja a
  ARCHITECTURE para o motivo.

## Commits e pull requests

- Assunto curto no imperativo, dizendo o que muda (ex.: "Docks voltam para a
  tela principal quando a posicao salva e de um monitor ausente"). O corpo
  explica o porquê e o efeito visível.
- Um assunto por commit quando der; correções e documentação podem ir juntas se
  forem do mesmo trabalho.
- Descreva no PR como testou: comandos, cenários de monitor, se gerou o exe.
- Atualize o `CHANGELOG.md` em `[Não lançado]` quando o comportamento mudar.
- Suba junto o teste que prova a correção, quando houver como.

## Dados pessoais e segurança

- Nunca inclua no repositório `%APPDATA%\MesaDock`, `store.db`, backups,
  atalhos de clientes ou logs reais.
- Ao pedir ajuda a ferramentas ou agentes externos, envie só código e dados
  sintéticos; nada de `.env`, bancos ou capturas da tela do usuário.
- O app não faz requisições de rede. Uma contribuição que adicione rede, conta
  ou telemetria precisa ser discutida antes.

## Dúvidas de arquitetura

Os pontos que mais confundem estão documentados na [ARCHITECTURE](ARCHITECTURE.md):

- por que a memória da dock é `monitor` + `offset` e não só um pixel;
- por que o CLI fala com a bandeja por mensagem **e** arquivo de reserva;
- por que a instalação troca a pasta inteira em vez de arquivos soltos;
- por que a UI ainda não está no gate de tipos.
