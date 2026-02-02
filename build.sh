#!/usr/bin/env bash
set -Eeuo pipefail

# ============================================================
# Manifesto Neon Hex - Bundle Builder
# - Supports: Nuitka / PyInstaller / both
# - Auto-installs selected tool if missing
# - Logs every important step
# ============================================================

# ---------- logging ----------
ts() { date +"%Y-%m-%d %H:%M:%S"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

find_project_root() {
  local d="$SCRIPT_DIR"
  while true; do
    if [[ -f "$d/app/main.py" ]]; then
      echo "$d"
      return 0
    fi
    local parent
    parent="$(cd "$d/.." && pwd)"
    if [[ "$parent" == "$d" ]]; then
      return 1
    fi
    d="$parent"
  done
}

PROJECT_ROOT="$(find_project_root || true)"
if [[ -z "${PROJECT_ROOT:-}" ]]; then
  echo "ERRO: não encontrei app/main.py subindo a partir de: $SCRIPT_DIR"
  echo "Dica: coloque este script dentro do repo (ex: repo/tools/build_bundle.sh)."
  exit 2
fi

cd "$PROJECT_ROOT"

BUILD_DIR="${PROJECT_ROOT}/build"
DIST_DIR="${PROJECT_ROOT}/dist"
LOG_DIR="${BUILD_DIR}/logs"
mkdir -p "$LOG_DIR" "$DIST_DIR"

LOG_FILE="${LOG_DIR}/bundle_$(date +%Y%m%d_%H%M%S).log"

log() {
  # shellcheck disable=SC2129
  echo "[$(ts)] $*" | tee -a "$LOG_FILE"
}

die() {
  log "FATAL: $*"
  exit 1
}

on_error() {
  local exit_code=$?
  log "ERRO: comando falhou (exit=$exit_code). Linha: ${BASH_LINENO[0]} | cmd: ${BASH_COMMAND}"
  log "Veja o log: $LOG_FILE"
  exit "$exit_code"
}
trap on_error ERR

# ---------- args ----------
TOOL="both"            # nuitka|pyinstaller|both
MODE="onedir"          # onedir|onefile  (PyInstaller: onedir default for perf)
CLEAN="1"              # 1=clean build/dist tool outputs
PYTHON_BIN=""          # optional
APP_NAME="manifesto"   # output base name

usage() {
  cat <<EOF
Uso:
  ./build_bundle.sh [--tool nuitka|pyinstaller|both] [--mode onedir|onefile] [--no-clean] [--python /path/to/python] [--name appname]

Exemplos:
  ./build_bundle.sh --tool pyinstaller --mode onedir
  ./build_bundle.sh --tool nuitka
  ./build_bundle.sh --tool both
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tool) TOOL="${2:-}"; shift 2;;
    --mode) MODE="${2:-}"; shift 2;;
    --no-clean) CLEAN="0"; shift 1;;
    --python) PYTHON_BIN="${2:-}"; shift 2;;
    --name) APP_NAME="${2:-}"; shift 2;;
    -h|--help) usage; exit 0;;
    *) die "Argumento desconhecido: $1";;
  esac
done

case "$TOOL" in
  nuitka|pyinstaller|both) ;;
  *) die "--tool inválido: $TOOL (use nuitka|pyinstaller|both)";;
esac

case "$MODE" in
  onedir|onefile) ;;
  *) die "--mode inválido: $MODE (use onedir|onefile)";;
esac

ENTRYPOINT="${PROJECT_ROOT}/app/main.py"
[[ -f "$ENTRYPOINT" ]] || die "Entrypoint não encontrado: $ENTRYPOINT"

# ---------- python / venv ----------
pick_python() {
  if [[ -n "${PYTHON_BIN:-}" ]]; then
    echo "$PYTHON_BIN"
    return 0
  fi
  if [[ -x "${PROJECT_ROOT}/.venv/bin/python" ]]; then
    echo "${PROJECT_ROOT}/.venv/bin/python"
    return 0
  fi
  if command -v python3 >/dev/null 2>&1; then
    echo "python3"
    return 0
  fi
  if command -v python >/dev/null 2>&1; then
    echo "python"
    return 0
  fi
  return 1
}

PY="$(pick_python || true)"
[[ -n "${PY:-}" ]] || die "Python não encontrado. Use --python ou crie uma venv (recomendado)."

log "Projeto: $PROJECT_ROOT"
log "Python: $PY"
log "Tool: $TOOL | Mode: $MODE | Clean: $CLEAN"
log "Log: $LOG_FILE"

# ---------- helpers ----------
py_exec() { "$PY" -c "$1"; }

ensure_pip() {
  log "Verificando pip..."
  "$PY" -m pip --version >/dev/null 2>&1 || die "pip não disponível nesse Python."
  log "pip OK."
}

pip_install() {
  # Args: packages...
  log "Instalando dependências: $*"
  "$PY" -m pip install -U $* 2>&1 | tee -a "$LOG_FILE"
}

ensure_package_import() {
  # Args: import_name, pip_name
  local import_name="$1"
  local pip_name="$2"
  if py_exec "import ${import_name}" >/dev/null 2>&1; then
    log "Dependência OK: ${pip_name} (import ${import_name})"
  else
    log "Dependência ausente: ${pip_name}. Instalando..."
    pip_install "${pip_name}"
    py_exec "import ${import_name}" >/dev/null 2>&1 || die "Falha ao importar ${import_name} após instalar ${pip_name}"
  fi
}

maybe_install_requirements() {
  if [[ -f "${PROJECT_ROOT}/requirements.txt" ]]; then
    log "requirements.txt encontrado. Garantindo dependências do projeto..."
    "$PY" -m pip install -r "${PROJECT_ROOT}/requirements.txt" 2>&1 | tee -a "$LOG_FILE"
  else
    log "requirements.txt não encontrado. Pulando instalação do projeto."
  fi
}

clean_outputs() {
  log "Limpando outputs antigos..."
  rm -rf "${BUILD_DIR}/pyinstaller" "${BUILD_DIR}/nuitka" \
         "${PROJECT_ROOT}/build" "${PROJECT_ROOT}/.build" \
         "${PROJECT_ROOT}/__pycache__" 2>/dev/null || true
  rm -rf "${PROJECT_ROOT}/dist" 2>/dev/null || true
  mkdir -p "$LOG_DIR" "$DIST_DIR"
  log "Clean OK."
}

# ============================================================
# PyInstaller build (optimized for startup: onedir by default)
# ============================================================
build_pyinstaller() {
  log "=== PYINSTALLER: preparando ==="

  ensure_package_import "PyInstaller" "pyinstaller"

  # (re)install project deps (QtPy/PySide6 etc.)
  maybe_install_requirements

  local outdir="${DIST_DIR}/pyinstaller_${MODE}"
  mkdir -p "$outdir"

  # Data files: seu QSS é lido via path relativo em runtime; no frozen isso pode quebrar.
  # Aqui incluímos para pelo menos você já ter empacotado.
  # Se no seu código você usa Path(__file__).resolve().parents[...] isso tende a falhar no onefile.
  # Em onedir é mais previsível.
  local qss_rel="app/adapters/ui_qt/qss"
  local qss_file_rel="${qss_rel}/neon.qss"
  local qss_file_abs="${PROJECT_ROOT}/${qss_file_rel}"
  local qss_dir_abs="${PROJECT_ROOT}/${qss_rel}"
  local add_data_args=()
  # IMPORTANT: use ABSOLUTE src paths so the generated .spec does NOT resolve them relative to --specpath
  if [[ -d "$qss_dir_abs" ]]; then

    # Formato: SRC:DEST (Linux/macOS) / SRC;DEST (Windows)
    local sep=":"
    case "$(uname -s | tr '[:upper:]' '[:lower:]')" in
      mingw*|msys*|cygwin*) sep=";";;
    esac
    # Copy the whole qss folder (future-proof for more themes/assets)
    add_data_args+=( "--add-data" "$(winpath "${qss_dir_abs}")${sep}app/adapters/ui_qt/qss" )
  elif [[ -f "$qss_file_abs" ]]; then
    # fallback: at least the file
    local sep=":"
    case "$(uname -s | tr '[:upper:]' '[:lower:]')" in
      mingw*|msys*|cygwin*) sep=";";;
    esac
    add_data_args+=( "--add-data" "$(winpath "${qss_file_abs}")${sep}app/adapters/ui_qt/qss" )
  fi

  local mode_args=()
  if [[ "$MODE" == "onefile" ]]; then
    mode_args+=( "--onefile" )
  else
    mode_args+=( "--onedir" )
  fi

  log "=== PYINSTALLER: build (${MODE}) ==="
  log "Saída: $outdir"

  # Flags focadas em performance e reprodutibilidade:
  # --clean reduz lixo incremental
  # --noconfirm evita prompts
  # --noupx evita overhead do UPX (muitas vezes melhora tempo de build e evita falsos positivos)
  "$PY" -m PyInstaller \
    --noconfirm \
    --clean \
    --name "${APP_NAME}_pyi" \
    --distpath "$outdir" \
    --workpath "${BUILD_DIR}/pyinstaller_work" \
    --specpath "${BUILD_DIR}/pyinstaller_spec" \
    --noupx \
    "${add_data_args[@]}" \
    "${mode_args[@]}" \
    "$ENTRYPOINT" 2>&1 | tee -a "$LOG_FILE"

  log "PYINSTALLER OK. Pasta gerada: $outdir"
}

# ============================================================
# Nuitka build (standalone optimized; PySide6 plugin enabled)
# ============================================================
build_nuitka() {
  log "=== NUITKA: preparando ==="

  ensure_package_import "nuitka" "nuitka"
  maybe_install_requirements

  local outdir="${DIST_DIR}/nuitka_standalone"
  mkdir -p "$outdir"

  local qss_rel="app/adapters/ui_qt/qss/neon.qss"
  local qss_abs="${PROJECT_ROOT}/${qss_rel}"
  local data_args=()
  if [[ -f "$qss_abs" ]]; then
    data_args+=( "--include-data-file=$(winpath "${qss_abs}")=app/adapters/ui_qt/qss/neon.qss" )
  fi

  # ---------- toolchain detection ----------
  local os
  os="$(uname -s | tr '[:upper:]' '[:lower:]')"

  has_cmd() { command -v "$1" >/dev/null 2>&1; }

  # detect MSVC (cl.exe)
  detect_msvc() {
    # Em muitos casos, cl.exe só aparece quando vc abre o "Developer Command Prompt".
    # Mas alguns setups adicionam no PATH.
    if has_cmd cl; then
      return 0
    fi

    # Tenta localizar via vswhere (se existir)
    if has_cmd vswhere; then
      local vs_path
      vs_path="$(vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>/dev/null || true)"
      if [[ -n "$vs_path" ]]; then
        # Não vamos tentar "ativar" o ambiente automaticamente (é chato/instável em bash),
        # mas registramos que existe Visual Studio instalado.
        return 0
      fi
    fi
    return 1
  }

  # detect clang (clang.exe)
  detect_clang() {
    if has_cmd clang; then
      return 0
    fi
    return 1
  }

  # ---------- Nuitka flags ----------
  local nuitka_flags=(
    "--standalone"
    "--assume-yes-for-downloads"
    "--plugin-enable=pyside6"
    "--output-dir=$outdir"
    "--output-filename=${APP_NAME}_nuitka"
    "--lto=yes"
  )

  # Windows: só usa --clang se houver VS/MSVC disponível (ClangCL)
  if [[ "$os" == mingw* || "$os" == msys* || "$os" == cygwin* ]]; then
    log "Detectado Windows-like shell: $os"

    if detect_msvc; then
      # Se MSVC existe, podemos tentar clangcl se clang existir.
      # Mas mesmo com MSVC, se não tiver clang, melhor não forçar.
      if detect_clang; then
        log "Toolchain OK: MSVC detectado e clang detectado. Ativando --clang."
        nuitka_flags+=( "--clang" )
      else
        log "MSVC detectado, mas clang não encontrado. Compilando sem --clang (MSVC padrão)."
      fi
    else
      log "MSVC/Visual Studio não detectado. Compilando sem --clang."
      log "Dica: para builds mais rápidos/otimizados, instale 'Visual Studio Build Tools' com C++ e rode no 'Developer Command Prompt'."
    fi
  else
    # Linux/macOS: clang costuma existir e funcionar bem
    if detect_clang; then
      log "clang detectado. Ativando --clang."
      nuitka_flags+=( "--clang" )
    else
      log "clang não detectado. Compilando sem --clang."
    fi
  fi

  log "=== NUITKA: build (standalone) ==="
  log "Saída: $outdir"
  log "Flags Nuitka: ${nuitka_flags[*]} ${data_args[*]} $ENTRYPOINT"

  "$PY" -m nuitka \
    "${nuitka_flags[@]}" \
    "${data_args[@]}" \
    "$ENTRYPOINT" 2>&1 | tee -a "$LOG_FILE"

  log "NUITKA OK. Pasta gerada: $outdir"
}


# ---------- main ----------
ensure_pip

if [[ "$CLEAN" == "1" ]]; then
  clean_outputs
else
  log "Clean desabilitado (--no-clean)."
fi

log "Checando ferramentas selecionadas e executando builds..."

case "$TOOL" in
  pyinstaller)
    build_pyinstaller
    ;;
  nuitka)
    build_nuitka
    ;;
  both)
    # Ordem: Nuitka primeiro (geralmente mais “chato”), depois PyInstaller
    build_nuitka
    build_pyinstaller
    ;;
esac

log "=== CONCLUÍDO ==="
log "Dist: $DIST_DIR"
log "Logs: $LOG_FILE"

echo
echo "Build finalizado."
echo "Dist: $DIST_DIR"
echo "Log:  $LOG_FILE"
