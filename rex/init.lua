rex.bind("ctrl+shift+w", "pane.close")
rex.bind("shift+cmd+r", "client.config.reload")
rex.bind("cmd+l", "com.superlogical.terminal.clear")
rex.bind("cmd+r", "pane.balance")
rex.bind("ctrl+cmd+[", "session.previous")
rex.bind("ctrl+cmd+]", "session.next")
rex.bind("alt+shift+tab", "session.previous")
rex.bind("alt+tab", "session.next")
rex.bind("shift+cmd+h", "client.host.switch")

rex.action{
  name = "split_balanced",
  title = "Split Pane and Balance",
  args = { direction = "string" },
  run = function(ctx, args)
    rex.client.queue("pane.split", { direction = args.direction })
    rex.client.queue("pane.balance", {})
  end,
}
rex.bind("cmd+d", "split_balanced", { direction = "right" })
rex.bind("shift+cmd+d", "split_balanced", { direction = "down" })

-- Migrated from Ghostty (~/.config/ghostty/config, ~/.config/ghostty/platform)
-- Nothing new to add: its keys are either Rex defaults or already bound above,
-- and those lines above were kept.

-- Migrated from iTerm2 (~/Library/Preferences/com.googlecode.iterm2.plist)
-- GlobalKeyMap
rex.bind("shift+cmd+left", "client.tab.move", { direction = "backward" })
rex.bind("shift+cmd+right", "client.tab.move", { direction = "forward" })
-- Profile "Default" Keyboard Map (it overrides GlobalKeyMap on cmd+left/right)
rex.bind("cmd+backspace", "pane.send_key", { key = "ctrl+u" })
rex.bind("cmd+left", "pane.send_key", { key = "ctrl+a" })
rex.bind("cmd+right", "pane.send_key", { key = "ctrl+e" })
rex.bind("delete", "pane.send_key", { key = "ctrl+d" })
