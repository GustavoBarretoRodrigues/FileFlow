# FileFlow

Organiza arquivos automaticamente (por extensão, categoria ou regras), com histórico, desfazer,
backup e monitoramento de pastas em tempo real. Windows, 100% offline.

O código-fonte usa o pacote interno `file_organizer` (nome histórico do projeto); o produto é **FileFlow**.

## Desenvolvimento
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .
python -m file_organizer.main
pytest
```

## Funcionalidades
- Organização por extensão, por categoria (com subpastas por extensão opcionais) e por regras
  (conectivos E, OU, Não e Se Não por linha; destino relativo ou absoluto)
- Tema claro/escuro, prévia com **Simular** e **Organizar agora**
- Subpastas, filtros e simulação ("Simular apenas")
- Histórico de execuções e desfazer, com backup opcional antes de mover
- Monitoramento em tempo real (Watchdog), bandeja do sistema e início com o Windows
- Autoteste do executável: `FileFlow.exe --selftest --selftest-out resultado.txt`

## Gerar o instalador
Veja [BUILD.md](BUILD.md). Resumo: `packaging\build.bat`.

## Estrutura
```
assets/        ícone (.ico/.png) e arte-fonte
packaging/     spec do PyInstaller, script do Inno Setup, build.ps1
src/file_organizer/   domain · application · infrastructure · presentation
tests/         unit · integration
```
