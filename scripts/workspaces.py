#!/usr/bin/env python3
"""Consolidate Hyprland workspaces when docked and start the login apps."""

import json
import os
import shlex
import socket
import subprocess
import sys
from pathlib import Path


PREFERRED_EXTERNAL = "HDMI-A-1"
STARTUP_APPS = (
    (1, '"$HOME/.local/opt/zen/zen"'),
    (2, "kitty"),
    (3, "chatgpt --enable-features=UseOzonePlatform --ozone-platform=wayland"),
    (6, "flatpak run md.obsidian.Obsidian"),
    (10, "virt-manager"),
)
STARTUP_IDS = {number for number, _ in STARTUP_APPS}


def outputs(monitors):
    active = [
        mon for mon in monitors
        if not mon["disabled"] and mon["mirrorOf"] == "none"
    ]
    laptop = next((mon for mon in active if mon["name"].startswith(("eDP-", "LVDS-", "DSI-"))), None)
    external = min(
        (mon for mon in active if not mon["name"].startswith(("eDP-", "LVDS-", "DSI-"))),
        key=lambda mon: (mon["name"] != PREFERRED_EXTERNAL, mon["name"]),
        default=None,
    )
    return laptop, external


def lua_string(value):
    # Lua supports decimal escapes, not JSON's \uNNNN escapes.
    return '"' + ''.join(
        '\\' + char if char in '\\"' else f'\\{ord(char):03d}' if ord(char) < 32 else char
        for char in value
    ) + '"'


def move_commands(monitors, workspaces, laptop, external, placeholder):
    if external is None:
        return []
    target = external["name"]
    focused = next((mon["activeWorkspace"]["address"] for mon in monitors if mon["focused"]), None)
    moves = [
        ws["address"] for ws in workspaces
        if ws["type"] != "special" and ws["monitor"] != target
        and not (
            laptop and ws["monitor"] == laptop["name"] and ws["windows"] == 0
            and ws["address"] == placeholder == laptop["activeWorkspace"]["address"]
        )
    ]
    # Hyprland carries focus with the active workspace and fills the source output.
    moves.sort(key=lambda address: address == focused)
    return [
        f'hl.dsp.workspace.move({{workspace={lua_string(address)}, monitor={lua_string(target)}}})'
        for address in moves
    ]


def launch_commands(monitor):
    silent_monitor = f', monitor={lua_string(monitor + " silent")}' if monitor else ''
    return [
        f'hl.dsp.exec_cmd({lua_string("exec " + command)}, '
        f'{{workspace="{number} silent", no_initial_focus=true, suppress_event="activate"{silent_monitor}}})'
        for number, command in STARTUP_APPS
    ]


def hyprctl(*args):
    return subprocess.run(
        ("hyprctl", *args), check=True, text=True, stdout=subprocess.PIPE, timeout=5,
    ).stdout.strip()


def dispatch(commands):
    if not commands:
        return
    code = 'local function run(action) local r = hl.dispatch(action); assert(r.ok, r.error) end; '
    reply = hyprctl("eval", code + '; '.join(f'run({command})' for command in commands))
    if reply != "ok":
        raise RuntimeError(reply)


def reconcile(placeholder=None, *, login=False):
    monitors = json.loads(hyprctl("-j", "monitors"))
    laptop, external = outputs(monitors)
    if external:
        workspaces = json.loads(hyprctl("-j", "workspaces"))
        commands = move_commands(monitors, workspaces, laptop, external, placeholder)
        dispatch(commands)
        if laptop and commands:
            # Never mistake a preexisting empty workspace for the compositor's replacement.
            previous = laptop["activeWorkspace"]["address"]
            laptop, _ = outputs(json.loads(hyprctl("-j", "monitors")))
            if laptop and laptop["activeWorkspace"]["address"] != previous:
                placeholder = laptop["activeWorkspace"]["address"]
    else:
        # Hyprland has already migrated workspaces when it emits monitorremovedv2.
        placeholder = None

    if login:
        # A newly allocated filler must not claim a workspace reserved for a login app.
        if external and laptop and placeholder and laptop["activeWorkspace"]["id"] in STARTUP_IDS:
            used_ids = {ws["id"] for ws in json.loads(hyprctl("-j", "workspaces"))}
            blank_id = max(STARTUP_IDS) + 1
            while blank_id in used_ids:
                blank_id += 1
            dispatch([f'hl.dsp.workspace.change_id({{workspace={lua_string(placeholder)}, id={blank_id}}})'])
            placeholder = str(blank_id)
        output = external or laptop
        dispatch([*launch_commands(output["name"] if output else None),
                  'hl.dsp.focus({workspace="1"})'])
    return placeholder


def main():
    path = Path(os.environ["XDG_RUNTIME_DIR"], "hypr", os.environ["HYPRLAND_INSTANCE_SIGNATURE"], ".socket2.sock")
    with socket.socket(socket.AF_UNIX) as events:
        # Connect first so a hotplug during the initial snapshot is handled too.
        events.connect(str(path))
        placeholder = reconcile(login=True)
        with events.makefile("rb") as stream:
            for event in stream:
                if event.startswith((b"monitoraddedv2>>", b"monitorremovedv2>>")):
                    try:
                        placeholder = reconcile(placeholder)
                    except (subprocess.SubprocessError, RuntimeError, ValueError) as error:
                        print(f"workspaces: {error}", file=sys.stderr)


if __name__ == "__main__":
    main()
