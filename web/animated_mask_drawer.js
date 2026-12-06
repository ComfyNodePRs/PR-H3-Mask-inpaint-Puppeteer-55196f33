import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const editorNodes = new Map();
function savedShapeCount(value) {
    try {
        const shapes = JSON.parse(value).shapes;
        return Array.isArray(shapes) ? shapes.length : 0;
    } catch { return 0; }
}

function decorateH3(node) {
    const labels = {
        trim_start_seconds: "Trim start (s)",
        trim_end_seconds: "Trim end (s)",
        size_mode: "Size by",
        output_width: "Output width",
        output_height: "Output height",
        scale_to_mp: "Scale to MP",
    };
    for (const widget of node.widgets ?? []) {
        if (labels[widget.name]) widget.label = labels[widget.name];
        if (widget.value===0 && widget.options?.min===-1 &&
            ["trim_end_seconds","output_width","output_height"].includes(widget.name)) widget.value=-1;
    }
    for (const input of node.inputs ?? []) {
        if (["video", "video_info", "audio"].includes(input.name)) {
            input.label = input.name + " (optional)";
        }
    }
}

function migrateH3Config(info, hasSizingWidgets=false, hasGrowInvert=true) {
    let values = info?.widgets_values;
    if (!Array.isArray(values)) return info;
    let version = info.properties?.h3LayoutVersion ?? 0;
    let changed = false;
    if (version < 2 && ["H3", "Universal"].includes(values[0])) {
        const [, start, end, rate, , width, height, resize, , grow, invert, masks, file] = values;
        const knownRate = Number(rate) > 0;
        const startSeconds = knownRate ? Math.floor((Number(start) || 0) / rate) : 0;
        const endSeconds = knownRate && Number(end) >= 0 ?
            Math.max(startSeconds + 1, Math.ceil((Number(end) + 1) / rate)) : 0;
        values = [startSeconds, endSeconds, Number(width) || 0, Number(height) || 0,
            resize || "crop", info.properties?.h3MaskGrowSchema ? Number(grow) || 0 : 0,
            Boolean(invert), typeof masks === "string" ? masks : "", typeof file === "string" ? file : ""];
        changed = true;
    }
    if (hasSizingWidgets && version < 3 && values.length >= 8 &&
        !["Width x Height", "Megapixels"].includes(values[2])) {
        const [start,end,width,height,...rest]=values;
        values=[start,end,"Width x Height",width,height,1.0,...rest];
        changed=true;
    }
    // v4: mask_grow and invert left the node (separate GrowMask / InvertMask now).
    // Drop the two stored widgets at their old positions; nothing else shifts.
    if (!hasGrowInvert && version < 4) {
        const layoutV3 = hasSizingWidgets || ["Width x Height", "Megapixels"].includes(values[2]);
        const expected = layoutV3 ? 11 : 9;
        if (values.length === expected) {
            values = values.toSpliced(layoutV3 ? 7 : 5, 2);
            changed = true;
            version = 4;
        }
    }
    const layout = version < 4 ? (hasSizingWidgets ? 3 : 2) : 4;
    return changed ? {...info, properties:{...info.properties,h3LayoutVersion:layout},
        widgets_values:values} : info;
}

function refreshSizingWidgets(node) {
    const mode=node.widgets?.find(w=>w.name==="size_mode");
    if(!mode) return;
    const byMp=mode.value==="Megapixels";
    for (const widget of node.widgets) {
        if (widget.name==="scale_to_mp") widget.disabled=!byMp;
        else if (["output_width","output_height","resize"].includes(widget.name)) widget.disabled=byMp;
    }
    node.graph?.setDirtyCanvas?.(true,true);
}

function addVideoUpload(node) {
    const fileWidget = node.widgets?.find(w => w.name === "video_file");
    if (!fileWidget) return;

    const box = document.createElement("div");
    box.className = "h3-puppeteer-upload";
    const launch = document.createElement("button");
    launch.type = "button";
    launch.className = "h3-puppeteer-launch";
    launch.textContent = "Launch Mask Editor";
    launch.addEventListener("click", () => openMaskEditor(node));
    const maskBadge = document.createElement("div");
    maskBadge.className = "h3-puppeteer-mask-ready";
    maskBadge.setAttribute("role", "status");
    maskBadge.hidden = true;
    const choose = document.createElement("button");
    choose.type = "button";
    choose.textContent = "choose video to upload";
    const picker = document.createElement("input");
    picker.type = "file";
    picker.accept = "video/*,.mp4,.mov,.webm,.mkv,.avi,.m4v,.mpg,.mpeg,.mts,.m2ts";
    picker.hidden = true;
    const status = document.createElement("div");
    status.setAttribute("role", "status");
    const video = document.createElement("video");
    video.controls = true;
    video.muted = true;
    video.playsInline = true;
    video.preload = "metadata";
    video.hidden = true;
    const still = document.createElement("img");
    still.alt = "First frame of uploaded video";
    still.hidden = true;
    box.append(launch, maskBadge, choose, picker, status, video, still);
    box.addEventListener("pointerdown", e => e.stopPropagation());

    let activeFile, activeSource, maskCount = 0;
    const refresh = () => {
        const file = String(fileWidget.value ?? "");
        if (file === activeFile) return;
        activeFile = file;
        activeSource = null;
        video.pause();
        video.hidden = true;
        still.hidden = true;
        video.removeAttribute("src");
        video.removeAttribute("poster");
        still.removeAttribute("src");
        status.textContent = file || "No video file selected";
        if (file) {
            const parts = file.replace(/ \[input\]$/, "").replaceAll("\\", "/").split("/");
            const filename = parts.pop();
            const query = new URLSearchParams({filename, subfolder: parts.join("/"), type: "input"});
            const poster = api.apiURL("/h3_mask_puppeteer/file_preview?" + new URLSearchParams({file}));
            activeSource = new URL(api.apiURL("/view?" + query), location.href).href;
            video.poster = poster;
            video.src = activeSource;
            video.hidden = false;
        }
        video.load();
        relayout();
    };
    const widgetHeight = () => (activeFile ? 240 : 87) + (maskCount ? 21 : 0);
    const previewWidget = node.addDOMWidget("h3_video_upload", "H3_VIDEO_UPLOAD", box, {
        serialize: false,
        hideOnZoom: true,
        getMinHeight: widgetHeight,
        getMaxHeight: widgetHeight,
    });
    previewWidget.computeSize = width => [width,widgetHeight()];

    node.refreshH3MaskBadge = () => {
        const count = savedShapeCount(node.maskDataWidget?.value);
        if (count === maskCount) return;
        maskCount = count;
        maskBadge.hidden = !count;
        maskBadge.textContent = count ? `✓ Mask saved · ${count} ${count===1?'shape':'shapes'}` : '';
        relayout();
    };

    function relayout() {
        if (node.size && node.computeSize) {
            const nextHeight = node.computeSize()[1];
            // Let the preview add/remove height without resizing unrelated nodes.
            if (!node.flags?.collapsed) node.setSize([node.size[0], nextHeight]);
        }
        node.graph?.setDirtyCanvas(true, true);
    }

    video.addEventListener("loadedmetadata", () => {
        if (!activeSource || video.currentSrc !== activeSource) return;
        status.textContent = activeFile + " · " + video.videoWidth + " × " + video.videoHeight;
    });
    video.addEventListener("error", () => {
        if (!activeSource || video.src !== activeSource || !video.error) return;
        video.hidden = true;
        still.src = video.poster;
        still.hidden = false;
        status.textContent = activeFile + " · first frame";
    });
    still.addEventListener("error", () => {
        if (!activeFile || still.hidden) return;
        still.hidden = true;
        status.textContent = activeFile + " · preview unavailable";
    });

    const previousCallback = fileWidget.callback;
    fileWidget.callback = function (...args) {
        const result = previousCallback?.apply(this, args);
        queueMicrotask(refresh);
        return result;
    };
    choose.addEventListener("click", () => picker.click());
    picker.addEventListener("change", async () => {
        const file = picker.files?.[0];
        picker.value = "";
        if (!file || choose.disabled) return;
        choose.disabled = true;
        status.textContent = "Uploading " + file.name + "…";
        try {
            const data = new FormData();
            data.append("image", file);
            data.append("type", "input");
            const response = await api.fetchApi("/upload/image", {method: "POST", body: data});
            if (!response.ok) throw new Error("HTTP " + response.status);
            const uploaded = await response.json();
            if (!uploaded.name) throw new Error("Missing filename in the upload reply");
            const name = uploaded.subfolder ? uploaded.subfolder + "/" + uploaded.name : uploaded.name;
            const values = fileWidget.options?.values;
            if (Array.isArray(values) && !values.includes(name)) {
                fileWidget.options.values = [...values, name];
            }
            fileWidget.value = name;
            fileWidget.callback?.(name);
            refresh();
            if (video.readyState >= 1 && video.currentSrc === activeSource) {
                status.textContent = activeFile + " · " + video.videoWidth + " × " + video.videoHeight;
            } else if (activeFile === name && !video.hidden) {
                status.textContent = name;
            }
        } catch (error) {
            status.textContent = "Upload failed: " + error.message;
        } finally {
            choose.disabled = false;
        }
    });
    node.refreshH3Video = refresh;
    queueMicrotask(() => { refresh(); node.refreshH3MaskBadge(); });
}

// Add custom widget to the node
app.registerExtension({
    name: "H3MaskPuppeteer.LaunchEditor",
    
    async beforeRegisterNodeDef(nodeType, nodeData, app) {
        if (nodeData.name === "H3MaskPuppeteer") {
            const serverOutputs = nodeData.output_name ?? [];
            const hasSizingWidgets = !!nodeData.input?.optional?.size_mode;

            // Add button to launch editor
            const onNodeCreated = nodeType.prototype.onNodeCreated;
            nodeType.prototype.onNodeCreated = function() {
                const r = onNodeCreated ? onNodeCreated.apply(this, arguments) : undefined;
                this.properties ??= {};
                this.properties.h3LayoutVersion = hasSizingWidgets || this.widgets?.some(w=>w.name==="size_mode") ? 3 : 2;
                decorateH3(this);
                const sizing=this.widgets?.find(w=>w.name==="size_mode");
                if(sizing) {
                    const callback=sizing.callback;
                    const node=this;
                    sizing.callback=function(...args) {
                        const result=callback?.apply(this,args);
                        queueMicrotask(()=>refreshSizingWidgets(node));
                        return result;
                    };
                    refreshSizingWidgets(this);
                }

                // Hide the serialized data widget. It still serializes into the
                // workflow (so shapes survive restarts) but is not drawn.
                const dataWidget = this.widgets?.find(w => w.name === "mask_data");
                if (dataWidget) {
                    // Collapse to zero height and no-op the draw so it stays
                    // invisible, but keep its original type so its value still
                    // serializes into the workflow normally.
                    dataWidget.computeSize = () => [0, -4];
                    dataWidget.draw = () => {};
                    dataWidget.hidden = true;
                    if (dataWidget.value == null) dataWidget.value = "";
                    this.maskDataWidget = dataWidget;
                }

                addVideoUpload(this);
                return r;
            }

            const hasGrowInvert = !!nodeData.input?.optional?.mask_grow;
            const configure = nodeType.prototype.configure;
            nodeType.prototype.configure = function (info, ...args) {
                const hasSize=hasSizingWidgets || this.widgets?.some(w=>w.name==="size_mode");
                return configure.call(this, migrateH3Config(info,hasSize,hasGrowInvert), ...args);
            };
            const onConfigure = nodeType.prototype.onConfigure;
            nodeType.prototype.onConfigure = function () {
                const r = onConfigure?.apply(this, arguments);
                // Older saved graphs can replace the schema's fresh socket arrays.
                if (!this.inputs?.some(slot => slot.name === "audio")) this.addInput("audio", "AUDIO");
                for (const [name, type] of [["audio", "AUDIO"], ["reference_video", "IMAGE"]]) {
                    if (serverOutputs.includes(name) && !this.outputs?.some(slot => slot.name === name)) this.addOutput(name, type);
                }
                for (const index of [4,5,6]) {
                    const name = serverOutputs[index];
                    if (this.outputs?.[index] && name) {
                        this.outputs[index].name = name;
                        if(index===6 && this.outputs[index].label==="frame_count") this.outputs[index].label=name;
                    }
                }
                this.properties ??= {};
                this.properties.h3LayoutVersion = hasSizingWidgets || this.widgets?.some(w=>w.name==="size_mode") ? 3 : 2;
                decorateH3(this);
                refreshSizingWidgets(this);
                this.refreshH3Video?.();
                this.refreshH3MaskBadge?.();
                return r;
            };
        }
    }
});

// Channel used by the popup editor to hand saved shape data back to the graph.
const maskEditorChannel = new BroadcastChannel("h3_mask_puppeteer");
maskEditorChannel.onmessage = (e) => {
    const { node, editor, data } = e.data || {};
    if (node === undefined || typeof data !== 'string') return;

    // Find the node that opened the editor and store the shapes in its hidden
    // widget so they serialize into the workflow (survives restart / travels).
    const graphNode = editor ? editorNodes.get(editor) :
        (app.graph?.getNodeById?.(node) ?? app.graph?.getNodeById?.(Number(node)));
    if (graphNode && graphNode.maskDataWidget) {
        graphNode.maskDataWidget.value = data;
        graphNode.refreshH3MaskBadge?.();
        graphNode.graph?.setDirtyCanvas(true, true);
    }
};

// Open mask editor in new window for a specific node instance.
async function openMaskEditor(node) {
    const nodeId = node?.id;
    const token = node.h3EditorToken ??= (crypto.randomUUID?.() ??
        Array.from(crypto.getRandomValues(new Uint32Array(4)),x=>x.toString(36)).join("-"));
    editorNodes.set(token,node);
    if(editorNodes.size>64) editorNodes.delete(editorNodes.keys().next().value);
    const width = 1400;
    const height = 800;
    const left = (screen.width - width) / 2;
    const top = (screen.height - height) / 2;
    const editorWindow = window.open("about:blank", `H3MaskPuppeteer_${token}`,
        `width=${width},height=${height},left=${left},top=${top},resizable=yes`);
    if (!editorWindow) {
        alert("Please allow pop-ups for this site to use the Mask Editor");
        return;
    }

    // Push this node's current shapes to the server so the editor loads exactly
    // what is stored in the workflow (important after a restart / reload).
    if (nodeId !== undefined && node.maskDataWidget) {
        try {
            await api.fetchApi('/h3_mask_puppeteer/stash', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ node: nodeId, data: node.maskDataWidget.value || "" })
            });
        } catch (err) {
            console.warn('[H3MaskPuppeteer] stash failed:', err);
        }
    }

    const url = nodeId !== undefined
        ? `/h3_mask_puppeteer?node=${encodeURIComponent(nodeId)}&editor=${encodeURIComponent(token)}&rev=022`
        : '/h3_mask_puppeteer?rev=022';
    if (!editorWindow.closed) editorWindow.location.replace(api.apiURL(url));
}

// Add custom styling
const style = document.createElement('style');
style.textContent = `
    .h3-puppeteer-upload { width: 100%; color: var(--fg-color, #eee); font: 12px sans-serif; }
    .h3-puppeteer-upload button {
        width: 100%; padding: 5px 8px; border-radius: 6px; cursor: pointer;
        color: inherit; background: var(--comfy-input-bg, #252525);
        border: 1px solid var(--border-color, #646464);
    }
    .h3-puppeteer-upload button.h3-puppeteer-launch {
        width: 100%; margin-bottom: 5px; background: #bce3c6; color: #23392d;
        border-color: #9cc8a6; font-weight: 700;
    }
    .h3-puppeteer-upload button.h3-puppeteer-launch:hover { background: #ccebd3; }
    .h3-puppeteer-mask-ready { color: #bce3c6; font-weight: 650; text-align: center; }
    .h3-puppeteer-mask-ready[hidden] { display: none; }
    .h3-puppeteer-upload div[role="status"] {
        padding: 4px 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .h3-puppeteer-upload video, .h3-puppeteer-upload img {
        width: 100%; height: 150px; object-fit: contain; background: #111; border-radius: 5px;
    }
`;
document.head.appendChild(style);
