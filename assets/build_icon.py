from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFilter
out=Path(__file__).resolve().parent
size=1024
y,x=np.mgrid[0:size,0:size]/size
def spot(x0,y0,w):
 return np.exp(-((x-x0)**2+(y-y0)**2)/w**2)[:,:,None]
base=np.array([64.,41.,182.])+spot(.18,.01,.60)*[91,42,69]+spot(.95,.93,.57)*[-37,35,63]+spot(.78,.08,.43)*[84,61,57]+spot(.09,.86,.33)*[33,-20,13]
image=Image.fromarray(np.clip(base,0,255).astype('uint8'))
mask=Image.new('L',image.size)
d=ImageDraw.Draw(mask);d.rounded_rectangle((28,28,996,996),235,fill=255)
image.putalpha(mask)
d=ImageDraw.Draw(image,'RGBA')
d.rounded_rectangle((32,32,992,992),232,outline=(255,255,255,70),width=6)
def mark(n):
 layer=Image.new('L',(size,size));draw=ImageDraw.Draw(layer)
 for i,(center,half) in enumerate(((207,87),(360,278),(513,192),(666,117),(819,45))):
  r=47 if n>=32 else 51
  draw.rounded_rectangle((center-r,512-half-r,center+r,512+half+r),r,fill=255)
 return layer
def render(n):
 shape=mark(n)
 im=image.copy()
 shade=Image.new('RGBA',im.size,(28,7,97,0))
 shadow=Image.new('L',im.size);shadow.paste(shape,(0,24))
 shade.putalpha(shadow.filter(ImageFilter.GaussianBlur(26)).point(lambda a:a*.47))
 im.alpha_composite(shade)
 fg=Image.fromarray((np.ones((size,size,3))*[252,252,255] - (y[:,:,None]**2)*[62,36,0]).astype('uint8'))
 fg.putalpha(shape);im.alpha_composite(fg)
 return im.resize((n,n),Image.Resampling.LANCZOS)
render(512).save(out/'shengying.png')
sizes=[16,20,24,32,40,48,64,96,128,256]
render(256).save(out/'shengying.ico',format='ICO',append_images=[render(n) for n in sizes[:-1]],sizes=[(n,n) for n in sizes])
