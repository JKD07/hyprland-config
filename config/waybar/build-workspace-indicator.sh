#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 || -e $1 || -L $1 ]]; then
    printf 'Usage: %s NEW_OUTPUT_PATH\n' "$0" >&2
    exit 2
fi
if [[ $(podman info --format '{{.Host.Security.Rootless}}') != true ]]; then
    printf 'This build requires rootless Podman.\n' >&2
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cp -- "$(dirname -- "$0")/workspace-indicator.patch" "$work/"

# Exact source and optional audio dependencies of the installed Copr build.
copr=https://download.copr.fedorainfracloud.org/results/nett00n/hyprland/fedora-44-x86_64
for path in \
    11202625-waybar/waybar-0.15.0-21.fc44.src.rpm \
    11202613-libcava-v0/libcava-v0-0.10.7-13.fc44.x86_64.rpm \
    11202613-libcava-v0/libcava-v0-devel-0.10.7-13.fc44.x86_64.rpm \
    11202594-sndio/sndio-1.11.0-2.fc44.x86_64.rpm \
    11202594-sndio/sndio-devel-1.11.0-2.fc44.x86_64.rpm; do
    curl -fsSL "$copr/$path" -o "$work/${path##*/}"
done
(
    cd -- "$work"
    sha256sum --check <<'SUMS'
120469ba4e3df30e65bf24bdb8ebe59452fa4065ded7fc96b2a7de483ec893c9  waybar-0.15.0-21.fc44.src.rpm
1f0675cd421b6531d26d8853a5d143eca1a93b0ab66f68866b1b1d966b4d24c2  libcava-v0-0.10.7-13.fc44.x86_64.rpm
922cf78ef50635cabc409cf50870df741c8a9303927dae51e3c9b46e11e785b4  libcava-v0-devel-0.10.7-13.fc44.x86_64.rpm
a837d057c991962e615a9adf33d5d6eeb96436dbb6b20e77c244f5060744499e  sndio-1.11.0-2.fc44.x86_64.rpm
09a19ac96146f09a5cfd13b0fcd1ee51cbdb36628d0236f8ad6c9154f3c8f21c  sndio-devel-1.11.0-2.fc44.x86_64.rpm
SUMS
)

image=docker.io/library/fedora@sha256:b189269dfee735c54ebcd3b4e43ff2dc0d4a4b07855468970217c9df57968eb0
podman run --rm --arch amd64 -v "$work:/work:Z" -w /work "$image" bash -euo pipefail -c '
    dnf5 -y --setopt=install_weak_deps=False install cpio patch ./libcava-v0-*.rpm ./sndio-*.rpm
    dnf5 -y --setopt=install_weak_deps=False builddep --srpm waybar-0.15.0-21.fc44.src.rpm
    rpm2cpio waybar-0.15.0-21.fc44.src.rpm | cpio -id
    tar -xf waybar-0.15.0.tar.gz
    cd Waybar-0.15.0
    patch --batch -p1 < ../workspace-indicator.patch
    meson setup build --buildtype=release --wrap-mode=nofallback \
        -Dcava=enabled -Dsndio=enabled -Dpulseaudio=enabled -Dlibnl=enabled
    nice -n 10 meson compile -C build -j 6 waybar
    cp -- build/waybar /work/waybar
'
cp --preserve=mode --update=none-fail -- "$work/waybar" "$1"
sha256sum -- "$1"
