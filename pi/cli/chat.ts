import {
    createCliRenderer, BoxRenderable, ScrollBoxRenderable,
    TextRenderable, InputRenderable, InputRenderableEvents,
} from "@opentui/core";

export async function chat(steer: (input: string) => void) {
    const r = await createCliRenderer({ exitOnCtrlC: true });
    const col = new BoxRenderable(r, { flexDirection: "column", height: "100%" });
    const log = new ScrollBoxRenderable(r, { flexGrow: 1, minHeight: 0, stickyScroll: true, stickyStart: "bottom" });
    const box = new BoxRenderable(r, { borderStyle: "rounded", flexShrink: 0 });
    const input = new InputRenderable(r, { placeholder: "Ask anything" });

    box.add(input); col.add(log); col.add(box); r.root.add(col); input.focus();

    let current: TextRenderable | null = null;

    const print = (s: string) => {
        if (!current) {
            current = new TextRenderable(r, { content: s });
            log.add(current);
            return;
        }
        current.content = current.content + s; // or whatever getter TextRenderable exposes as a string
    };

    const startTurn = () => { current = null; };

    input.on(InputRenderableEvents.ENTER, (v: string) => {
        if (!v.trim()) return;
        print(`> ${v}`); input.value = ""; steer(v);
    });
    return { print, startTurn, destroy: () => r.destroy() };
}