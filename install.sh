#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
config_home=${XDG_CONFIG_HOME:-$HOME/.config}
mkdir -p -- "$config_home"
config_home=$(cd -- "$config_home" && pwd -P)
font_dir=${XDG_DATA_HOME:-$HOME/.local/share}/fonts
font_link=$font_dir/hyprland-config
font_target=$config_home/hypr/fonts
mkdir -p -- "$font_dir"
if [[ -e $font_link || -L $font_link ]] && [[ $(readlink -- "$font_link") != "$font_target" ]]; then
    printf 'Font location already in use: %s\n' "$font_link" >&2
    exit 1
fi
backup=$(mktemp -d -- "$config_home/hyprland-backup.XXXXXXXX")
staged=$backup/staged
printf 'Backup location: %s\n' "$backup"

# Prepare the entire bundle before moving any existing settings.
mkdir -p -- "$staged/hypr"
cp -R -- hyprland.lua modules scripts apps assets fonts "$staged/hypr/"
wallpaper=$config_home/hypr/assets/samurai.jpg
for config in hyprpaper.conf hyprlock.conf; do
    template=$(<"$config")
    printf '%s\n' "${template//@WALLPAPER@/"$wallpaper"}" > "$staged/hypr/$config"
done
cp -R -- config/{kitty,wofi,waybar,swaync} "$staged/"

for app in hypr kitty wofi waybar swaync; do
    destination=$config_home/$app
    if [[ -e $destination || -L $destination ]]; then
        mv -T -- "$destination" "$backup/$app"
    fi
    if ! mv -T -- "$staged/$app" "$destination"; then
        if [[ -e $backup/$app || -L $backup/$app ]]; then
            mv -T -- "$backup/$app" "$destination"
        fi
        printf 'Install stopped at %s. Backups and remaining files: %s\n' "$app" "$backup" >&2
        exit 1
    fi
done
rmdir -- "$staged"
if [[ ! -L $font_link ]]; then
    ln -sT -- "$font_target" "$font_link"
fi
if command -v fc-cache >/dev/null; then
    fc-cache -f "$font_dir"
fi
printf 'Installed Hyprland, Kitty, Wofi, Waybar, and SwayNC configs. Existing configs, if any, are in %s\n' "$backup"
printf 'Log out and select Hyprland at the login screen.\n'
