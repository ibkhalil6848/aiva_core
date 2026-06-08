
def _image_control(media, action, path) -> str:
    try:
        if action == "open":
            media.open_image(path)
        elif action == "close":
            media.close()
        return f"[MEDIA_CONTROL] status: success - {action} "
    except Exception as e:
        return f"[MEDIA_CONTROL] status: failed - {e}"

def _audio_control(media, action, path) -> str:
    try:
        if action == "open":
            media.play(path)
        elif action == "play":
            media.play(path)
        elif action == "pause":
            media.pause()
        elif action == "stop":
            media.stop()
        elif action == "close":
            media.stop()
        return f"[MEDIA_CONTROL] status: success - {action} "
    except Exception as e:
        return f"[MEDIA_CONTROL] status: failed - {e}"

def _video_control(media, action, path) -> str:
    try:
        if action == "open":
            media.play(path)
        elif action == "play":
            media.play(path)
        elif action == "pause":
            media.pause()
        elif action == "stop":
            media.stop()
        elif action == "close":
            media.stop()
        return f"[MEDIA_CONTROL] status: success - {action} "
    except Exception as e:
        return f"[MEDIA_CONTROL] status: failed - {e}"



def media_control(
    parameters: dict,
    media,
) -> str:
    parameters = parameters or {}
    print(f"[CMD] Received parameters: {parameters}")
    action    = parameters.get("action", "").strip()
    type = parameters.get("type", "").strip()
    path = parameters.get("path", "").strip()
    result = None
    if type == "image":
        result = _image_control(media.image, action, path)
    elif type == "audio":
        result = _audio_control(media.audio, action, path)
    elif type == "video":
        result = _video_control(media.video, action, path)
    else:
        result = f"[MEDIA_CONTROL] status: failed - Unsupported media type: {type}"
    return result or f"[MEDIA_CONTROL] status: failed"