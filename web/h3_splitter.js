// H3 Part Splitter UI: post-run seconds badge + violet "split" wires.
//
// The seconds badge is filled from the execution result only — before the
// first run the node cannot know the clip length, so nothing is shown. The
// badge is a DOM widget: it never enters widgets_values and cannot break
// saved graphs.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const SPLIT_COLOR = "#b39ddb";

// The frontend draws a widget's socket dot only while the pointer is over the
// widget, or once a wire is attached (LGraphCanvas drawSlots: isWidgetInputSlot
// slots are skipped unless hovered / connected / alwaysVisible). A wire-driven
// field nobody can see is a field nobody wires, so context_length keeps its
// dot visible. configure() rebuilds the input slots from the saved JSON, so the
// flag is re-applied after every (re)load.
function showContextSocket(node) {
    const slot = node.inputs?.find(i => i.name === "context_length");
    if (slot && !slot.alwaysVisible) {
        slot.alwaysVisible = true;
        node.setDirtyCanvas?.(true, false);
    }
}

function wireLinkColors(nodeType, nodeData) {
    const colors = window.LGraphCanvas?.link_type_colors;
    if (colors && !colors["H3_CLIP"]) colors["H3_CLIP"] = SPLIT_COLOR;
    const outputs = nodeData.output_name ?? [];
    const index = outputs.indexOf("split");
    if (index < 0) return;
    nodeType.prototype.__h3SplitIndex = index;
    const onDraw = nodeType.prototype.onDrawForeground;
    nodeType.prototype.onDrawForeground = function (ctx) {
        const r = onDraw ? onDraw.apply(this, arguments) : undefined;
        const socket = this.outputs?.[this.__h3SplitIndex];
        if (socket) {
            const links = app.graph?.extra?.links ?? this.graph?.extra?.links;
            for (const id of socket.links ?? []) {
                const link = links?.[id];
                if (link) link.color = SPLIT_COLOR;
            }
        }
        return r;
    };
}

function addBadge(node) {
    const box = document.createElement("div");
    box.className = "h3-split-badge";
    box.setAttribute("role", "status");
    box.hidden = true;
    box.addEventListener("pointerdown", e => e.stopPropagation());
    const widget = node.addDOMWidget("h3_split_status", "H3_SPLIT_STATUS", box, {
        serialize: false,
        hideOnZoom: true,
        margin: 2,
    });
    // Hide the WIDGET, not only the box: an invisible-but-visible widget keeps
    // a full-canvas DOM overlay with pointer-events that eats clicks below the
    // node. A hidden widget takes no layout row and no overlay at all.
    widget.hidden = true;
    widget.computeSize = width => [width, 20];
    node.setH3SplitStatus = text => {
        const next = String(text ?? "");
        if (box.textContent === next && widget.hidden === (next === "")) return;
        box.textContent = next;
        box.hidden = next === "";
        widget.hidden = next === "";
        if (node.size && node.computeSize && !node.flags?.collapsed) {
            node.setSize([node.size[0], node.computeSize()[1]]);
        }
        node.graph?.setDirtyCanvas?.(true, true);
    };
}

app.registerExtension({
    name: "H3PartSplitter.UI",

    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name === "H3PartSplitter") {
            const onNodeCreated = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function () {
                const r = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
                addBadge(this);
                showContextSocket(this);
                return r;
            };
            const onConfigure = nodeType.prototype.onConfigure;
            nodeType.prototype.onConfigure = function (info, ...args) {
                const r = onConfigure ? onConfigure.apply(this, arguments) : undefined;
                // Status is a run result, never a saved value: start empty.
                queueMicrotask(() => {
                    this.setH3SplitStatus?.("");
                    showContextSocket(this);   // configure() rebuilt the slots
                });
                return r;
            };
        }
        if (nodeData.name === "H3PartSplitter" ||
            (nodeData.output_name ?? []).includes("split") ||
            (nodeData.input?.required ?? {}).split) {
            wireLinkColors(nodeType, nodeData);
        }
    },

    setup() {
        api.addEventListener("executed", ({ detail }) => {
            const node = app.graph?.getNodeById?.(detail?.node)
                ?? app.graph?.getNodeById?.(Number(detail?.node));
            if (!node?.setH3SplitStatus) return;
            const text = detail?.output?.text;
            node.setH3SplitStatus(Array.isArray(text) ? text.join(" ") : text ?? "");
        });
        // A fresh queue means the numbers below describe a previous run.
        api.addEventListener("execution_start", () => {
            for (const node of app.graph?._nodes ?? []) {
                node.setH3SplitStatus?.("");
            }
        });
    },
});

const style = document.createElement("style");
style.textContent = `
.h3-split-badge {
    margin: 0 6px;
    padding: 1px 6px;
    border-radius: 4px;
    background: color-mix(in srgb, ${SPLIT_COLOR} 16%, transparent);
    border: 1px solid color-mix(in srgb, ${SPLIT_COLOR} 45%, transparent);
    color: ${SPLIT_COLOR};
    font-family: Consolas, monospace;
    font-size: 11px;
    line-height: 15px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}`;
document.head.appendChild(style);
