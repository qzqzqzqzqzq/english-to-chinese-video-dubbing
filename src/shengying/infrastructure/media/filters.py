"""FFmpeg filter expressions for an already resolved canvas."""

from shengying.domain.layout import Geometry


def video_filter(geo: Geometry):
    video = f"pad={geo.width}:{geo.height}:0:0:black"
    w, h = geo.video_width, geo.video_height
    if (w, h) != (geo.width, geo.height):
        # Reverse the small SAR adjustment made by scale when rounding to even pixels.
        video += f",scale={w}:{h}:flags=lanczos,setsar=sar*{w * geo.height}/{geo.width * h}:max=65535"
    # Clip overflow before padding. FFmpeg pad alone cannot accept negative offsets.
    x, y = max(0, geo.left), max(0, geo.video_top)
    cw = min(geo.width, geo.left + w) - x
    ch = min(geo.height, geo.video_top + h) - y
    if (cw, ch) != (w, h):
        video += f",crop={cw}:{ch}:{x - geo.left}:{y - geo.video_top}"
    if (cw, ch) != (geo.width, geo.height):
        video += f",pad={geo.width}:{geo.height}:{x}:{y}:black"
    return video


def filters(geo: Geometry):
    return (
        f"[0:v:0]{video_filter(geo)}[picture];"
        f"[picture][2:v:0]overlay=x=0:y={geo.top}:eof_action=repeat:format=yuv420[out]"
    )
