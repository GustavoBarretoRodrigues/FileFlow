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
