-------------------
---- AUTOSTART ----
-------------------

-- See https://wiki.hypr.land/Configuring/Basics/Autostart/

-- Autostart necessary processes (like notifications daemons, status bars, etc.)
-- Or execute your favorite apps at launch like this:
--
 hl.on("hyprland.start", function () 
     hl.exec_cmd([[ "$HOME/.local/bin/swaync-hyprcontrol" ]])
     hl.exec_cmd([[pw-play --media-role=Event --volume=0.15 "$HOME/.local/share/sounds/retro/welcome.wav"]])
     hl.exec_cmd([["${XDG_CONFIG_HOME:-$HOME/.config}/waybar/scripts/launch.sh"]])
     hl.exec_cmd([[python3 -B "$HOME/Projects/ClipSearch/clipboard_history.py" watch]])
     hl.exec_cmd([[python3 -B "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/workspaces.py"]])
 end)

