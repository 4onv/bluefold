#!/bin/sh
# Invoked by wsl.exe via /bin/sh -c, with paths and digests passed as arguments.
set -eu
umask 077
case "$(uname -r)" in *WSL2*|*microsoft-standard*) ;; *) echo "Choose a WSL 2 distribution." >&2; exit 1 ;; esac
[ "$(uname -m)" = "x86_64" ] || { echo "An x86-64 WSL distribution is required." >&2; exit 1; }
source_file=$(wslpath -u "$1")
base="$HOME/.local/share/bluefold"
target="$base/runtime-$2"
mkdir -p "$base"
if [ ! -x "$target/bin/python3" ]; then
  work=$(mktemp -d "$base/.unpacking-XXXXXXXX")
  trap 'rm -rf -- "$work"' EXIT
  cp "$source_file" "$work/runtime.tgz"
  [ "$(sha256sum < "$work/runtime.tgz" | cut -d' ' -f1)" = "$2" ] || exit 1
  mkdir "$work/runtime"
  tar -xzf "$work/runtime.tgz" -C "$work/runtime"
  mv -T "$work/runtime" "$target"
  rm -rf -- "$work"
  trap - EXIT
fi
export PATH="$target/bin:$HOME/.local/bin:$PATH"
cd "$HOME"
if [ "$#" = 6 ]; then
  # Load the verified wheel from Windows, keeping detached workers on Linux storage.
  wheel=$(wslpath -u "$4")
  exec "$target/bin/python3" -I -B -u -X utf8 -c "$3" "$wheel" "$5" "$6" "$base"
fi
[ "$#" = 2 ] || exit 1
exec "$target/bin/python3" -I -B -u -X utf8 -m bluefold.desktop
