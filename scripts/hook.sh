#!/bin/sh
# search-once's hooks, by Claude Code's documented pattern for plugin dependencies: install them into the plugin's data
# folder (${CLAUDE_PLUGIN_DATA}) whenever deps/requirements.lock differs from the installed copy. Needs only sh, curl
# and tar; no Python, no sudo, nothing outside the data folder.
#   hook.sh status            SessionStart (sync): one line while the tools are not ready; silent when they are.
#   hook.sh install           SessionStart (async): the install, when the lock changed or nothing is installed.
#   hook.sh run <script> ...  runs a plugin script with the installed Python; quiet (exit 0) when not installed yet.
root=${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}
data=${CLAUDE_PLUGIN_DATA:-}
lock="$root/deps/requirements.lock"
# Windows (Git Bash, which Claude Code uses for hooks and its Bash tool there): uv.exe, and the venv keeps Scripts\.
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) exe=.exe; python="$data/venv/Scripts/python.exe" ;;
  *) exe=""; python="$data/venv/bin/python" ;;
esac
uv="$data/bin/uv$exe"

[ -n "$data" ] || { [ "$1" = install ] && echo "search-once: CLAUDE_PLUGIN_DATA is not set; run this from Claude Code"; exit 0; }

ready() {
  [ -x "$python" ] && cmp -s "$lock" "$data/requirements.lock"
}

uv_target() {
  case "$(uname -m)" in arm64|aarch64) arch=aarch64 ;; x86_64|amd64) arch=x86_64 ;; *) return 1 ;; esac
  case "$(uname -s)" in
    Darwin) echo "$arch-apple-darwin" ;;
    Linux) echo "$arch-unknown-linux-gnu" ;;
    MINGW*|MSYS*|CYGWIN*) echo "$arch-pc-windows-msvc" ;;
    *) return 1 ;;
  esac
}

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then shasum -a 256 "$1" | cut -d' ' -f1; else sha256sum "$1" | cut -d' ' -f1; fi
}

get_uv() {
  version=$(sed -n 's/^version //p' "$root/deps/uv.txt")
  if [ -x "$uv" ] && [ "$(cat "$data/bin/uv.version" 2>/dev/null)" = "$version" ]; then return 0; fi
  target=$(uv_target) || { echo "no uv release for $(uname -s) $(uname -m)"; return 1; }
  want=$(sed -n "s/^$target //p" "$root/deps/uv.txt")
  case "$target" in *windows*) archive=uv.zip ;; *) archive=uv.tar.gz ;; esac
  rm -rf "$data/tmp"
  mkdir -p "$data/bin" "$data/tmp"
  curl -fsSL --proto =https -o "$data/tmp/$archive" \
    "https://github.com/astral-sh/uv/releases/download/$version/uv-$target.${archive#uv.}" || { echo "uv download failed"; return 1; }
  if [ "$(sha256_of "$data/tmp/$archive")" != "$want" ]; then
    echo "refused: the uv download is not the tested file (sha256 differs)"
    rm -rf "$data/tmp"
    return 1
  fi
  if [ "$archive" = uv.zip ]; then
    if command -v unzip >/dev/null 2>&1; then
      unzip -o -q "$data/tmp/uv.zip" -d "$data/tmp/uv-$target"
    else
      powershell.exe -NoProfile -Command "Expand-Archive -Force -LiteralPath '$(cygpath -w "$data/tmp/uv.zip")' -DestinationPath '$(cygpath -w "$data/tmp/uv-$target")'"
    fi
  else
    tar -xzf "$data/tmp/uv.tar.gz" -C "$data/tmp"
  fi
  mv "$data/tmp/uv-$target/uv$exe" "$uv" && echo "$version" > "$data/bin/uv.version" || { echo "uv unpack failed"; rm -rf "$data/tmp"; return 1; }
  rm -rf "$data/tmp"
}

install() {
  ready && return 0
  mkdir -p "$data"
  # Only ever delete in search-once's own data folder: it holds the marker, or an earlier install's log, or nothing.
  if [ ! -e "$data/.search-once" ] && ! grep -q '^install ' "$data/install.log" 2>/dev/null \
     && [ -n "$(ls -A "$data" 2>/dev/null)" ]; then
    echo "search-once: $data is not empty and is not the plugin's data folder; installing nothing there"; return 0
  fi
  touch "$data/.search-once"
  # One install at a time; a lock older than an hour is from a dead install, taken over by rmdir + mkdir (one winner).
  if ! mkdir "$data/installing" 2>/dev/null; then
    [ -n "$(find "$data/installing" -maxdepth 0 -mmin +60 2>/dev/null)" ] &&
      rmdir "$data/installing" 2>/dev/null && mkdir "$data/installing" 2>/dev/null || return 0
  fi
  trap 'rmdir "$data/installing" 2>/dev/null' EXIT; trap 'exit 1' HUP INT TERM
  want_python=$(sed -n 's/^python //p' "$root/deps/uv.txt")
  {
    echo "install $(date '+%Y-%m-%d %H:%M:%S')"
    get_uv &&  # a venv of the right Python is updated in place, never wiped: another session may be using it
    { [ "$("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)" = "$want_python" ] ||
      UV_PYTHON_INSTALL_DIR="$data/python" UV_CACHE_DIR="$data/cache" UV_PYTHON_PREFERENCE=only-managed \
        "$uv" venv --quiet --clear --python "$want_python" "$data/venv"; } &&
    UV_CACHE_DIR="$data/cache" "$uv" pip install --quiet --python "$python" --exclude-newer 2026-12-05T00:00:00Z \
      --require-hashes -r "$lock" &&
    cp "$lock" "$data/requirements.lock" && echo "done" || echo "failed"
    rm -rf "$data/cache"
  } > "$data/install.log" 2>&1
}

case "$1" in
  status)
    ready && exit 0
    if [ -d "$data/installing" ]; then
      echo "search-once: installing its tools in the background (first session after install or update, a few minutes)."
    elif grep -q '^failed' "$data/install.log" 2>/dev/null; then
      echo "search-once: installing its tools failed; see $data/install.log. It tries again at the next session."
    else
      echo "search-once: its tools install in the background now (first session after install or update, a few minutes)."
    fi ;;
  install) install ;;
  run)
    shift
    [ -x "$python" ] || exit 0
    script="$1"
    shift
    exec "$python" "$root/scripts/$script" "$@" ;;
esac
exit 0
