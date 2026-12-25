import {
    createCliRenderer, BoxRenderable, ScrollBoxRenderable,
    TextRenderable, InputRenderable, InputRenderableEvents,
} from "@opentui/core";

export async function chat(steer: (input: string) => void) {
    const r = await createCliRenderer({ exitOnCtrlC: true });
    const col = new BoxRenderable(r, { flexDirection: "column", height: "100%" });
    const log = new ScrollBoxRenderable(r, { flexGrow: 1, minHeight: 0, stickyScroll: true, stickyStart: "bottom" });
    const box = new BoxRenderable(r, { borderStyle: "rounded", flexShrink: 0 });
    const input = new InputRenderable(r, { placeholder: "steer the agent..." });

    box.add(input); col.add(log); col.add(box); r.root.add(col); input.focus();

    const print = (s: string) => log.add(new TextRenderable(r, { content: s }));
    input.on(InputRenderableEvents.ENTER, (v: string) => {
        if (!v.trim()) return;
        print(`you> ${v}`); input.value = ""; steer(v);
    });
    return { print, destroy: () => r.destroy() };
}