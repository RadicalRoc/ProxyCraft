"""Edition-locked illustration search. Only public set and collector IDs go online."""

import hashlib
import html
import io
import os
import re
import time
import unicodedata
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from urllib.request import build_opener, HTTPRedirectHandler, Request

from PIL import Image, ImageCms, ImageOps
from photocraft_catalog import HOME, cv2, np, fetch

LIBRARY = HOME / "Artworks"
CACHE = HOME / "art-cache"
_gate = Lock()
_last = 0.0


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(path, limit):
    global _last
    with _gate:
        time.sleep(max(0, _last + 0.7 - time.monotonic()))
        _last = time.monotonic()
        request = Request("https://www.mtgpics.com/" + path,
            headers={"User-Agent":"ProxyshopPhotoCraft/0.6 (github.com/RadicalRoc/Proxyshop)"})
        with build_opener(NoRedirect()).open(request,timeout=7) as reply:
            data = reply.read(limit+1)
    if not data or len(data)>limit:
        raise ValueError("Bildquelle zu groß oder leer")
    return data


def normalized(value):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD",value).lower())


def picture_paths(page, card):
    title=re.search(r"<title>(.*?)</title>",page,re.I|re.S)
    if not title or normalized(html.unescape(re.split(r"\s+-\s+mtgpics",title[1],flags=re.I)[0]))!=normalized(card["name"]):
        return []
    artist=normalized(card.get("artist") or "")
    if not artist or artist not in normalized(html.unescape(re.sub("<[^>]+>"," ",page))):
        return []
    keys=re.findall(r"""pics/art_th/([a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp))(?=[\s'">])""",page,re.I)
    return list(dict.fromkeys("pics/art/"+key for key in keys))[:2]


def rgb(file):
    with Image.open(file) as im:
        if im.width*im.height > 42000000 or max(im.size)>14000:
            raise ValueError("Bild zu groß")
        im=ImageOps.exif_transpose(im)
        if im.info.get("icc_profile"):
            return ImageCms.profileToProfile(im,ImageCms.ImageCmsProfile(io.BytesIO(im.info["icc_profile"])),ImageCms.createProfile("sRGB"),outputMode="RGB")
        return im.convert("RGB")


def align(reference, candidate):
    """Register matching features and sample only the original printed field of view."""
    w,h=reference.size
    if candidate.width<w*1.14 or candidate.height<h*1.14:
        return None
    detector=cv2.SIFT_create(nfeatures=2400,contrastThreshold=0.022)
    a=np.asarray(reference.convert("L"))
    factor=min(1,1800/max(candidate.size))
    thumb=candidate.resize(tuple(round(x*factor) for x in candidate.size),Image.Resampling.LANCZOS)
    b=np.asarray(thumb.convert("L"))
    ka,da=detector.detectAndCompute(a,None)
    kb,db=detector.detectAndCompute(b,None)
    if da is None or db is None or len(db)<2:
        return None
    pairs=[p for p,q in cv2.BFMatcher().knnMatch(da,db,k=2) if p.distance<0.73*q.distance]
    if len(pairs)<18:
        return None
    src=np.float32([ka[p.queryIdx].pt for p in pairs])
    dst=np.float32([kb[p.trainIdx].pt for p in pairs])/factor
    matrix,good=cv2.estimateAffine2D(src,dst,ransacReprojThreshold=3/factor)
    if matrix is None or good.sum()<max(16,len(pairs)*0.63):
        return None
    points=src[good.ravel()>0]
    if cv2.contourArea(cv2.convexHull(points))<w*h*0.13:
        return None
    sx,sy=matrix[0,0],matrix[1,1]
    if min(sx,sy)<1.14 or abs(sx/sy-1)>0.045 or max(abs(matrix[0,1]),abs(matrix[1,0]))>0.012*sx:
        return None
    # Ignore subpixel rotation estimates. Permit a tiny edge discrepancy, no missing content.
    left,top=np.median(dst[good.ravel()>0]-points*[sx,sy],axis=0)
    if left < -0.015*w*sx or top < -0.015*h*sy or left+w*sx>candidate.width+0.015*w*sx or top+h*sy>candidate.height+0.015*h*sy:
        return None
    scale=min(sx,sy)
    size=round(w*scale),round(h*scale)
    mat=np.float64([[sx*w/size[0],0,left],[0,sy*h/size[1],top]])
    aligned=Image.fromarray(cv2.warpAffine(np.asarray(candidate),mat,size,
            flags=cv2.INTER_LANCZOS4|cv2.WARP_INVERSE_MAP,borderMode=cv2.BORDER_REPLICATE))
    sample=aligned.resize((w,h),Image.Resampling.LANCZOS)
    blurred=[cv2.GaussianBlur(np.asarray(im),(9,9),2).astype(np.float32) for im in (reference,sample)]
    delta=np.abs(blurred[0]-blurred[1])
    if delta.mean()>27 or np.mean(delta.max(2)>65)>0.07:
        return None
    g1,g2=[cv2.cvtColor(x,cv2.COLOR_RGB2GRAY) for x in blurred]
    if cv2.matchTemplate(g1,g2,cv2.TM_CCOEFF_NORMED)[0,0]<0.94:
        return None
    # Reject soft enlargements that already lose edges at reference size.
    def detail(img):
        return cv2.Laplacian(cv2.GaussianBlur(img,(5,5),1),cv2.CV_32F).std()
    if detail(np.asarray(sample.convert("L")))<0.70*detail(a):
        return None
    return aligned


def identity(card):
    code=str(card.get("set","")).lower()
    number=str(card.get("collector_number","")).lower()
    if re.fullmatch("[a-z0-9]{2,8}",code) and re.fullmatch("[a-z0-9-]{1,14}",number):
        return code,number
    return None


def store_result(path, image):
    path.parent.mkdir(exist_ok=True,parents=True)
    with NamedTemporaryFile(dir=path.parent,delete=False) as handle:
        temp=Path(handle.name)
    try:
        if image is not None:
            image.save(temp,format="PNG",compress_level=2)
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


def remote(card,ref,reference_bytes):
    code,num=identity(card)
    if not num.isdigit() or not card.get("artist") or not card.get("name"):
        return None,"keine eindeutige Kennung"
    key=hashlib.sha256(reference_bytes+repr((code,num,card["artist"],card["name"])).encode()).hexdigest()
    cached=CACHE/(key+".png")
    miss=cached.with_suffix(".miss")
    if cached.is_file():
        try:
            return rgb(cached),"MTGPics"
        except (ValueError,OSError):
            pass
    if miss.exists() and time.time()-miss.stat().st_mtime<86400:
        return None,"kein sicherer Treffer"
    page=download("card?ref="+code+num.zfill(3),1500000).decode("utf8","replace")
    best=None
    for path in picture_paths(page,card):
        result=align(ref,rgb(io.BytesIO(download(path,20000000))))
        if result and (not best or result.width>best.width):
            best=result
    if best:
        store_result(cached,best)
        return best,"MTGPics"
    store_result(miss,None)
    return None,"kein sicherer Treffer"


def select(card, online=True, extracted=None):
    url=card.get("image_uris",{}).get("art_crop")
    if not url and not extracted:
        raise ValueError("Für diese Ausgabe wird eine eigene Illustration benötigt.")
    data=extracted.read_bytes() if extracted else fetch(url,"jpg",30*86400)
    ref=rgb(io.BytesIO(data))
    best=ref
    source="Scryfall"
    ident=identity(card)
    if not ident:
        return best,source
    code,num=ident
    for suffix in (".png",".jpg",".jpeg",".webp",".tif",".tiff"):
        path=LIBRARY/(code+"-"+num+("-back" if card.get("_side") else "")+suffix)
        if path.is_file():
            try:
                local=align(ref,rgb(path))
                if local and local.width>best.width:
                    best,source=local,"Lokal"
            except (OSError,ValueError,cv2.error,Image.DecompressionBombError,ImageCms.PyCMSError):
                continue
    if online:
        try:
            found,reason=remote(card,ref,data)
            if found and found.width>best.width:
                best,source=found,"MTGPics"
            elif not found and best is ref:
                source+=" · "+reason
        except (OSError,ValueError,cv2.error,Image.DecompressionBombError,ImageCms.PyCMSError):
            if best is ref:
                source+=" · MTGPics nicht verfügbar"
    return best,source

def native_ppi(size, frame=(2552,1856)):
    return round(1200*min(p/(edge+8) for p,edge in zip(size,frame)))


def auto_needed(size,dpi):
    return native_ppi(size)<min(600,dpi)


def source_line(size,source):
    return f"Motiv · {source} · {size[0]} × {size[1]} px"


def sharpen_image(image,dpi):
    """Small, bounded changes to luminance at print scale, in overlapping strips."""
    if image.mode!="RGB":
        return image
    a=np.asarray(image)
    out=np.empty_like(a)
    sigma=max(0.65,dpi/1100)
    pad=round(5*sigma)+1
    for top in range(0,image.height,192):
        end=min(top+192,image.height)
        start=max(0,top-pad)
        strip=a[start:end+pad]
        luma,cr,cb=cv2.split(cv2.cvtColor(strip,cv2.COLOR_RGB2YCrCb))
        y=luma.astype(np.float32)
        diff=y-cv2.GaussianBlur(y,(0,0),sigma)
        strength=np.clip((np.abs(diff)-1.4)/4,0,1)*np.clip((y-20)/42,0,1)*np.clip((247-y)/22,0,1)
        strength[(cr>=132)&(cr<=178)&(cb>=75)&(cb<=126)]*=0.35
        delta=np.rint(np.clip(diff*strength*0.48,-7,7)).astype(np.int16)
        result=np.clip(strip.astype(np.int16)+delta[:,:,None],0,255).astype(np.uint8)
        out[top:end]=result[top-start:end-start]
    return Image.fromarray(out)


def finish_art(path, dest, dpi, size, sharpen):
    with Image.open(path) as im:
        patch=ImageOps.fit(im.convert("RGB"),size,Image.Resampling.LANCZOS)
    if sharpen:
        patch=sharpen_image(patch,dpi)
    file=dest/"Illustration.png"
    patch.save(file,compress_level=2)
    return file


def printer_transform(path):
    if not path:
        return None
    try:
        profile=ImageCms.getOpenProfile(str(path))
        if profile.profile.device_class.strip()!="prtr" or profile.profile.xcolor_space.strip()!="RGB":
            raise ValueError("Ein gemessenes RGB-Druckerprofil für das verwendete Papier wählen.")
        return ImageCms.buildTransformFromOpenProfiles(ImageCms.createProfile("sRGB"),profile,
            "RGB","RGB",renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC,
            flags=ImageCms.Flags.BLACKPOINTCOMPENSATION)
    except (OSError, ImageCms.PyCMSError) as exc:
        raise ValueError("Das RGB-Druckerprofil kann nicht gelesen werden.") from exc
