-------------------
---- AUTOSTART ----
-------------------

-- See https://wiki.hypr.land/Configuring/Basics/Autostart/

-- Autostart necessary processes (like notifications daemons, status bars, etc.)
-- Or execute your favorite apps at launch like this:
--
 hl.on("hyprland.start", function () 
     hl.exec_cmd([[if [ -x "$HOME/.local/bin/swaync-hyprcontrol" ]; then exec "$HOME/.local/bin/swaync-hyprcontrol"; else exec swaync; fi]])
     hl.exec_cmd([["${XDG_CONFIG_HOME:-$HOME/.config}/waybar/scripts/launch.sh"]])
     -- Opt in to recording clipboard text for this session.
     -- hl.exec_cmd([[python3 -B "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/apps/ClipSearch/clipboard_history.py" watch]])
     -- hl.exec_cmd([[python3 -B "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/workspaces.py"]])
 end)

