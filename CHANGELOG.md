# Changelog

## 0.9.1 — redesenho da interface

**Funcionalidades**
- Botão **Simular** (antigo "Analisar") só mostra a prévia, sem mover nada; **Organizar agora** executa de verdade.
  O checkbox "Simular apenas" foi removido.
- Regras: conectivo **por linha** (E, OU, Não, Se Não), avaliado da esquerda para a direita. O seletor global
  E/OU foi removido; regras antigas são convertidas automaticamente.
- Regras: botão 📁 para escolher a pasta de destino. O destino pode ser relativo (`Contratos/{ano}`) ou
  completo (`D:\Meus Arquivos\Trabalho\{ano}`).
- Configurações: botão **Abrir pasta** ao lado de **Procurar...** na pasta dos backups.

**Interface**
- Regras em uma única janela (lista à esquerda, editor à direita), um único Salvar/Cancelar.
- Tela inicial com cards (Pasta a organizar, Modo, Pré-visualização) e **Opções avançadas** recolhidas.
- Controles contextuais por modo (um só botão "Editar categorias..." / "Editar regras...").
- Pré-visualização com ícones de tipo de arquivo, caminhos completos e coluna **Regra aplicada**.
- Tema **claro/escuro** (Ferramentas > Tema: automático, claro, escuro) com estilo único para todas as janelas.
- Tooltips em ~0,5 s nos controles; botões e confirmações 100% em português; **Cancelar** só aparece
  durante o processamento; **Organizar agora** / **Salvar** em destaque azul.

**Segurança**
- Destinos absolutos ficam bloqueados para pastas do sistema (Windows, Program Files...) e raiz de disco.
  Caminhos de rede (`\\servidor`) não são aceitos nas regras: use uma letra de unidade.
