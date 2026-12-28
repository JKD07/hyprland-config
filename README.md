# Hyprland desktop backup

Hyprland Lua settings, Kitty/Wofi/Waybar/SwayNC configs, and source for HyprCtrl, MemePick, ClipSearch, CopyShot, ScreenSave, and the desktop Todo app. No installed programs, live clipboard history, memes, screenshots, notification history, Todo data, account credentials, or personal wallpaper and sounds. Cloning doesn't install anything or continuously back up changes.

## Set up on another machine

1. Install Hyprland with [Lua config support](https://wiki.hypr.land/Configuring/Start/), plus the apps you want. Accept the GitHub invitation, then clone or use **Code → Download ZIP** and extract it.
2. From the downloaded directory, run the commands below. Back up or move any existing destination first. The commands refuse to copy anything if any destination already exists, including symlinks.

   ```sh
   (
     set -e
     config_home=${XDG_CONFIG_HOME:-$HOME/.config}
     for app in hypr kitty wofi waybar swaync; do
       if [ -e "$config_home/$app" ] || [ -L "$config_home/$app" ]; then
         printf 'Move your existing config aside first: %s\n' "$config_home/$app" >&2
         exit 1
       fi
     done
     mkdir -p "$config_home"
     mkdir "$config_home/hypr"
     cp -R hyprland.lua hyprlock.conf hyprpaper.conf modules scripts apps "$config_home/hypr/"
     cp -R config/kitty config/wofi config/waybar config/swaync "$config_home/"
   )
   ```

3. Check `modules/input.lua` (Swedish keyboard), `modules/binds.lua` (Alt is the main modifier), and `modules/monitors.lua` (auto-detects displays). Start a new Hyprland session. Alt+Q opens Kitty, Alt+Space opens Wofi, and Alt+R starts or reloads Waybar.

## Dependencies and optional features

| Feature | What to install or set up |
| --- | --- |
| Terminal and launcher | Kitty, Wofi; GeistMono Nerd Font Mono for the original terminal font. |
| Waybar and notifications | Waybar, `jq`, SwayNotificationCenter (`swaync`), `notify-send`, Font Awesome, Adwaita Sans. The launcher uses system Waybar unless `WAYBAR_BIN` is set. The optional workspace-marker patch and notification-history bridge build scripts are included as source; they aren't run by setup. |
| HyprCtrl (Alt+I / Alt+F9) | Python 3, PyGObject, pycairo, GTK 3, GTK Layer Shell and NetworkManager introspection, BlueZ, `pactl`, `wpctl`, `brightnessctl`, `playerctl`. Copy `fonts/phosphor/Phosphor.ttf` into `~/.local/share/fonts/` for the icons. Some history actions require the optional SwayNC bridge. |
| MemePick (Alt+M) and ScreenSave (Alt+F8) | Python 3, PyGObject, GTK 3, GTK Layer Shell, GdkPixbuf, and `wl-clipboard`. Put your own memes in `~/Documents/memes`. ScreenSave reads captures in your XDG Pictures directory; no images are bundled. |
| ClipSearch (Alt+Ctrl+V) | Same GTK stack and `wl-clipboard`. Explicitly uncomment its `watch` command in `modules/autostart.lua` if you want to collect clipboard text in memory for the session. Don't enable it if you don't want copied sensitive text recorded. |
| CopyShot (Alt+O / Print) | Same GTK stack, plus Tesseract (English and Swedish data), ImageMagick, `grim`, `slurp`, and Hyprshot for Print bindings. |
| Todo (Alt+T) | Python 3 and PySide6. Local use does not require an account. Configure your own Firebase endpoint and credentials separately if you want sync; no cloud settings or keys are bundled. |
| Other shortcuts | Dolphin, Hyprlock, Hyprpaper, and Voxtype are separate installs. Hyprlock uses a solid background. To use your own wallpaper, edit `hyprpaper.conf` and run Hyprpaper. |

Autostart is **off by default**. Uncomment `require("modules.autostart")` in `hyprland.lua` to start Waybar and SwayNC at login. Clipboard watching and the workspace helper remain separate opt-ins. The workspace helper moves workspaces when docking and starts apps listed in `STARTUP_APPS` (Zen, Kitty, ChatGPT, Obsidian via Flatpak, and Virt Manager); review that list and `PREFERRED_EXTERNAL` before enabling it. The shared Waybar config omits the location-specific prayer widget and machine-specific display settings.
