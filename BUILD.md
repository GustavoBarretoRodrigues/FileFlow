# Gerando o instalador do FileFlow

Resultado final: `dist-installer\FileFlow-Setup-<versão>.exe` (instalação por usuário, sem pedir administrador).

## 1. Pré-requisitos (uma vez)

| O quê | Onde | Observação |
|---|---|---|
| Windows 10/11, 64 bits | | |
| Python 3.11 ou 3.12, **64 bits** | python.org | marque "Add python.exe to PATH" |
| Inno Setup 6 | jrsoftware.org/isdl.php | instalação padrão (já traz o idioma português do Brasil) |

## 2. Gerar

Na raiz do projeto, dê duplo clique em `packaging\build.bat` ou rode:

```
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Opções: `-SkipTests` (pula o pytest), `-SkipInstaller` (para no executável) e `-Console`
(gera o `.exe` com janela de console, para ver erros de inicialização).

O script faz 6 etapas e para na primeira que falhar:

1. cria `.venv-build` e instala as dependências + PyInstaller
2. roda o `pytest`
3. gera as propriedades do `.exe` (versão, nome) a partir de `__version__`
4. PyInstaller → `dist\FileFlow\FileFlow.exe` (pasta, não arquivo único)
5. **autoteste do executável** → `build\selftest.txt`
6. Inno Setup → `dist-installer\FileFlow-Setup-<versão>.exe`, mostrando tamanho e SHA-256

### O autoteste (etapa 5)

`FileFlow.exe --selftest --selftest-out arquivo.txt` roda dentro do executável empacotado, com dados
temporários (não toca nos seus dados). Saída esperada:

```
FileFlow autoteste
[OK] versao: FileFlow 0.9.1
[OK] recursos: icone e imagens encontrados
[OK] banco de dados: esquema v3
[OK] organizar e desfazer: organizou e desfez 2 arquivos
[OK] watchdog (monitoramento): evento de arquivo recebido
[..] iniciando teste do Qt (se parar aqui, o plugin de plataforma falhou)
[OK] interface Qt: QApplication, temas e janela principal criados; icone com 7 tamanhos
[OK] janela principal: modos, painel avancado e Simular ok (nenhum arquivo movido)
[OK] telas Regras e Configuracoes: abrir, editar e salvar ok
RESULTADO: TUDO OK
```

O autoteste também roda direto do código-fonte, sem gerar instalador (bom para testar as telas rápido):

```
set PYTHONPATH=src
python -m file_organizer.main --selftest --selftest-out resultado.txt
```

Ele existe porque os erros típicos de empacotamento (módulo faltando, ícone fora do pacote, Watchdog
sem o observador do Windows, plugin do Qt ausente) só aparecem no executável, não no código-fonte.

## 3. Checklist de teste do instalador (máquina limpa ou VM, se possível)

- [ ] Instala sem pedir administrador; atalho no Menu Iniciar (e Área de Trabalho, se marcado)
- [ ] O ícone do FileFlow aparece no atalho, na janela, na barra de tarefas e na bandeja
- [ ] Organiza uma pasta de teste (por extensão, categoria e regras); desfaz pelo relatório
- [ ] Monitoramento: adiciona uma pasta, copia arquivos, baixa algo grande no navegador
- [ ] Fechar a janela mantém na bandeja; "Sair" pelo ícone encerra de verdade
- [ ] "Iniciar com o Windows" (instalador ou Configurações): reinicia o PC e confere que abre na bandeja
- [ ] Abrir uma segunda cópia mostra o aviso de "já está em execução"
- [ ] Atualização: com o app aberto, instalar uma versão mais nova por cima (deve pedir para fechar o app)
- [ ] Desinstalar: pergunta se remove os dados; confirma que a pasta e o valor de inicialização somem
- [ ] Se você já usava a versão de desenvolvimento: a pasta `%APPDATA%\FileOrganizer` vira `%APPDATA%\FileFlow`
      automaticamente (histórico, regras e backups continuam funcionando)

## 4. Problemas prováveis e o que fazer

| Sintoma | Causa provável | Solução |
|---|---|---|
| `py`/`python` não reconhecido | Python fora do PATH | reinstale marcando "Add to PATH" |
| `pip` falha ao instalar PySide6 | Python 32 bits ou muito novo | use Python 3.11/3.12 de 64 bits |
| O app abre e fecha sem mensagem | erro na inicialização | gere com `-Console`; veja também `%APPDATA%\FileFlow\fileflow.log` |
| `ModuleNotFoundError` no executável | módulo carregado dinamicamente | acrescente em `hiddenimports` no `FileFlow.spec` e gere de novo |
| Autoteste parou em "iniciando teste do Qt" | plugin de plataforma do Qt ausente | envie o `selftest.txt` e a saída do build |
| `Failed to load Python DLL` | antivírus pôs arquivos em quarentena | restaure/exclua a pasta do app e reinstale |
| SmartScreen: "O Windows protegeu seu PC" | executável sem assinatura digital | normal nesta fase: "Mais informações" → "Executar assim mesmo". A solução definitiva é a assinatura de código |
| Antivírus acusa vírus (falso positivo) | comum em apps PyInstaller | já usamos pasta (não arquivo único) e sem UPX; se persistir, envie ao Microsoft Defender: microsoft.com/wdsi/filesubmission |
| Ícone antigo no atalho/barra | cache de ícones do Windows | reinicie o Explorer (ou o PC) |
| Monitoramento não reage só no app instalado | observador do Watchdog não empacotado | veja a linha `watchdog` do autoteste |
| Inno: `BrazilianPortuguese.isl` não encontrado | Inno Setup incompleto | reinstale o Inno Setup 6 (instalação padrão) |
| Instalador não pede para fechar o app aberto | app aberto era de uma versão sem o mutex | feche manualmente nessa primeira vez |

## 5. Ao pedir ajuda, envie

1. `build\selftest.txt` e as últimas linhas do console do `build.ps1`
2. `%APPDATA%\FileFlow\fileflow.log`
3. versão do Windows (`winver`) e do Python (`python --version`)
4. um print do erro, se houver

## 6. Antes da v1.0 comercial

- Trocar `PUBLISHER` e `COPYRIGHT` em `src/file_organizer/branding.py` (e `MyAppPublisher` no `.iss`)
- Subir a versão em `src/file_organizer/__init__.py` (0.9.0 → 1.0.0); o resto é derivado dela
- Assinar `FileFlow.exe` e o instalador com certificado de assinatura de código
- **Nunca** mudar o `AppId` do `installer.iss` depois da primeira versão publicada
- Texto de licença/termos e política de privacidade (o `.iss` aceita `LicenseFile=`)
