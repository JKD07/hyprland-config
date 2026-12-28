#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
config_home=${XDG_CONFIG_HOME:-$HOME/.config}
mkdir -p -- "$config_home"
backup=$(mktemp -d -- "$config_home/hyprland-backup.XXXXXXXX")
staged=$backup/staged
printf 'Backup location: %s\n' "$backup"

# Prepare the entire bundle before moving any existing settings.
mkdir -p -- "$staged/hypr"
cp -R -- hyprland.lua hyprlock.conf hyprpaper.conf modules scripts apps "$staged/hypr/"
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
printf 'Installed Hyprland, Kitty, Wofi, Waybar, and SwayNC configs. Existing configs, if any, are in %s\n' "$backup"
printf 'Log out and select Hyprland at the login screen.\n'
