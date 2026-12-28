local voxtype = os.getenv("HOME") .. "/.local/bin/voxtype"
hl.bind("F8", hl.dsp.exec_cmd(voxtype .. " record start"), { description = "Start voice dictation" })
hl.bind("F8", hl.dsp.exec_cmd(voxtype .. " record stop"), { release = true, description = "Transcribe voice dictation" })

-- Zen keeps its native address-bar shortcut; the release starts local dictation.
local zen_dictation_started = 0
hl.bind("CTRL + L", function()
    local w = hl.get_active_window()
    if not w or w.class ~= "zen" then return end
    zen_dictation_started = os.time()
    hl.dispatch(hl.dsp.exec_cmd(voxtype .. " record start"))
end, { release = true, non_consuming = true, description = "Voice search in Zen" })

-- Cancel the Zen capture if it loses focus.
hl.on("window.active", function()
    if zen_dictation_started == 0 then return end
    local within_capture = os.time() - zen_dictation_started < 22
    zen_dictation_started = 0
    if within_capture then
        hl.dispatch(hl.dsp.exec_cmd(voxtype .. " record cancel"))
    end
end)
