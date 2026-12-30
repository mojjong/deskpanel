"""Render Windows and Studio branding from the Android launcher source."""
from pathlib import Path
from deskpanel.resources import asset_root
import re
import sys
import xml.etree.ElementTree as ET

NS="{http://schemas.android.com/apk/res/android}"
ICON_FILES=("deskpanel_icon_foreground.xml","icon_colors.xml")


def _launcher_files():
    if getattr(sys,"frozen",False):
        folder=Path(sys._MEIPASS)/"brand"
        return tuple(folder/name for name in ICON_FILES)
    res=asset_root()/"android"/"app"/"src"/"main"/"res"
    return res/"drawable"/ICON_FILES[0],res/"values"/ICON_FILES[1]


def _polygons(path):
    """The launcher uses closed filled paths with line/quadratic commands.

    Refuse unsupported/new syntax rather than silently invent another icon.
    """
    token=re.compile(r"[MLHVQZ]|-?(?:\d+(?:\.\d*)?|\.\d+)")
    if re.sub(r"[\s,]+","",token.sub("",path)):
        raise ValueError("unsupported Android launcher vector command")
    values=token.findall(path)
    polygons=[];pts=[];i=0
    def number():
        nonlocal i
        n=float(values[i]);i+=1;return n
    while i<len(values):
        cmd=values[i];i+=1
        if cmd=="M":
            if pts:raise ValueError("unclosed launcher path")
            pts=[(number(),number())]
        elif cmd in ("L","H","V","Q") and pts:
            x,y=pts[-1]
            if cmd=="L":pts.append((number(),number()))
            elif cmd=="H":pts.append((number(),y))
            elif cmd=="V":pts.append((x,number()))
            else:
                a,b,c,d=number(),number(),number(),number()
                for j in range(1,17):
                    t=j/16;u=1-t
                    pts.append((u*u*x+2*u*t*a+t*t*c,u*u*y+2*u*t*b+t*t*d))
        elif cmd=="Z" and pts:
            polygons.append(pts);pts=[]
        else:raise ValueError("invalid Android launcher vector")
    if pts:raise ValueError("unclosed launcher path")
    return polygons


def make_icon(size=256, *, adaptive=False):
    """Same Android glyph/colors, with the original Windows rounded mask.

    Windows uses a slightly larger safe-area mark for 16px Explorer/tray
    legibility; the panel glyph and paths are the launcher artwork itself.
    """
    from PIL import Image,ImageDraw
    fg,bg=_launcher_files()
    vector=ET.parse(fg).getroot()
    background=ET.parse(bg).find("color[@name='deskpanel_icon_background']").text
    w=float(vector.attrib[NS+"viewportWidth"])
    h=float(vector.attrib[NS+"viewportHeight"])
    if (w,h)!=(108,108):raise ValueError("expected 108-unit launcher viewport")
    scale=6
    image=Image.new("RGBA",(108*scale,108*scale),(0,0,0,0))
    draw=ImageDraw.Draw(image)
    if adaptive:draw.rectangle((0,0,108*scale,108*scale),fill=background)
    else:draw.rounded_rectangle((3*scale,3*scale,105*scale,105*scale),radius=23*scale,fill=background)
    zoom=1 if adaptive else 1.42
    for layer in vector:
        if layer.tag!="path":raise ValueError("unsupported launcher vector layer")
        for points in _polygons(layer.attrib[NS+"pathData"]):
            draw.polygon([(round((54+(x-54)*zoom)*scale),round((54+(y-54)*zoom)*scale))
                          for x,y in points],fill=layer.attrib[NS+"fillColor"])
    return image.resize((size,size),Image.Resampling.LANCZOS)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--png",type=Path)
    args=parser.parse_args()
    args.output.parent.mkdir(parents=True,exist_ok=True)
    logo=make_icon(256)
    logo.save(args.output,sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
    if args.png:
        args.png.parent.mkdir(parents=True,exist_ok=True)
        logo.save(args.png)
