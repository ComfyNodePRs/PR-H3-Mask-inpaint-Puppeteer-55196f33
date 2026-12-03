"""Use ComfyUI's native video upload storage and decoder."""
from pathlib import Path
import io

import folder_paths


NO_FILE = ""
VIDEO_SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v", ".mpg", ".mpeg", ".mts", ".m2ts"}


def video_files():
    root = Path(folder_paths.get_input_directory())
    names = [p.name for p in root.iterdir() if p.is_file()] if root.is_dir() else []
    known = set(folder_paths.filter_files_content_types(names, ["video"]))
    known.update(n for n in names if Path(n).suffix.lower() in VIDEO_SUFFIXES)
    return [NO_FILE, *sorted(known, key=str.casefold)]


def input_path(file):
    """Resolve an uploaded file inside ComfyUI/input, not output, temp or absolute paths."""
    if not isinstance(file, str) or not file:
        raise ValueError("Choose a video file in the node or connect an IMAGE batch.")
    if file.endswith(" [input]"):
        file = file[:-8]
    root = Path(folder_paths.get_input_directory()).resolve()
    relative = Path(file)
    if relative.anchor or ".." in relative.parts:
        raise ValueError("Choose a video inside the ComfyUI input folder.")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Video not found in ComfyUI/input: {file}")
    return path


def fingerprint(path):
    st = path.stat()
    return (str(path), st.st_mtime_ns, st.st_size)


def decode_video(path):
    try:
        from comfy_api.input_impl import VideoFromFile
    except ImportError as exc:
        raise RuntimeError("Built-in video loading requires ComfyUI's native Load Video support. "
                           "Update ComfyUI or connect a VHS IMAGE batch.") from exc

    try:
        components = VideoFromFile(str(path)).get_components()
        fps = float(components.frame_rate)
        if not len(components.images):
            raise ValueError("the video stream has no frames")
        return components.images, {"loaded_fps": fps}, components.audio
    except Exception as exc:
        raise ValueError(f"Could not decode {path.name}: {exc}") from exc


def first_frame_preview(path):
    """A small still image for formats the browser cannot play directly."""
    import av

    with av.open(str(path), mode="r") as source:
        frame = next(source.decode(video=0), None)
        if frame is None:
            raise ValueError("the video stream has no frames")
        image = frame.to_image()
    image.thumbnail((640, 480))
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=82)
    return out.getvalue()
