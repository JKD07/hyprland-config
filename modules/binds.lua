---------------------
---- MY PROGRAMS ----
---------------------

-- Set programs that you use
local terminal    = "kitty"
local fileManager = "dolphin"
local menu        = "wofi -S drun"
local ocr = [["$HOME/Projects/CopyShot/region_ocr.py"]]
local waybar      = [["${XDG_CONFIG_HOME:-$HOME/.config}/waybar/scripts/launch.sh"]]
local controlPanel = [[python3 -B "${XDG_CONFIG_HOME:-$HOME/.config}/waybar/scripts/hyprcontrol/panel.py"]]
local todo         = [[python3 "$HOME/Projects/todo/todo.py"]]

---------------------
---- KEYBINDINGS ----
---------------------

local mainMod = "ALT"
local PRINT = "PRINT"

-- Example binds, see https://wiki.hypr.land/Configuring/Basics/Binds/ for more
hl.bind(mainMod .. " + Q", hl.dsp.exec_cmd(terminal))
local closeWindowBind = hl.bind(mainMod .. " + C", hl.dsp.window.close())
-- closeWindowBind:set_enabled(false)
local memes = hl.bind(mainMod .. " + M", function()
    local window = hl.get_active_window()
    local target = window and window.stable_id or ""
    hl.exec_cmd("HYPRCONTROL_MEME_TARGET=" .. target ..
        [[ python3 -B "$HOME/Projects/MemePick/meme_picker.py"]])
end, { description = "Toggle meme picker" })
local screenshotHistory = hl.bind(mainMod .. " + F8",
    hl.dsp.exec_cmd([[python3 -B "$HOME/Projects/ScreenSave/screenshot_history.py"]]),
    { description = "Toggle screenshot history" })
hl.bind(mainMod .. " + E", hl.dsp.exec_cmd(fileManager))
hl.bind(mainMod .. " + V", hl.dsp.window.float({ action = "toggle" }))
local launcher = hl.bind(mainMod .. " + space", hl.dsp.exec_cmd(menu))
hl.bind(mainMod .. " + R", hl.dsp.exec_cmd(waybar))
hl.bind(mainMod .. " + I", hl.dsp.exec_cmd(controlPanel))
hl.bind(mainMod .. " + T", hl.dsp.exec_cmd(todo))
hl.bind(mainMod .. " + F10", hl.dsp.exec_cmd("hyprlock"))
hl.bind(mainMod .. " + F9", hl.dsp.exec_cmd(controlPanel .. " --notifications"))
hl.bind(mainMod .. " + P", hl.dsp.window.pseudo())


local ocrKeys = {
    hl.bind(PRINT, hl.dsp.exec_cmd("hyprshot -s -m window -- " .. ocr)),
    hl.bind("SHIFT" .. " + PRINT", hl.dsp.exec_cmd("hyprshot -s -m region -- " .. ocr)),
    hl.bind(mainMod .. " + O", hl.dsp.exec_cmd(ocr)),
}
hl.bind(mainMod .. " + CTRL + V", hl.dsp.exec_cmd([[python3 -B "$HOME/Projects/ClipSearch/clipboard_history.py" pick]]))

-- Switch panel tabs while it is open; otherwise move window focus.
local function panelTab(action, direction)
    return hl.dsp.exec_cmd(
        "gdbus call --session --dest dev.hyprcontrol.QuickSettings "
        .. "--object-path /dev/hyprcontrol/QuickSettings --method org.gtk.Actions.Activate "
        .. action .. " '[]' '{}' >/dev/null 2>&1 || hyprctl dispatch "
        .. "'hl.dsp.focus({ direction = \"" .. direction .. "\" })' >/dev/null"
    )
end
-- Let each overlay handle its own keys while it has keyboard focus.
local pickerNavigation = {
    hl.bind(mainMod .. " + h", panelTab("previous-tab", "left")),
    hl.bind(mainMod .. " + l", panelTab("next-tab", "right")),
    hl.bind(mainMod .. " + k", hl.dsp.focus({ direction = "up" })),
    hl.bind(mainMod .. " + j", hl.dsp.focus({ direction = "down" })),
}
local layerKeys = {
    ["hypr-memes"] = { memes },
    ["hypr-screenshot-history"] = { screenshotHistory },
    ["region-ocr"] = ocrKeys,
    wofi = { launcher },
}
local function setLayerKeys(namespace, enabled)
    local keys = layerKeys[namespace]
    if keys then
        for _, key in ipairs(keys) do key:set_enabled(enabled) end
    end
end
local function setPickerNavigation(enabled)
    for _, key in ipairs(pickerNavigation) do key:set_enabled(enabled) end
end
local pickerPeer = {
    ["hypr-memes"] = "hypr-screenshot-history",
    ["hypr-screenshot-history"] = "hypr-memes",
}
hl.on("layer.opened", function(layer)
    setLayerKeys(layer.namespace, false)
    if pickerPeer[layer.namespace] then setPickerNavigation(false) end
end)
hl.on("layer.closed", function(layer)
    setLayerKeys(layer.namespace, true)
    local peer = pickerPeer[layer.namespace]
    if peer then setPickerNavigation(#hl.get_layers({ namespace = peer }) == 0) end
end)
hl.on("config.reloaded", function()
    for namespace in pairs(layerKeys) do
        setLayerKeys(namespace, #hl.get_layers({ namespace = namespace }) == 0)
    end
    setPickerNavigation(#hl.get_layers({ namespace = "hypr-memes" }) == 0
        and #hl.get_layers({ namespace = "hypr-screenshot-history" }) == 0)
end)

-- Set the focused scrolling column's width without switching workspaces.
hl.bind(mainMod .. " + CTRL + 1", hl.dsp.layout("colresize 1.0"))
hl.bind(mainMod .. " + CTRL + 2", hl.dsp.layout("colresize 0.5"))
hl.bind(mainMod .. " + CTRL + 3", hl.dsp.layout("colresize 0.75"))

-- Switch workspaces with mainMod + [0-9]
-- Move active window to a workspace with mainMod + SHIFT + [0-9]
for i = 1, 10 do
    local key = i % 10 -- 10 maps to key 0
    hl.bind(mainMod .. " + " .. key,             hl.dsp.focus({ workspace = i}))
    hl.bind(mainMod .. " + SHIFT + " .. key,     hl.dsp.window.move({ workspace = i }))
end

-- Example special workspace (scratchpad)
hl.bind(mainMod .. " + S",         hl.dsp.workspace.toggle_special("magic"))
hl.bind(mainMod .. " + SHIFT + S", hl.dsp.window.move({ workspace = "special:magic" }))

-- Scroll through existing workspaces with mainMod + scroll
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }))

-- Move/resize windows with mainMod + LMB/RMB and dragging
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Laptop multimedia keys for volume and LCD brightness
local function mediaMeter(command, kind)
    return hl.dsp.exec_cmd(command .. " && " .. controlPanel .. " --" .. kind .. "-meter")
end
hl.bind("XF86AudioRaiseVolume", mediaMeter("wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+", "volume"), { locked = true, repeating = true })
hl.bind("XF86AudioLowerVolume", mediaMeter("wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-", "volume"),    { locked = true, repeating = true })
hl.bind("XF86AudioMute",        mediaMeter("wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle", "volume"),   { locked = true, repeating = true })
hl.bind("XF86AudioMicMute",     hl.dsp.exec_cmd("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle"),   { locked = true, repeating = true })
hl.bind("XF86MonBrightnessUp",  mediaMeter("brightnessctl -c backlight -e4 -n2 set 5%+", "brightness"), { locked = true, repeating = true })
hl.bind("XF86MonBrightnessDown",mediaMeter("brightnessctl -c backlight -e4 -n2 set 5%-", "brightness"), { locked = true, repeating = true })

-- Requires playerctl
hl.bind("XF86AudioNext",  hl.dsp.exec_cmd("playerctl next"),       { locked = true })
hl.bind("XF86AudioPause", hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPlay",  hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPrev",  hl.dsp.exec_cmd("playerctl previous"),   { locked = true })


