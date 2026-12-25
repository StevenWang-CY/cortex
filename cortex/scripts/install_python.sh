#!/usr/bin/env bash
# Puts the locked Python packages into cortex/.venv, for development, for the tests and for a release.
#
# On a Mac with Intel it builds OpenSSL first. `cryptography` has had no wheel for these Macs since
# version 49. Built there without more it takes what Homebrew has: a library that is on nobody else's
# Mac, and made for the macOS of whoever builds. The wheel for Apple silicon brings an OpenSSL within
# itself. This puts the same version into the one for Intel.
# cortex/tests/unit/test_what_an_app_is_made_of.py holds the two together.
set -euo pipefail

OPENSSL_VERSION="4.0.1"
OPENSSL_SHA256="2db3f3a0d6ea4b59e1f094ace2c8cd536dffb87cdc39084c5afa1e6f7f37dd09"
OLDEST_MACOS="14.0"

cd "$(dirname "${BASH_SOURCE[0]}")/../.."

build_openssl() {
    local work
    work="$(mktemp -d)"
    # shellcheck disable=SC2064
    trap "rm -rf '${work}'" RETURN
    curl --fail --silent --show-error --location --retry 3 --output "${work}/openssl.tar.gz" \
        "https://github.com/openssl/openssl/releases/download/openssl-${OPENSSL_VERSION}/openssl-${OPENSSL_VERSION}.tar.gz"
    echo "${OPENSSL_SHA256}  ${work}/openssl.tar.gz" | shasum --algorithm 256 --check --quiet
    tar -xzf "${work}/openssl.tar.gz" -C "${work}"
    (
        cd "${work}/openssl-${OPENSSL_VERSION}"
        # Both folders end up in the library, which looks into them on every Mac that it runs on. So
        # neither may be one that somebody could write to, and none may name whoever has built it.
        ./Configure darwin64-x86_64 --prefix=/openssl --openssldir=/private/etc/ssl --libdir=lib \
            no-shared no-module no-tests no-apps no-docs no-comp no-zlib no-sm2-precomp no-atexit \
            "-mmacosx-version-min=${OLDEST_MACOS}"
        make -j"$(sysctl -n hw.ncpu)" build_libs
        make DESTDIR="${1}.part" install_dev
    ) >"${work}/log.txt" 2>&1 || { tail -40 "${work}/log.txt" >&2; return 1; }
    mv "${1}.part" "${1}"
}

if [ "$(uname -m)" = "x86_64" ]; then
    built="${HOME}/.cache/cortex/openssl-${OPENSSL_VERSION}-for-macos-${OLDEST_MACOS}"
    if [ ! -d "${built}" ]; then
        echo "→ Building OpenSSL ${OPENSSL_VERSION}"
        mkdir -p "$(dirname "${built}")"
        rm -rf "${built}.part"
        build_openssl "${built}"
    fi
    export OPENSSL_DIR="${built}/openssl" OPENSSL_STATIC=1
    export MACOSX_DEPLOYMENT_TARGET="${OLDEST_MACOS}"
    # Rust writes the path of each source file into what it builds.
    export RUSTFLAGS="--remap-path-prefix=${HOME}=/home ${RUSTFLAGS:-}"
fi

exec uv sync --project cortex --locked --extra dev "$@"
