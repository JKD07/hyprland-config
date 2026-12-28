# Hyprland desktop backup

Hyprland Lua settings, Kitty/Wofi/Waybar/SwayNC configs, the shared samurai wallpaper, licensed desktop fonts, and source for HyprCtrl, MemePick, ClipSearch, CopyShot, ScreenSave, and the desktop Todo app. No installed programs, live clipboard history, memes, screenshots, notification history, Todo data, account credentials, or personal sounds. Cloning doesn't install anything or continuously back up changes.

## Set up on another machine

1. Install Hyprland with [Lua config support](https://wiki.hypr.land/Configuring/Start/), plus the apps you want. Accept the GitHub invitation, then clone or use **Code → Download ZIP** and extract it.
   On Fedora, install the wallpaper and lock-screen utilities and Waybar's icon font:

   ```sh
   sudo dnf install hyprpaper hyprlock fontawesome4-fonts
   ```

2. From the extracted folder, open a terminal and run:

   ```sh
   bash install.sh
   ```

   The installer replaces the Hyprland, Kitty, Wofi, Waybar, and SwayNC configs and prints the backup folder. It also makes the bundled GeistMono Nerd Font Mono, Adwaita Sans, JetBrains Mono and Phosphor fonts available to your user. Running it again makes a new backup. It does not install packages or touch Plasma settings. To undo, move the new config folders aside and restore the originals from the backup folder. Remove the `hyprland-config` symlink in your user fonts directory if you no longer want the bundled fonts.

3. Check `modules/input.lua` (Swedish keyboard), `modules/binds.lua` (Alt is the main modifier), and `modules/monitors.lua` (auto-detects displays). Start a new Hyprland session to load the wallpaper. Alt+Q opens Kitty, Alt+Space opens Wofi, Alt+R starts or reloads Waybar, and Alt+F10 locks the screen.

## Dependencies and optional features

| Feature | What to install or set up |
| --- | --- |
| Terminal and launcher | Kitty and Wofi. |
| Waybar and notifications | Waybar, `jq`, SwayNotificationCenter (`swaync`), `notify-send`, and Font Awesome. The launcher uses system Waybar unless `WAYBAR_BIN` is set. The optional workspace-marker patch and notification-history bridge build scripts are included as source; they aren't run by setup. |
| HyprCtrl (Alt+I / Alt+F9) | Python 3, PyGObject, pycairo, GTK 3, GTK Layer Shell and NetworkManager introspection, BlueZ, `pactl`, `wpctl`, `brightnessctl`, `playerctl`. Some history actions require the optional SwayNC bridge. |
| MemePick (Alt+M) and ScreenSave (Alt+F8) | Python 3, PyGObject, GTK 3, GTK Layer Shell, GdkPixbuf, and `wl-clipboard`. Put your own memes in `~/Documents/memes`. ScreenSave reads captures in your XDG Pictures directory; no images are bundled. |
| ClipSearch (Alt+Ctrl+V) | Same GTK stack and `wl-clipboard`. Explicitly uncomment its `watch` command in `modules/autostart.lua` if you want to collect clipboard text in memory for the session. Don't enable it if you don't want copied sensitive text recorded. |
| CopyShot (Alt+O / Print) | Same GTK stack, plus Tesseract (English and Swedish data), ImageMagick, `grim`, `slurp`, and Hyprshot for Print bindings. |
| Todo (Alt+T) | Python 3 and PySide6. Local use does not require an account. Configure your own Firebase endpoint and credentials separately if you want sync; no cloud settings or keys are bundled. |
| Other shortcuts | Dolphin and Voxtype are separate installs. |

Hyprpaper starts at login if installed. Waybar and SwayNC autostart is **off by default**; uncomment `require("modules.autostart")` in `hyprland.lua` to enable it. Clipboard watching and the workspace helper remain separate opt-ins. The workspace helper moves workspaces when docking and starts apps listed in `STARTUP_APPS` (Zen, Kitty, ChatGPT, Obsidian via Flatpak, and Virt Manager); review that list and `PREFERRED_EXTERNAL` before enabling it. The shared Waybar config omits the location-specific prayer widget and machine-specific display settings.
