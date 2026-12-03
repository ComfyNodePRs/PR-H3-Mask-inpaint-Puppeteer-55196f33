import torch
import numpy as np
from PIL import Image, ImageDraw
import json
import os
import folder_paths
from server import PromptServer
from aiohttp import web
import base64
import asyncio
import io
import math
import re
from collections import OrderedDict
from PIL import ImageChops
from .pipeline import prepare_h3, motion_at, grow_mask
from .video_file import NO_FILE, decode_video, fingerprint, first_frame_preview, input_path, video_files

MASK_PALETTE = ("#ff0000", "#0080ff", "#16d05b", "#ffd400", "#e733d8", "#00e1e1",
                "#ff8300", "#8e5cff", "#ffffff", "#303030")


def mask_rgb(color, fallback):
    if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        return fallback
    return tuple(int(color[i:i+2],16) for i in (1,3,5))

# --- Persistent per-node shape storage -------------------------------------
# Disk backup lives next to the node (NOT in ComfyUI's temp dir, which is wiped
# on restart). The widget value stored in the workflow is the primary store;
# these files are the "both" safety net and a fallback for headless runs.
BACKUP_DIR = os.path.join(folder_paths.get_user_directory(), "h3_mask_puppeteer")
DEFAULT_NODE_KEY = "_default"

# In-memory mirror of the latest saved data per node, populated by the editor's
# /save route so /load can serve it without a disk round-trip.
roto_store = {}


def node_key_for(unique_id):
    """Normalize a node id (or missing id) into a safe filesystem/dict key."""
    if unique_id is None or unique_id == "":
        return DEFAULT_NODE_KEY
    return "".join(c if (c.isalnum() or c in "-_") else "_" for c in str(unique_id))


def get_backup_path(node_key):
    """Persistent per-node backup file path."""
    return os.path.join(BACKUP_DIR, f"roto_{node_key}.json")


def parse_mask_data(mask_data):
    """Parse the serialized widget string. Returns dict or None if empty/invalid."""
    if not mask_data or not str(mask_data).strip():
        return None
    try:
        data = json.loads(mask_data)
        if isinstance(data, dict) and "shapes" in data:
            return data
    except (json.JSONDecodeError, TypeError):
        pass
    return None


def load_backup(node_key):
    """Load the per-node disk backup. Returns dict or None."""
    path = get_backup_path(node_key)
    if os.path.exists(path):
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None
    return None


def save_backup(node_key, data):
    """Write the per-node disk backup and update the in-memory mirror."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    roto_store[node_key] = data
    with open(get_backup_path(node_key), 'w') as f:
        json.dump(data, f, indent=2)


def resolve_size(value, dim, default):
    """Resolve a shape size (radius/width/height) to output pixels.

    Sizes are stored normalized (0-1, a fraction of the frame) so masks render
    at the correct size for ANY output resolution. Legacy data stored absolute
    pixels (> 1); those are passed through unchanged for backward compatibility.
    """
    if value is None:
        value = default
    return value * dim if value <= 1.0 else value


class H3MaskPuppeteer:
    """
    ComfyUI Custom Node for drawing animated masks with keyframes
    Includes integrated web UI that launches from the node
    """
    
    # Per-node video store (keyed by node unique_id). Replaces the old single
    # global so multiple Roto nodes don't clobber each other's frames.
    def __init__(self):
        self.mask_data = {}

    current_videos = OrderedDict()
    video_fps = {}
    file_audio = {}
    file_cache_keys = {}

    @classmethod
    def INPUT_TYPES(cls):
        def integer(default, tooltip, max=16384, min=0):
            return ("INT", dict(default=default, min=min, max=max, tooltip=tooltip))
        return {"required": {
            "trim_start_seconds": integer(0, "Start in whole seconds from the beginning of the source.", max=1000000),
            "trim_end_seconds": integer(-1, "End in whole seconds (exclusive). -1 uses the end of the clip.", max=1000000, min=-1),
        }, "optional": {
            "size_mode": (["Width x Height", "Megapixels"], {"tooltip":
                "Width x Height uses the dimension fields below. Megapixels uses Scale to MP and the source aspect ratio."}),
            "output_width": integer(-1, "Width x Height only. -1 uses the input width. H3 rounds up to a multiple of 32.", min=-1),
            "output_height": integer(-1, "Width x Height only. -1 uses the input height. H3 rounds up to a multiple of 32.", min=-1),
            "scale_to_mp": ("FLOAT", {"default": 1.0, "min": 0.1, "max": 16.0, "step": 0.1, "precision": 1,
                "round": 0.1, "tooltip": "Megapixels only. Uses the source aspect ratio and the nearest H3 canvas (multiples of 32)."}),
            "resize": (["crop", "pad", "stretch"], {"tooltip": "Width x Height only. Megapixels pads to fit."}),
            "mask_grow": ("INT", {"default": 0, "min": 0, "max": 100,
                "tooltip": "Expand the white mask by this many pixels on the prepared video, with no blur."}),
            "invert": ("BOOLEAN", {"default": False}),
            "mask_data": ("STRING", {"default": '{"shapes":[],"keyframes":{}}'}),
            "video": ("IMAGE",), "video_info": ("VHS_VIDEOINFO",),
            "video_file": (video_files(), {"default": NO_FILE, "tooltip":
                "Upload or choose a video. A connected IMAGE input takes priority."}),
            "audio": ("AUDIO", {"tooltip": "Optional audio synchronized to the first frame of a connected IMAGE batch."}),
        },
            "hidden": {"unique_id": "UNIQUE_ID"}}

    @classmethod
    def IS_CHANGED(cls, video_file=NO_FILE, **_):
        if not video_file or video_file == NO_FILE:
            return None
        try:
            return fingerprint(input_path(video_file))
        except (OSError, ValueError):
            return None

    RETURN_TYPES = ("MASK", "IMAGE", "IMAGE", "IMAGE", "INT", "INT", "INT", "FLOAT", "AUDIO", "IMAGE")
    RETURN_NAMES = ("mask_sequence", "source_video", "overlay_preview", "masked_video",
                    "output_width", "output_height", "length", "fps", "audio", "reference_video")
    OUTPUT_TOOLTIPS = (
        "Combined MASK batch. Apply MiniMax H3 Fun ControlNet takes one mask input.",
        "Clean video for Fun ControlNet source_video.", "Preview of the mask over the video.",
        "Video with white in the combined masked region.", "Aligned H3 width.", "Aligned H3 height.",
        "Aligned H3 length in frames.", "Prepared frame rate.", "Audio from the prepared clip.",
        "Video with color-coded moving marks. Connect to MiniMax H3 Reference to Video (ref_video), not a MASK input.",
    )
    FUNCTION = "generate_masks"
    CATEGORY = "mask/animation"
    OUTPUT_NODE = True

    def generate_masks(self, video=None, trim_start_seconds=0, trim_end_seconds=-1,
                       output_width=-1, output_height=-1, resize="crop",
                       mask_grow=0, invert=False, mask_data="", unique_id=None, video_info=None,
                       video_file=NO_FILE, audio=None, size_mode="Width x Height", scale_to_mp=1.0):
        key = node_key_for(unique_id)
        settings = (trim_start_seconds, trim_end_seconds, output_width, output_height, resize)
        if size_mode == "Megapixels":
            settings = (trim_start_seconds, trim_end_seconds, 0, 0, "pad")
        else:
            scale_to_mp = None
        file_key = None
        if video is None:
            path = input_path(video_file)
            file_key = (fingerprint(path), settings, size_mode, scale_to_mp)
        if file_key is not None and self.file_cache_keys.get(key) == file_key and key in self.current_videos:
            video, fps, audio = self.current_videos[key], self.video_fps[key], self.file_audio.get(key)
        else:
            if file_key is not None:
                # Do not use VHS metadata for a file decoded by this node.
                video, video_info, audio = decode_video(path)
            video, fps, audio = prepare_h3(video, *settings, video_info=video_info, audio=audio,
                                          size_mode=size_mode, scale_to_mp=scale_to_mp)
        if file_key is not None:
            self.file_cache_keys[key] = file_key
            self.file_audio[key] = audio
        else:
            self.file_cache_keys.pop(key, None)
            self.file_audio.pop(key, None)
        self.current_videos[key] = video
        self.video_fps[key] = fps
        self.current_videos.move_to_end(key)
        while len(self.current_videos) > 2:
            old, _ = self.current_videos.popitem(last=False)
            self.video_fps.pop(old, None)
            self.file_cache_keys.pop(old, None)
            self.file_audio.pop(old, None)
        data = parse_mask_data(mask_data) or {"shapes": [], "keyframes": {}}
        n, h, w, _ = video.shape
        mask = torch.empty((n, h, w), dtype=torch.float32)
        overlay, white = torch.empty_like(video), torch.empty_like(video)
        default_rgb = mask_rgb(data.get("maskColor"), (255,0,0))
        colors = {str(s["id"]): mask_rgb(s.get("color"),
                  default_rgb if i == 0 else mask_rgb(MASK_PALETTE[i % len(MASK_PALETTE)], default_rgb))
                  for i,s in enumerate(data.get("shapes", []))}
        first_rgb = next(iter(colors.values()), default_rgb)
        preview_rgb = torch.tensor(first_rgb, dtype=video.dtype).div_(255)
        # With unmodified masks the reference and preview are the very same tensor.
        split_reference = bool(colors) and (invert or bool(mask_grow))
        reference = (torch.empty_like(video) if split_reference else overlay) if colors else video
        different_colors = len(set(colors.values())) > 1
        present = [0] + [255]*255
        tracks = {k: (v, [p[0] for p in v]) for k, v in data.get("motion", {}).items()}
        for i in range(n):
            image = Image.new("L", (w, h))
            color_image = Image.new("RGB",(w,h),first_rgb) if different_colors else None
            for shape in self.interpolate_frame(data, i, n):
                row = tracks.get(str(shape["id"]), ([], []))
                dx, dy, log_scale, degrees = motion_at(*row, i)
                layer = Image.new("L", (w, h))
                self.raster(layer, shape, w, h, dx*w, dy*h, math.exp(log_scale), degrees)
                mode = shape.get("stencilMode", "add")
                image = {"subtract": ImageChops.subtract, "intersect": ImageChops.darker,
                         "difference": ImageChops.difference}.get(mode, ImageChops.lighter)(image, layer)
                if color_image is not None and mode not in ("subtract","intersect"):
                    color_image.paste(colors[str(shape["id"])], (0,0,w,h), layer.point(present))
            arr = np.asarray(image).astype(np.float32)/255
            rgb = (torch.from_numpy(np.array(color_image)).to(video.dtype).div_(255)
                   if color_image is not None else preview_rgb)
            if split_reference:
                # Color markings are the drawn regions, independent of ControlNet inversion/growth.
                ref_weight = torch.from_numpy(arr)[...,None].to(video.dtype)
                torch.lerp(video[i], rgb, ref_weight, out=reference[i])
            if invert:
                arr = 1-arr
            if mask_grow:
                arr = grow_mask(arr, int(mask_grow))
            mask[i] = torch.from_numpy(arr)
            weight = mask[i, ..., None].to(video.dtype)
            torch.lerp(video[i], rgb, weight, out=overlay[i])
            white[i].copy_(video[i]).mul_(1-mask[i, ..., None]).add_(mask[i, ..., None])
        return mask, video, overlay, white, w, h, n, fps, audio, reference

    @staticmethod
    def raster(img, s, w, h, dx, dy, scale, degrees):
        x, y = s.get("x", .5)*w, s.get("y", .5)*h
        draw = ImageDraw.Draw(img)
        opacity = round(max(0, min(1, s.get("opacity", 1)))*255)
        kind = s["type"]
        if kind == "circle":
            r = resolve_size(s.get("radius"), w, 50)*scale
            x, y = x+dx, y+dy
            draw.ellipse((x-r, y-r, x+r, y+r), fill=opacity)
            return
        if kind == "rectangle":
            a = resolve_size(s.get("width"), w, 100)/2
            b = resolve_size(s.get("height"), h, 100)/2
            points = [(x-a,y-b),(x+a,y-b),(x+a,y+b),(x-a,y+b)]
        else:
            points = [(p["x"]*w,p["y"]*h) for p in s.get("points", [])]
            if len(points) < 3:
                return
            x = sum(p[0] for p in points)/len(points)
            y = sum(p[1] for p in points)/len(points)
        t = math.radians(s.get("rotation", 0)+degrees)
        c, q = math.cos(t)*scale, math.sin(t)*scale
        draw.polygon([(x+dx+c*(a-x)-q*(b-y), y+dy+q*(a-x)+c*(b-y))
                      for a,b in points], fill=opacity)

    def interpolate_frame(self, data, frame_idx, total_frames):
        """
        Interpolate shape properties based on keyframes
        """
        shapes = data.get("shapes", [])
        keyframes = data.get("keyframes", {})
        
        interpolated = []
        
        for shape in shapes:
            shape_id = str(shape.get("id"))
            shape_keyframes = keyframes.get(shape_id, [])
            
            if not shape_keyframes:
                # No keyframes, use default values
                interpolated.append(shape)
                continue
            
            # Find surrounding keyframes
            kf_before = None
            kf_after = None
            
            for kf in sorted(shape_keyframes, key=lambda x: x["frame"]):
                if kf["frame"] <= frame_idx:
                    kf_before = kf
                elif kf["frame"] > frame_idx and kf_after is None:
                    kf_after = kf
            
            # Interpolate properties
            if kf_before and kf_after:
                # Linear interpolation
                progress = (frame_idx - kf_before["frame"]) / (kf_after["frame"] - kf_before["frame"])
                interpolated_shape = self.lerp_shape(shape, kf_before, kf_after, progress)
            elif kf_before:
                interpolated_shape = {**shape, **kf_before.get("properties", {})}
            else:
                interpolated_shape = shape
            
            interpolated.append(interpolated_shape)
        
        return interpolated
    
    def lerp_shape(self, base_shape, kf1, kf2, t):
        """
        Linear interpolation between two keyframes
        """
        result = base_shape.copy()
        props1 = kf1.get("properties", {})
        props2 = kf2.get("properties", {})
        
        # Interpolate numeric properties
        for key in ["x", "y", "width", "height", "radius", "opacity", "rotation"]:
            if key in props1 and key in props2:
                result[key] = props1[key] + (props2[key] - props1[key]) * t
        a, b = props1.get("points"), props2.get("points")
        if a and b and len(a) == len(b):
            result["points"] = [{k: p[k]+(q[k]-p[k])*t for k in ("x", "y")}
                                for p, q in zip(a, b)]
        
        return result
    
# Web server routes for the integrated UI
@PromptServer.instance.routes.get("/h3_mask_puppeteer/file_preview")
async def file_preview(request):
    try:
        path = input_path(request.query.get("file"))
    except (OSError, ValueError):
        raise web.HTTPNotFound(text="Video not found in the ComfyUI input folder.")
    try:
        jpeg = await asyncio.to_thread(first_frame_preview, path)
    except (ImportError, ValueError, OSError, IndexError, RuntimeError):
        raise web.HTTPUnprocessableEntity(text="Could not read the first video frame.")
    return web.Response(body=jpeg, content_type="image/jpeg", headers={"Cache-Control": "no-store"})


@PromptServer.instance.routes.get("/h3_mask_puppeteer")
async def get_editor(request):
    """Serve the mask editor UI"""
    html_path = os.path.join(os.path.dirname(__file__), "animated_mask_editor.html")
    
    if os.path.exists(html_path):
        with open(html_path, 'r', encoding='utf-8') as f:
            html_content = f.read()
    else:
        # Fallback: serve embedded HTML
        raise web.HTTPNotFound()
    
    return web.Response(text=html_content, content_type='text/html')

def _request_node_key(request):
    """Resolve the per-node storage key from the ?node= query param."""
    return node_key_for(request.query.get('node'))


def _get_node_video(node_key):
    """Return the stored video tensor for a node, falling back to the last seen."""
    video = H3MaskPuppeteer.current_videos.get(node_key)
    return video


@PromptServer.instance.routes.post("/h3_mask_puppeteer/save")
async def save_mask_data(request):
    """Save mask data from the editor to this node's persistent backup."""
    node_key = _request_node_key(request)
    data = await request.json()

    save_backup(node_key, data)

    return web.json_response({"success": True, "node": node_key, "saved": True})

@PromptServer.instance.routes.post("/h3_mask_puppeteer/stash")
async def stash_mask_data(request):
    """Receive the node's current widget value (from the JS extension) so the
    editor can load exactly what's stored in the workflow, even after a restart."""
    body = await request.json()
    node_key = node_key_for(body.get('node'))
    parsed = parse_mask_data(body.get('data'))
    roto_store[node_key] = parsed or {"shapes": [], "keyframes": {}}
    return web.json_response({"success": True, "node": node_key})

@PromptServer.instance.routes.get("/h3_mask_puppeteer/load")
async def load_mask_data(request):
    """Load existing mask data for a node (in-memory mirror, else disk backup)."""
    node_key = _request_node_key(request)
    data = roto_store.get(node_key)
    if data is None:
        data = load_backup(node_key)
    if data is None:
        data = {"shapes": [], "keyframes": {}}
    return web.json_response(data)

@PromptServer.instance.routes.get("/h3_mask_puppeteer/video_info")
async def get_video_info(request):
    """Get video information (frame count, dimensions) for a node."""
    try:
        node_key = _request_node_key(request)
        video = _get_node_video(node_key)

        if video is not None:
            info = {
                "total_frames": int(video.shape[0]),
                "width": int(video.shape[2]),
                "height": int(video.shape[1]),
                "has_video": True,
                "fps": H3MaskPuppeteer.video_fps[node_key]
            }
            print(f"[H3MaskPuppeteer] video_info for node {node_key}: {info}")
            return web.json_response(info)
        else:
            print(f"[H3MaskPuppeteer] No video for node {node_key} - queue the workflow first")
            return web.json_response({"has_video": False, "error": "No video loaded. Please queue the workflow in ComfyUI first."})
    except Exception as e:
        print(f"[H3MaskPuppeteer] Error getting video info: {e}")
        import traceback
        traceback.print_exc()
        return web.json_response({"has_video": False, "error": str(e)})

@PromptServer.instance.routes.get("/h3_mask_puppeteer/video_frame")
async def get_video_frame(request):
    """Get specific video frame as base64 JPEG for a node."""
    frame_idx = int(request.query.get('frame', 0))
    node_key = _request_node_key(request)

    video = _get_node_video(node_key)
    if video is None:
        return web.json_response({"error": "No video loaded"})

    # Clamp frame index
    frame_idx = max(0, min(frame_idx, video.shape[0] - 1))
    
    # Get frame (tensor to numpy)
    frame = video[frame_idx].cpu().numpy()
    
    # Convert to PIL Image (0-1 float to 0-255 uint8)
    frame_uint8 = (frame * 255).astype(np.uint8)
    img = Image.fromarray(frame_uint8)
    
    # Convert to JPEG base64
    buffer = io.BytesIO()
    img.thumbnail((1280, 1280))
    img.save(buffer, format='JPEG', quality=85)
    img_base64 = base64.b64encode(buffer.getvalue()).decode('utf-8')
    
    return web.json_response({
        "frame": frame_idx,
        "image": f"data:image/jpeg;base64,{img_base64}"
    })


NODE_CLASS_MAPPINGS = {
    "H3MaskPuppeteer": H3MaskPuppeteer
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "H3MaskPuppeteer": "H3 Mask Puppeteer"
}

# Add web directory for serving static files
WEB_DIRECTORY = "./web"
