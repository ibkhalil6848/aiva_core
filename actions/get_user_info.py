from user_info.user_info import load_user_info as _load_face_db


def get_user_info(parameters: dict) -> str:
    _type = parameters.get("type", "")
    _id = parameters.get("id", "")

    known = _load_face_db()
    print(known)
    if _type == "all":
        return f"{known}"
    else:
        if _id in known:
            userInfo = known[_id]
            return f"{userInfo}"
        else:
            return f"No information found for this id: {_id}"