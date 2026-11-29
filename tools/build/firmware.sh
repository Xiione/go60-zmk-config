#!/usr/bin/env bash
set -euo pipefail
script=/config/tools/build/firmware.sh
cache=/daily
if [[ ${1:-} == --board ]]; then
    board=$2
    read -r -a nix_flags <<< "$cmakeFlags"
    flags=()
    for flag in "${nix_flags[@]}"; do
        case "$flag" in
            -DKEYMAP_FILE=*) flags+=("-DKEYMAP_FILE=/config/config/$board.keymap") ;;
            -DEXTRA_CONF_FILE=*) flags+=("-DEXTRA_CONF_FILE=/config/config/$board.conf") ;;
            *) flags+=("$flag") ;;
        esac
    done
    key=$(printf '%s\n' "$src" "$nativeBuildInputs" "${flags[@]}" | sha256sum | cut -c1-24)
    tree="$cache/$board/$key"
    mkdir -p "$tree"
    export CCACHE_DIR="$cache/objects" CCACHE_MAXSIZE=1G
    fingerprint() {
        python /config/tools/build/inputs.py "$board" "$tree/zephyr/zephyr.dts.d"
    }
    inputs=$(fingerprint)
    if [[ ! -f "$tree/build.ninja" || ! -f "$tree/inputs" || $(cat "$tree/inputs") != "$inputs" ]]; then
        # An interrupted reconfiguration must be retried even after reverting an edit.
        : > "$tree/inputs"
        cmake -S "$src/app" -B "$tree" -G Ninja "${flags[@]}" \
            "-DUSER_CACHE_DIR=$cache/zephyr" \
            "-DCMAKE_C_COMPILER_LAUNCHER=$cache/ccache/bin/ccache" \
            "-DCMAKE_CXX_COMPILER_LAUNCHER=$cache/ccache/bin/ccache"
        inputs=$(fingerprint)
    fi
    export CCACHE_STATSLOG="$tree/ccache.log"
    : > "$CCACHE_STATSLOG"
    cmake --build "$tree" --parallel "${ZMK_BUILD_JOBS:-4}"
    if [[ -s "$CCACHE_STATSLOG" ]]; then
        "$cache/ccache/bin/ccache" --show-log-stats
    fi
    printf '%s\n' "$inputs" > "$tree/inputs"
    ln -sfn "$tree" "$cache/$board/current"
    exit
fi

mkdir -p "$cache"
cd /src
url="https://github.com/$1"
if [[ $(git remote get-url origin) != "$url" || ! $2 =~ ^[0-9a-f]{40}$ ]] || ! git cat-file -e "$2^{commit}" 2>/dev/null; then
    git fetch "$url" "$2"
    revision=$(git rev-parse FETCH_HEAD)
    git remote set-url origin "$url"
else
    revision=$2
fi
git checkout -q --detach "$revision"
nix-build -E '(import /src/nix/pinned-nixpkgs.nix {}).ccache' -o "$cache/ccache" >/dev/null
for board in go60_lh go60_rh; do
    echo "Building $board"
    nix-shell /config/config --arg firmware 'import /src/default.nix {}' --argstr board "$board" \
        --run "bash $script --board $board"
done
artifact=$(mktemp /config/.go60.uf2.XXXXXX)
trap 'unlink "$artifact" 2>/dev/null || true' EXIT
cat "$cache"/go60_{lh,rh}/current/zephyr/zmk.uf2 > "$artifact"
chmod 644 "$artifact"
chown "$3:$4" "$artifact"
mv -f "$artifact" /config/go60.uf2
