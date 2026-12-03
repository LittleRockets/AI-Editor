import os
from pathlib import Path

def cjk_font():
    for path in [os.getenv("AI_EDITOR_CJK_FONT", ""), "C:/Windows/Fonts/msyh.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"]:
        if path and Path(path).is_file():
            return path
    return None
