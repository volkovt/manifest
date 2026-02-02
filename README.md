# Manifesto Neon Hex — Fase 9 (inclui Fase 8)

## Inclui tudo da Fase 8 e adiciona:
1) **Explain Exclusion (por que foi excluído?)**
   - Ao selecionar um item na árvore, a UI mostra o motivo:
     - match em exclude (SQLite / gitignore) + pattern
     - ou "não casa com includes" + exemplos
2) **Adicionar aos ignores em massa**
   - Seleção múltipla na árvore → menu "Adicionar seleção aos ignores…"
   - Abre o dialog Ignores já com lista de patterns (1 por linha) e botão "Adicionar em massa"

## Bugfixes
- Corrige warning de disconnect do `itemChanged` (não desconecta mais).
- Protege contra eventos de `itemChanged` durante render (flag `_rendering`).
- Botão "Adicionar" no Ignores executa em worker e recarrega a tabela.

## Rodar
`run_phase_9.bat` ou `python -m app.main`


## Garantia de UI não travar
- Toda operação que pode travar (repo scan, leitura/gravação de manifesto, SQLite e leitura do .gitignore) roda em `Worker` (QThreadPool).
- O main thread só faz UI (signals/slots).
