# File Organizer (MVP)

Organiza arquivos de uma pasta em subpastas por extensão.

## Executar
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
set PYTHONPATH=src
python -m file_organizer.main
```
## Testes
```
pytest
```
## Empacotar (Windows)
```
pip install pyinstaller
pyinstaller --noconsole --name FileOrganizer --paths src src/file_organizer/main.py
```

## Monitoramento em tempo real (Fase 4)
- Ferramentas > Monitoramento de pastas (Ctrl+M): adicione pastas e escolha modo, subpastas e backup.
- Arquivos novos so sao organizados depois de ficarem "parados" (padrao 5 s) e fora de uso;
  temporarios (.crdownload, .tmp...) sao ignorados.
- Cada organizacao automatica entra no Historico (origem "Automatica") e pode ser desfeita.
- Fechar a janela mantem o monitoramento na bandeja (configuravel). Use o icone para abrir ou sair.
- Ferramentas > Configuracoes: iniciar com o Windows (em segundo plano), notificacoes, bandeja.
- Dependencia: `pip install -r requirements.txt` (inclui watchdog).
