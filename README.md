# Hyprland config

This is a manual backup of the Hyprland Lua config, lock-screen styling, wallpaper settings, and workspace helper. Cloning it doesn't install apps or copy personal files, credentials, or wallpaper images. Local changes to the live config aren't backed up automatically.

## Use on another machine

1. Install Hyprland with [Lua config support](https://wiki.hypr.land/Configuring/Start/). Clone this repo after accepting the GitHub invitation, or use **Code → Download ZIP** and extract it.
2. From the downloaded directory, run the commands below. If you already have a Hyprland config, back it up and move it aside first; `mkdir` deliberately refuses to overwrite an existing directory.

   ```sh
   config_home=${XDG_CONFIG_HOME:-$HOME/.config}
   mkdir -p "$config_home" && mkdir "$config_home/hypr" &&
     cp -R hyprland.lua hyprlock.conf hyprpaper.conf modules scripts "$config_home/hypr/"
   ```

3. Before logging in, check `modules/input.lua` (Swedish keyboard by default), `modules/binds.lua` (Alt is the main modifier), and `modules/monitors.lua` (auto-detects displays). Set your terminal in `modules/binds.lua`; Alt+Q opens it. Start a new Hyprland session to use the config.

## Optional dependencies

- Default app shortcuts: Kitty, Dolphin, Wofi, Hyprlock, Hyprshot, `wpctl`, `brightnessctl`, and `playerctl`. Use your own commands or install only what you want. JetBrains Mono and Adwaita Sans are optional fonts.
- Waybar/HyprControl, CopyShot, ClipSearch, MemePick, ScreenSave, the todo app, and Voxtype shortcuts refer to separately installed tools or local scripts. Those are not included. Edit or remove their bindings if you don't use them.
- Hyprlock uses a solid background. For a desktop wallpaper, configure and run Hyprpaper separately: uncomment the block in `hyprpaper.conf` and point it at an image you own. Leave the monitor field empty for a fallback wallpaper.
- Autostart is **off by default**. Before enabling it in `hyprland.lua`, remove commands you don't want from `modules/autostart.lua`. The Python workspace helper moves workspaces when docking and starts apps listed in `STARTUP_APPS` in `scripts/workspaces.py`; review that list and `PREFERRED_EXTERNAL` first. The default list refers to Zen, Kitty, ChatGPT, Obsidian via Flatpak, and Virt Manager; it doesn't install them.
