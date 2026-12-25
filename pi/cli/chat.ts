import {
    createCliRenderer, BoxRenderable, ScrollBoxRenderable,
    TextRenderable, InputRenderable, InputRenderableEvents,
} from "@opentui/core";

export async function chat(steer: (input: string) => void, onQuit?: () => void) {
    const r = await createCliRenderer({
        exitOnCtrlC: true,
        onDestroy: () => onQuit?.(),
    });
    const col = new BoxRenderable(r, { flexDirection: "column", height: "100%" });
    const log = new ScrollBoxRenderable(r, { flexGrow: 1, minHeight: 0, stickyScroll: true, stickyStart: "bottom" });
    const box = new BoxRenderable(r, { borderStyle: "rounded", flexShrink: 0 });
    const input = new InputRenderable(r, { placeholder: "Ask anything" });

    box.add(input); col.add(log); col.add(box); r.root.add(col); input.focus();

    let current: TextRenderable | null = null;
    let currentText = "";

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
        destroy: async () => {
            if (!r.isDestroyed) r.destroy();
            await r.closed.catch(() => {});
        },
    };
}
