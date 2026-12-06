"""Video preparation and pixel-space motion for the H3 fork."""
import math
from bisect import bisect_right

import numpy as np
import torch
import torch.nn.functional as F

FPS = 24


def grow_mask(mask, radius):
    """Binary disk dilation in source pixels, with no wrap at image boundaries."""
    if radius <= 0:
        return mask
    grown = mask > .5
    rows = np.flatnonzero(grown.any(axis=1))
    if not len(rows) or grown.all():
        return grown.astype(np.float32)
    cols = np.flatnonzero(grown.any(axis=0))
    h, w = grown.shape
    y = slice(max(0, rows[0] - radius), min(h, rows[-1] + radius + 1))
    x = slice(max(0, cols[0] - radius), min(w, cols[-1] + radius + 1))
    target = grown[y, x]
    h, w = target.shape

    # Distance to the nearest foreground pixel within each row. Clip the
    # search implicitly by using out-of-range sentinels for empty rows.
    column = np.arange(w, dtype=np.int32)
    left = np.maximum.accumulate(np.where(target, column, -w-radius-1), axis=1)
    right = np.minimum.accumulate(np.where(target[:, ::-1], column[::-1], 2*w+radius+1),
                                  axis=1)[:, ::-1]
    dx = np.minimum(column-left, right-column)
    for dy in range(min(radius, h-1) + 1):
        half_width = math.isqrt(radius*radius - dy*dy)
        candidates = dx <= half_width
        if dy == 0:
            target |= candidates
        else:
            target[dy:] |= candidates[:-dy]
            target[:-dy] |= candidates[dy:]
    return grown.astype(np.float32)


def snap(n, step, origin, policy):
    q = max(0, (n - origin) / step)
    fn = {"floor": math.floor, "ceil": math.ceil,
          "nearest": lambda x: math.floor(x + .5)}[policy]
    return max(origin or step, origin + step * fn(q))


def prepare(video, mode, start, end, source_fps, output_fps, width, height,
            resize, rounding, video_info=None, length_rounding=None):
    if video.ndim != 4 or video.shape[-1] != 3 or not len(video):
        raise ValueError("Expected a nonempty ComfyUI RGB IMAGE batch.")
    n, h, w, _ = video.shape
    if not 0 <= start <= (n - 1 if end == -1 else end) < n:
        raise ValueError(f"Invalid inclusive trim for {n} input frames.")
    end = n - 1 if end == -1 else end
    fps_in = source_fps or (video_info or {}).get("loaded_fps") or FPS
    fps_out = FPS if mode == "H3" else output_fps or fps_in
    if not all(math.isfinite(f) and f > 0 for f in (fps_in, fps_out)):
        raise ValueError("FPS must be finite and positive.")
    tw, th = width or w, height or h
    duration_frames = (end-start+1)*fps_out/fps_in
    count = max(1, math.ceil(duration_frames - 1e-9) if mode == "H3"
                else math.floor(duration_frames + .5))
    if mode == "H3":
        tw, th = [snap(x, 32, 0, rounding) for x in (tw, th)]
        count = snap(count, 17, 5, length_rounding or rounding)
    indices = [min(end, start + int(i*fps_in/fps_out + .5)) for i in range(count)]
    if (tw, th) == (w, h) and indices == list(range(start, end+1)):
        return video[start:end+1].detach().cpu(), float(fps_out)
    out = torch.empty((count, th, tw, 3), dtype=video.dtype)
    for i in range(0, count, 8):
        batch = video[indices[i:i+8]].detach().cpu().movedim(-1, 1)
        if (tw, th) != (w, h):
            if resize == "stretch":
                rw, rh = tw, th
            else:
                scale = (max if resize == "crop" else min)(tw/w, th/h)
                rw, rh = max(1, round(w*scale)), max(1, round(h*scale))
            batch = F.interpolate(batch, (rh, rw), mode="bilinear",
                                  align_corners=False, antialias=True)
            if resize == "crop":
                x, y = (rw-tw)//2, (rh-th)//2
                batch = batch[:, :, y:y+th, x:x+tw]
            if resize == "pad":
                x, y = (tw-rw)//2, (th-rh)//2
                batch = F.pad(batch, (x, tw-rw-x, y, th-rh-y))
        out[i:i+len(batch)] = batch.movedim(1, -1)
    return out, float(fps_out)


def dimensions_for_mp(width, height, scale_to_mp):
    """Approximate the source aspect ratio and target area on the H3 grid."""
    mp = float(scale_to_mp)
    if not math.isfinite(mp) or mp <= 0 or width <= 0 or height <= 0:
        raise ValueError("Scale to MP must be positive and the source must have a valid size.")
    factor = math.sqrt(mp*1_000_000/(width*height))
    return tuple(snap(side*factor, 32, 0, "nearest") for side in (width,height))


def prepare_h3(video, start_seconds, end_seconds, width, height, resize, video_info=None,
               audio=None, size_mode="Width x Height", scale_to_mp=1.0):
    """Whole seconds in, H3-aligned RGB and matching audio out."""
    source_fps = float((video_info or {}).get("loaded_fps") or FPS)
    if not math.isfinite(source_fps) or source_fps <= 0:
        raise ValueError("Invalid source FPS in the video metadata.")
    if start_seconds < 0 or end_seconds < -1 or (end_seconds > 0 and end_seconds <= start_seconds):
        raise ValueError("Trim end must be after trim start, or -1 for the end of the video.")
    start = math.ceil(start_seconds * source_fps - 1e-9)
    end = min(len(video), math.ceil(end_seconds * source_fps - 1e-9)) if end_seconds > 0 else len(video)
    if start >= end:
        raise ValueError("The chosen trim start is outside the available video.")
    if size_mode == "Megapixels":
        width, height = dimensions_for_mp(video.shape[2], video.shape[1], scale_to_mp)
        # Rounding the dimensions can change their ratio slightly. Pad rather
        # than crop or stretch the source to fit that last bit of the grid.
        resize = "pad"
    video, fps = prepare(video, "H3", start, end-1, source_fps, FPS,
                         max(0,width), max(0,height), resize, "ceil",
                         length_rounding="floor")
    if audio is not None:
        rate = int(audio["sample_rate"])
        waveform = audio["waveform"]
        if rate <= 0 or waveform.ndim != 3:
            raise ValueError("Expected ComfyUI AUDIO with a positive sample rate and waveform [batch, channels, samples].")
        first = round(start * rate / source_fps)
        last = round(end * rate / source_fps)
        target = round(len(video) * rate / FPS)
        waveform = waveform[..., first:min(last, first + target)]
        if waveform.shape[-1] < target:
            waveform = F.pad(waveform, (0, target - waveform.shape[-1]))
        audio = {"waveform": waveform.contiguous(), "sample_rate": rate}
    return video, fps, audio


def motion_at(keys, times, frame):
    if not keys:
        return (0., 0., 0., 0.)
    i = bisect_right(times, frame)
    if i == 0:
        return (0., 0., 0., 0.)
    if i == len(keys):
        return keys[-1][1:]
    a, b = keys[i-1:i+1]
    t = (frame-a[0])/(b[0]-a[0])
    return [x+(y-x)*t for x, y in zip(a[1:], b[1:])]
