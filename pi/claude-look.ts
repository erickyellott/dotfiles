// Claude Code's status line, prompt and spinner, in purple so the two are easy to tell apart.
import { type ChildProcess, spawn } from "node:child_process";
import { basename } from "node:path";
import { CustomEditor, type ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { truncateToWidth } from "@earendil-works/pi-tui";

const RESET = "\x1b[0m";
const BAR_WIDTH = 8;

// Prints "cpu% gpu% vram%" every 3s using only bash builtins, so it costs gengar
// nothing measurable. It exits when the connection closes.
const STATS_SCRIPT = `
d=/sys/class/drm/card1/device; pt=0; pi=0
read -r total < $d/mem_info_vram_total
while :; do
  read -r _ u n s i w q sq st _ < /proc/stat
  t=$((u+n+s+i+w+q+sq+st)); id=$((i+w))
  read -r g < $d/gpu_busy_percent; read -r v < $d/mem_info_vram_used
  echo "$((100*((t-pt)-(id-pi))/(t-pt))) $g $((100*v/total))" || exit
  pt=$t; pi=$id
  read -rt 3 <> <(:)
done`;

type Stats = { cpu: number; gpu: number; vram: number; at: number };

// Streams over one SSH connection, open only while a gengar model is selected.
class GengarStats {
	latest?: Stats;
	private child?: ChildProcess;
	private timer?: ReturnType<typeof setInterval>;

	constructor(private onUpdate: () => void) {}

	start(isActive: () => boolean): void {
		const check = () => (isActive() ? this.connect() : this.disconnect());
		check();
		this.timer = setInterval(check, 5000);
	}

	stop(): void {
		clearInterval(this.timer);
		this.disconnect();
	}

	private connect(): void {
		if (this.child) return;
		const args = [
			"-T",
			"-o",
			"BatchMode=yes",
			"-o",
			"ConnectTimeout=5",
			"-o",
			"ServerAliveInterval=15",
			"-o",
			"ForwardAgent=no",
			"gengar",
			"bash -s",
		];
		const child = spawn("ssh", args, { stdio: ["pipe", "pipe", "ignore"] });
		this.child = child;
		child.stdin.on("error", () => {});
		child.stdin.end(STATS_SCRIPT);
		child.stdout.on("data", (data: Buffer) => {
			const [cpu, gpu, vram] = (data.toString().trim().split("\n").pop() ?? "").split(" ").map(Number);
			if (![cpu, gpu, vram].every(Number.isFinite)) return;
			this.latest = { cpu, gpu, vram, at: Date.now() };
			this.onUpdate();
		});
		const ended = () => {
			if (this.child !== child) return;
			this.child = undefined;
			this.latest = undefined;
			this.onUpdate();
		};
		child.on("error", ended);
		child.on("close", ended);
	}

	private disconnect(): void {
		this.child?.kill();
		this.child = undefined;
		this.latest = undefined;
	}
}

// Same bar and terminal colors as claude/statusline-command.sh.
function meter(label: string, percent: number | null, color = 4): string {
	const pct = percent === null ? 0 : Math.min(100, Math.max(0, Math.round(percent)));
	const text = percent === null ? "" : `${pct}%`;
	const pad = Math.floor((BAR_WIDTH - text.length) / 2);
	const content = (" ".repeat(pad) + text).padEnd(BAR_WIDTH);
	const filled = pct > 0 ? Math.max(1, Math.round((pct * BAR_WIDTH) / 100)) : 0;
	return `\x1b[9${color}m${label}${RESET} \x1b[30;10${color}m${content.slice(0, filled)}\x1b[97;100m${content.slice(filled)}${RESET}`;
}

class PromptEditor extends CustomEditor {
	render(width: number): string[] {
		const lines = super.render(width);
		// Needs editorPaddingX of 2 or more; otherwise the line is left alone.
		if (lines[1]?.startsWith("  ")) lines[1] = this.borderColor("❯") + lines[1].slice(1);
		return lines;
	}
}

export default function (pi: ExtensionAPI) {
	let stats: GengarStats | undefined;
	pi.on("session_shutdown", () => stats?.stop());

	pi.on("session_start", (_event, ctx) => {
		if (!ctx.hasUI) return;

		ctx.ui.setEditorComponent((tui, theme, keybindings) => new PromptEditor(tui, theme, keybindings));
		ctx.ui.setWorkingIndicator({
			frames: ["·", "✢", "✳", "✶", "✻", "✽", "✻", "✶", "✳", "✢"].map((f) => ctx.ui.theme.fg("accent", f)),
			intervalMs: 120,
		});

		ctx.ui.setFooter((tui, theme) => {
			stats?.stop();
			stats = new GengarStats(() => tui.requestRender());
			stats.start(() => ctx.model?.provider === "gengar");
			return {
				invalidate() {},
				render(width: number): string[] {
					let cost = 0;
					for (const e of ctx.sessionManager.getBranch()) {
						if (e.type === "message" && e.message.role === "assistant") cost += e.message.usage.cost.total;
					}
					const local = ctx.model?.provider === "gengar";
					const now = stats?.latest;
					const host = now
						? [meter("gpu", now.gpu, 5), meter("vram", now.vram, 5), meter("cpu", now.cpu, 5)].join("  ")
						: theme.fg("dim", "gengar offline");
					const line = [
						theme.fg("accent", theme.bold("π pi")),
						`\x1b[93m${basename(ctx.cwd)}${RESET}`,
						`\x1b[96m${ctx.model?.id ?? "no model"}${RESET} ${theme.fg("dim", pi.getThinkingLevel())}`,
						meter("ctx", ctx.getContextUsage()?.percent ?? null),
						local ? host : `$${cost.toFixed(2)}`,
					].join(" │ ");
					return [truncateToWidth(line, width)];
				},
			};
		});
	});
}
