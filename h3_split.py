"""Chain splitter for H3 Mask inpaint Puppeteer.

A H3Clip bundle (video + mask + reference + audio, one prepared clip on one
timeline) travels through a chain of identical splitter nodes. The tensors are
never re-cut: the bundle carries absolute positions, each node publishes its
own window on the local outputs and passes the same bundle onward, so the
graph carries one violet `split` wire instead of four parallel ones.

Seconds are the user's intent only. The actual cut always lands on the H3 grid
(17k+5 frames), floored so a part never asks for frames that do not exist:
MiniMax H3 latent nodes round a foreign length UP to the grid, which would
demand frames beyond the end of the plate. `duration_seconds = 0` means "use
everything that is left", floored the same way.

`context_length` is the frames the extend stage pins at the head of the plate
and trims back afterwards (H3 Motion Context pins them, its Trim removes them).
It is a plain INT with a socket, exactly like H3 Join Match's field of the same
name; the user types the number that matches the extend node in their workflow,
and 0 means no overlap - the first stage without an extend node. A value
between the valid ones is snapped down to the smaller one, the same grid the
extend node uses, so the plate head and the trim always cut the same frames.
The node also PUBLISHES that head on its `context_length` INT output: it is the
number the stage really pins, after clamping to the previous part and snapping,
so extend nodes (H3 Join Match's field of the same name, and any future node
with an INT input of that kind) can take it by wire instead of by hand. Wire it
forward only - into this stage's extend nodes and into the next splitter.
Taking a number back from this stage's own extend node would close a graph
cycle, because the splitter feeds the very nodes that node depends on. The plate is
floor17(seconds*fps + context_length), so the pinned head plus the newly
generated frames cover exactly the requested useful seconds; the next bundle
advances by the useful part only, which places the next plate's head over the
same frames. Video/mask/reference outputs carry the full plate (head included),
audio carries the useful window only, so concatenated sound matches the
concatenated final video.

The badge shows whole seconds only, computed from rounded absolute clip
boundaries (start, end of this part, end of remainder), so displayed parts
always add up to the displayed total. It appears only after a run — before the
first run a splitter cannot know the clip length.
"""
from .pipeline import FPS, snap

GRID_STEP = 17
GRID_ORIGIN = 5
# Runs an extend node can pin, biggest first: the same VIDEO_RUN_GRID the
# Motion Context pack snaps its context_length to (1, then 17k+5 up to 124).
PIN_RUNS = (124, 107, 90, 73, 56, 39, 22, 5, 1)


def _snap_pin(frames):
    """Snap a pin down to a run the extend node could actually pin, exactly as
    Motion Context snaps its context_length; below the shortest run nothing is
    pinned (0 = plain inpaint part, no overlap)."""
    return next((run for run in PIN_RUNS if frames >= run), 0)


def valid_frame_count(frames):
    """Floor to the H3 17k+5 grid; raises when not even the shortest part fits."""
    if frames < GRID_ORIGIN:
        raise ValueError(f"Not enough frames left for another H3 part: {frames} "
                         f"(the shortest valid part is {GRID_ORIGIN} frames).")
    return snap(frames, GRID_STEP, GRID_ORIGIN, "floor")


def _displayed_seconds(absolute_frames):
    """Whole seconds shown for an absolute clip position. Rounding boundaries
    (never durations) keeps the displayed parts summing to the displayed total."""
    return round(absolute_frames / FPS)


class H3Clip(dict):
    """The bundle travelling through the splitter chain.

    A dict subclass so it crosses ComfyUI links without extra plumbing; the
    tensors are never re-sliced, every stage keeps the full prepared clip and
    only moves integer positions. 'cursor' is the absolute frame the next part
    must start covering; 'total' is the prepared clip length; 'done_parts' is
    how many splitters already consumed from it.
    """

    @property
    def length(self):
        """Frames still available for the next splitter in the chain."""
        return self["total"] - self["cursor"]


def make_clip(video, mask, reference, audio, width, height, length, fps):
    return H3Clip(source_video=video, mask_video=mask, reference_video=reference,
                  audio=audio, width=width, height=height, total=length,
                  fps=fps, cursor=0, done_parts=0, last_useful=None)


def _clip_from(value):
    if isinstance(value, H3Clip):
        return value
    raise TypeError("The 'split' input needs the output of H3 Mask inpaint "
                    "Puppeteer or of the previous H3 Part Splitter.")


class H3PartSplitter:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "split": ("H3_CLIP",),
            "duration_seconds": ("INT", {"default": 10, "min": 0, "max": 1000000,
                "tooltip": "Whole seconds this part contributes to the final video. "
                           "0 = everything that is left."}),
            # Same name, type and socket as H3 Join Match's context_length, so
            # an extend node's trim_frames output connects without conversion.
            # A free INT on purpose: the extend node's own trim count is an
            # arbitrary number. Only the run values below it mean anything - 0,
            # 5, 22, 39, 56, 73, 90, 107, 124 - and any other number is snapped
            # down to the nearest one, exactly like the extend node does.
            "context_length": ("INT", {"default": 0, "min": 0, "max": 4096, "step": 1,
                "tooltip": "Frames must EXACTLY match the extend node's "
                           "context_length in your workflow. 0 = first stage, "
                           "no extend. Valid values: 5, 22, 39, 56, 73, 90 "
                           "(anything between them rounds down to the nearest "
                           "smaller)."}),
        }}

    # 'context_length' is LAST on purpose: inserting a value in the middle would
    # shift the output slots of graphs that are already wired, silently moving
    # e.g. the 'length' link onto another output.
    RETURN_TYPES = ("IMAGE", "MASK", "IMAGE", "INT", "INT", "INT", "FLOAT",
                    "AUDIO", "H3_CLIP", "INT")
    RETURN_NAMES = ("source_video", "mask_video", "reference_video",
                    "width", "height", "length", "fps", "audio", "split",
                    "context_length")
    OUTPUT_TOOLTIPS = (
        "Prepared frames of this part. Feed into MiniMax H3 Inpaint Latent (plate).",
        "Mask of this part. Feed into MiniMax H3 Inpaint Latent (mask).",
        "Colored reference marks of this part. Feed into MiniMax H3 Reference to "
        "Video (ref_video).",
        "Width for MiniMax H3 Inpaint Latent (width).",
        "Height for MiniMax H3 Inpaint Latent (height).",
        "Frame count for MiniMax H3 Inpaint Latent (length). Already on the H3 grid.",
        "Prepared frame rate of this part.",
        "Real audio of this part, aligned frame by frame with the video.",
        "Everything after this part. Chain it into the next H3 Part Splitter.",
        "The frames this stage pins, after clamping to the previous part and "
        "snapping to a valid value. Wire it into the extend node's context_length "
        "(e.g. H3 Join Match) so the numbers cannot drift apart. 0 = nothing "
        "pinned. Wire it forward only: taking a number back from this stage's "
        "own extend node closes a cycle.",
    )
    FUNCTION = "split"
    CATEGORY = "mask/animation"

    def split(self, split, duration_seconds, context_length):
        clip = _clip_from(split)
        part_no = clip["done_parts"] + 1
        cursor = clip["cursor"]
        total = clip["total"]
        fps = clip["fps"]

        # Head = the frames the extend node will actually pin, computed the way
        # the extend node computes it: clamp the request to what the previous
        # plate can offer, then snap down to a pinnable run. The first stage has
        # no previous plate, so its head is 0 whatever the field says - dropping
        # the node with the default 39 still cuts a plain inpaint part.
        try:
            requested = max(0, int(str(context_length).strip()))
        except ValueError:      # an old graph may still carry "none" here
            requested = 0
        last_useful = clip.get("last_useful")
        head = _snap_pin(min(requested, last_useful)) if last_useful and requested else 0

        # Plate = requested useful seconds + pinned head, floored ONCE onto the
        # grid so the head lands exactly over frames the previous clip showed.
        # 'duration_seconds = 0' reaches the end of the source plus the head.
        remaining = total - cursor
        wanted = remaining + head if duration_seconds <= 0 else \
            min(round(duration_seconds * fps) + head, remaining + head)
        plate = valid_frame_count(min(wanted, remaining + head))
        # The plate starts before the cursor: those frames re-cover what the
        # previous clip already delivered, exactly the extend node's job.
        start = cursor - head
        use = min(plate, total - start)      # a head-hit plate can run short
        useful = use - head
        if useful < 1:
            raise ValueError(f"This part is shorter than its pinned context: the "
                             f"plate holds {use} frames and the extend node trims "
                             f"{head}. Give this stage more seconds or lower "
                             f"context_length.")

        leftover = total - cursor - useful
        # A leftover shorter than the shortest valid part cannot be generated;
        # it is reported on the badge ("done") instead of a doomed next stage.
        remainder = None if leftover < GRID_ORIGIN else H3Clip(
            **{**clip, "cursor": cursor + useful, "done_parts": part_no,
               "last_useful": useful})

        def window(tensor, from_head):
            """Frames [start..start+use) for the plate, or the useful window
            for audio. A pinned head may extend before the prepared clip; those
            frames come from the previous clip, not from us, so we clamp."""
            if tensor is None:
                return None
            first = start if from_head else start + head
            return tensor[first:first + (use if from_head else max(0, useful))].clone()

        video = window(clip["source_video"], True)
        mask = window(clip["mask_video"], True)
        reference = window(clip["reference_video"], True)
        audio = None
        if clip["audio"] is not None:
            # ComfyUI AUDIO is {"waveform": [batch, channels, samples], "sample_rate": int}.
            # The useful window (no pinned head) is what reaches the final video,
            # so the concatenated sound matches the concatenated final picture.
            rate = int(clip["audio"]["sample_rate"])
            waveform = clip["audio"]["waveform"]
            sp_first = min(round((start + head) / fps * rate), waveform.shape[-1])
            sp_last = min(round((start + use) / fps * rate), waveform.shape[-1])
            audio = {"waveform": waveform[..., sp_first:sp_last].contiguous(),
                     "sample_rate": rate}

        return {"result": (video, mask, reference, clip["width"], clip["height"], use,
                           fps, audio, remainder, head),
                "ui": {"text": [self._label(cursor, total, useful, remainder is not None)]}}

    @staticmethod
    def _label(cursor, total, useful, has_remainder):
        got = _displayed_seconds(total) - _displayed_seconds(cursor)
        this = _displayed_seconds(cursor + useful) - _displayed_seconds(cursor)
        if not has_remainder:
            return f"got {got} s  ->  this {this} s  ->  done"
        nxt = _displayed_seconds(total) - _displayed_seconds(cursor + useful)
        # A chainable remainder is >= 5 frames, which rounds to 0 s; show "<1 s"
        # so the user never sees a remainder of "0 s" that is not actually empty.
        nxt_label = "<1 s" if nxt == 0 else f"{nxt} s"
        return f"got {got} s  ->  this {this} s  ->  next {nxt_label}"


NODE_CLASS_MAPPINGS = {"H3PartSplitter": H3PartSplitter}
NODE_DISPLAY_NAME_MAPPINGS = {"H3PartSplitter": "H3 Part Splitter"}
