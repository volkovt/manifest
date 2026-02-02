#!/usr/bin/env bash
set -euo pipefail

# ==============================
# Config
# ==============================
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MANIFEST_PATH="${1:-$SCRIPT_DIR/manifesto.md}"
OUT_DIR="${2:-$SCRIPT_DIR/project_out}"

echo "📦 Restore from manifesto"
echo " - Script dir : $SCRIPT_DIR"
echo " - Manifest   : $MANIFEST_PATH"
echo " - Output dir : $OUT_DIR"
echo

if [[ ! -f "$MANIFEST_PATH" ]]; then
  echo "❌ ERRO: manifesto.md não encontrado."
  echo "   Informe o caminho ou deixe manifesto.md ao lado do script."
  exit 1
fi

mkdir -p "$OUT_DIR"

# Normaliza CRLF -> LF em memória (sem alterar arquivo original)
# e extrai: Rel + conteúdo do bloco de código
#
# Formato esperado por seção (padrão do seu manifesto):
# ## f-xxxx
# **Path:** `...`
# **Rel:** `some/rel/path.py`
#
# ```
# ...conteúdo...
# ```
#
# Observações:
# - Se o conteúdo for "[IGNORED] ..." também será restaurado (como texto).
# - O script não depende do Índice; ele usa as seções, que são a fonte de verdade.
#
awk -v OUT="$OUT_DIR" '
function ltrim(s){ sub(/^[ \t\r\n]+/, "", s); return s }
function rtrim(s){ sub(/[ \t\r\n]+$/, "", s); return s }
function trim(s){ return rtrim(ltrim(s)) }

BEGIN {
  in_code = 0
  have_rel = 0
  rel = ""
  buf = ""
  files = 0
  wrote = 0
}

# remove CR no fim
{ sub(/\r$/, "", $0) }

# Captura **Rel:** `...`
/^\*\*Rel:\*\*/ {
  # extrai tudo entre crases
  if (match($0, /`[^`]+`/)) {
    rel = substr($0, RSTART+1, RLENGTH-2)
    rel = trim(rel)
    have_rel = (rel != "")
  }
  next
}

# Detecta início do bloco
/^```[a-zA-Z0-9_-]*$/ {
  if (!in_code) {
    in_code = 1
    buf = ""
  } else {
    # fim do bloco
    in_code = 0

    if (have_rel) {
      files++

      # monta caminho final
      out_path = OUT "/" rel

      # cria diretório pai
      dir = out_path
      sub(/\/[^\/]+$/, "", dir)
      if (dir != out_path) {
        system("mkdir -p \"" dir "\"")
      } else {
        # arquivo no root
        system("mkdir -p \"" OUT "\"")
      }

      # escreve arquivo (sobrescreve para garantir replay fiel do manifesto)
      # (se quiser não sobrescrever, posso te mandar variante)
      f = out_path
      # abre/limpa arquivo
      close(f)
      print buf > f
      close(f)

      wrote++
      have_rel = 0
      rel = ""
      buf = ""
    }
  }
  next
}

# Coleta conteúdo do bloco
{
  if (in_code) {
    buf = buf $0 "\n"
  }
}

END {
  print "✅ Seções processadas (com Rel encontrado): " wrote
  print "📄 Arquivos restaurados: " wrote
  if (wrote == 0) {
    print "⚠️ Nenhum arquivo foi restaurado. Verifique se o manifesto possui seções com **Rel:** e blocos ```."
    exit 2
  }
}
' "$MANIFEST_PATH"

echo
echo "🎉 Restore concluído!"
echo "📁 Projeto recriado em: $OUT_DIR"
echo
echo "Dicas:"
echo " - Compare com seu manifesto e valide se a árvore bate."
echo " - Se tiver requirements.txt no manifesto, ele também será restaurado."
