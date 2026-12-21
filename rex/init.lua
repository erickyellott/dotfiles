rex.bind("ctrl+shift+w", "pane.close")
rex.bind("shift+cmd+r", "client.config.reload")
rex.bind("cmd+l", "com.superlogical.terminal.clear")
rex.bind("cmd+r", "pane.balance")
rex.bind("ctrl+cmd+[", "session.previous")
rex.bind("ctrl+cmd+]", "session.next")
rex.bind("alt+shift+tab", "session.previous")
rex.bind("alt+tab", "session.next")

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
