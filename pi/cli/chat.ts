import {
    createCliRenderer, BoxRenderable, ScrollBoxRenderable,
    TextRenderable, InputRenderable, InputRenderableEvents, RenderableEvents,
} from "@opentui/core";

const SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"];

export async function chat(steer: (input: string) => void, onQuit?: () => void) {
    const r = await createCliRenderer({
        exitOnCtrlC: true,
        onDestroy: () => onQuit?.(),
    });
    const col = new BoxRenderable(r, { flexDirection: "column", height: "100%" });
    const log = new ScrollBoxRenderable(r, { flexGrow: 1, minHeight: 0, stickyScroll: true, stickyStart: "bottom", focusable: false });
    const status = new BoxRenderable(r, { flexDirection: "row", flexShrink: 0, visible: false, gap: 1 });
    const spinner = new TextRenderable(r, { content: SPINNER_FRAMES[0]!, fg: "cyan" });
    const statusLabel = new TextRenderable(r, { content: "0 agents running", fg: "cyan" });
    const box = new BoxRenderable(r, { borderStyle: "rounded", flexShrink: 0 });
    const input = new InputRenderable(r, { placeholder: "Ask anything" });

    status.add(spinner); status.add(statusLabel);
    box.add(input); col.add(log); col.add(status); col.add(box); r.root.add(col); input.focus();
    input.on(RenderableEvents.BLURRED, () => {
        queueMicrotask(() => {
            if (!r.isDestroyed) input.focus();
        });
    });

    let current: TextRenderable | null = null;
    let currentText = "";
    let count = 0;
    let spinnerIndex = 0;
    let spinnerTimer: ReturnType<typeof setInterval> | null = null;

    const print = (s: string, fg: string = "black") => {
        if (!current) {
            currentText = s;
            current = new TextRenderable(r, { content: currentText, fg, width: "100%" });
            log.add(current);
            return;
        }
        currentText += s;
        current.content = currentText;
    };

    const startTurn = () => {
        current = null;
        currentText = "";
    };

    const stopSpinner = () => {
        if (!spinnerTimer) return;
        clearInterval(spinnerTimer);
        spinnerTimer = null;
    };

    const startSpinner = () => {
        if (spinnerTimer) return;
        spinnerTimer = setInterval(() => {
            spinnerIndex = (spinnerIndex + 1) % SPINNER_FRAMES.length;
            spinner.content = SPINNER_FRAMES[spinnerIndex]!;
        }, 80);
    };

    const syncStatus = () => {
        status.visible = count > 0;
        statusLabel.content = `${count} agents running`;
        if (count > 0) startSpinner();
        else stopSpinner();
    };

    const increaseCount = () => {
        count += 1;
        syncStatus();
    };

    const decreaseCount = () => {
        count = Math.max(0, count - 1);
        syncStatus();
    };

    input.on(InputRenderableEvents.ENTER, (v: string) => {
        if (!v.trim()) return;
        startTurn();
        log.add(new TextRenderable(r, { content: `${v}`, fg: "cyan", width: "100%", paddingTop: 1, paddingBottom: 1 }));
        startTurn();
        input.value = "";
        steer(v);
    });
    return {
        print,
        startTurn,
        increaseCount,
        decreaseCount,
        destroy: async () => {
            stopSpinner();
            if (!r.isDestroyed) r.destroy();
            await r.closed.catch(() => {});
        },
    };
}
