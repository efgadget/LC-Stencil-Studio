"""Non-destructive axis-aligned material strips and connectivity diagnostics.

Coordinates address source pixel cells. A bridge width is a whole number of
pixels across the strip; CAD conversion uses the perpendicular physical scale.
"""
from array import array
from collections import deque
from dataclasses import dataclass, asdict
import math

from core.raster_processing import MAX_PREVIEW_PIXELS

MAX_BRIDGES = 500
MAX_COMPONENTS = 100_000
MAX_CANDIDATES = 100_000


@dataclass(frozen=True)
class Bridge:
    x1: int
    y1: int
    x2: int
    y2: int
    width_px: int

    @property
    def horizontal(self):
        return self.y1 == self.y2

    def rect(self):
        """Half-open rectangle of the exact white raster stroke."""
        left = (self.width_px-1)//2
        right = self.width_px-left
        if self.horizontal:
            return min(self.x1,self.x2), self.y1-left, max(self.x1,self.x2)+1, self.y1+right
        return self.x1-left, min(self.y1,self.y2), self.x1+right, max(self.y1,self.y2)+1

    def moved(self, dx, dy):
        return Bridge(self.x1+dx,self.y1+dy,self.x2+dx,self.y2+dy,self.width_px)

    def state(self):
        return asdict(self)


@dataclass
class Connectivity:
    labels: array
    edge_connected: tuple

    @property
    def islands(self):
        return self.edge_connected.count(False)

    @property
    def exterior(self):
        return self.edge_connected.count(True)

    def disconnected_mask(self):
        edge = self.edge_connected
        return bytes(255 if label>=0 and not edge[label] else 0 for label in self.labels)


def _check_mask(mask,w,h):
    if (type(w) is not int or type(h) is not int or w<=0 or h<=0 or w*h>MAX_PREVIEW_PIXELS):
        raise ValueError("Dimensioni non valide (massimo 2 milioni di pixel)")
    if not isinstance(mask,bytes) or len(mask)!=w*h or mask.count(0)+mask.count(255)!=len(mask):
        raise ValueError("Maschera binaria non valida")


def connectivity(mask,w,h):
    """4-connected white material; edge-connected components are retained."""
    _check_mask(mask,w,h)
    n=w*h
    labels=array("i",[-1])*n
    edge_connected=[]
    for start in range(n):
        if not mask[start] or labels[start]>=0:
            continue
        label=len(edge_connected)
        if label>=MAX_COMPONENTS:
            raise ValueError("Troppe regioni: pulisci i piccoli dettagli della maschera")
        q=deque([start])
        labels[start]=label
        edge=False
        while q:
            p=q.popleft()
            x=p%w
            if x==0 or x==w-1 or p<w or p>=n-w:
                edge=True
            for other in (p-1 if x else -1,p+1 if x<w-1 else -1,p-w if p>=w else -1,p+w if p+w<n else -1):
                if other>=0 and mask[other] and labels[other]<0:
                    labels[other]=label
                    q.append(other)
        edge_connected.append(edge)
    return Connectivity(labels,tuple(edge_connected))


def pixels_for_mm(mm,scale):
    if (type(mm) not in (int,float) or type(scale) not in (int,float)
            or not math.isfinite(mm) or not math.isfinite(scale) or mm<=0 or scale<=0
            or mm/scale>MAX_PREVIEW_PIXELS):
        raise ValueError("Larghezza del ponticello non valida")
    # Round up conservatively; compensate only floating-point roundoff.
    return max(1,math.ceil(mm/scale-1e-9))


def parse_bridges(values):
    if not isinstance(values,(list,tuple)) or len(values)>MAX_BRIDGES:
        raise ValueError(f"Elenco ponticelli non valido (massimo {MAX_BRIDGES})")
    result=[]
    for item in values:
        if not isinstance(item,dict) or set(item)!={"x1","y1","x2","y2","width_px"}:
            raise ValueError("Dati ponticello non validi")
        if any(type(x) is not int for x in item.values()):
            raise ValueError("Coordinate ponticello non valide")
        result.append(Bridge(**item))
    return tuple(result)


def _validate_bridge(bridge,base,w,h):
    if not isinstance(bridge,Bridge) or any(type(v) is not int for v in asdict(bridge).values()):
        raise ValueError("Coordinate ponticello non valide")
    x1,y1,x2,y2,px=bridge.x1,bridge.y1,bridge.x2,bridge.y2,bridge.width_px
    if not (0<=x1<w and 0<=x2<w and 0<=y1<h and 0<=y2<h and 1<=px<=max(w,h)):
        raise ValueError("Ponticello fuori dall'immagine")
    if (x1==x2)==(y1==y2):
        raise ValueError("Seleziona due estremi distinti orizzontali o verticali")
    left,top,right,bottom=bridge.rect()
    if left<0 or top<0 or right>w or bottom>h:
        raise ValueError("La larghezza del ponticello supera il bordo dell'immagine")
    if not base[y1*w+x1] or not base[y2*w+x2]:
        raise ValueError("Entrambi gli estremi devono trovarsi sul materiale bianco")
    if not any(base[y*w+left:y*w+right].count(0) for y in range(top,bottom)):
        raise ValueError("Il ponticello non attraversa alcuna zona da rimuovere")


def render_bridges(base,w,h,bridges):
    """Rebuild from the original binary mask, never from an already painted mask."""
    _check_mask(base,w,h)
    if not isinstance(bridges,(tuple,list)) or len(bridges)>MAX_BRIDGES:
        raise ValueError(f"Massimo {MAX_BRIDGES} ponticelli")
    result=bytearray(base)
    seen=set()
    work=0
    for b in bridges:
        _validate_bridge(b,base,w,h)
        rect=b.rect()
        if rect in seen:
            raise ValueError("Ponticello duplicato")
        seen.add(rect)
        left,top,right,bottom=rect
        work+=(right-left)*(bottom-top)
        if work>MAX_PREVIEW_PIXELS*10:
            raise ValueError("Troppi ponticelli sovrapposti")
        line=b"\xff"*(right-left)
        for y in range(top,bottom):
            result[y*w+left:y*w+right]=line
    return bytes(result)


def suggest_bridges(base,w,h,width_mm,scale_x,scale_y,orientation="shortest"):
    """Find straight black gaps between white regions, then join them to
    edge-connected material via a deterministic minimum-cost forest.
    """
    if orientation not in ("horizontal","vertical","shortest"):
        raise ValueError("Orientamento non valido")
    info=connectivity(base,w,h)
    if not info.exterior or not info.islands:
        return ()
    px_h,pix_v=pixels_for_mm(width_mm,scale_y),pixels_for_mm(width_mm,scale_x)
    labels=info.labels
    best={}
    def candidate(a,b,x1,y1,x2,y2,px):
        if a<0 or b<0 or a==b or (info.edge_connected[a] and info.edge_connected[b]):
            return
        bridge=Bridge(x1,y1,x2,y2,px)
        l,t,r,bot=bridge.rect()
        if l<0 or t<0 or r>w or bot>h:
            return
        horizontal=bridge.horizontal
        distance=(abs(x2-x1)*scale_x if horizontal else abs(y2-y1)*scale_y)
        penalty=3 if (orientation=="horizontal" and not horizontal or orientation=="vertical" and horizontal) else 1
        score=distance*penalty
        key=(min(a,b),max(a,b))
        rank=(score,distance,y1,x1,y2,x2)
        if key not in best or rank<best[key][0]:
            best[key]=(rank,bridge)
        if len(best)>MAX_CANDIDATES:
            raise ValueError("Troppe possibili connessioni: pulisci la maschera")
    for y in range(h):
        previous=-1
        for x in range(w):
            p=y*w+x
            if labels[p]>=0:
                if previous>=0 and x-previous>1:
                    candidate(labels[y*w+previous],labels[p],previous,y,x,y,px_h)
                previous=x
    for x in range(w):
        previous=-1
        for y in range(h):
            p=y*w+x
            if labels[p]>=0:
                if previous>=0 and y-previous>1:
                    candidate(labels[previous*w+x],labels[p],x,previous,x,y,pix_v)
                previous=y
    # Merge all exterior components via virtual material outside the image.
    parent=list(range(len(info.edge_connected)))
    def find(a):
        while parent[a]!=a:
            parent[a]=parent[parent[a]]
            a=parent[a]
        return a
    anchor=next(i for i,v in enumerate(info.edge_connected) if v)
    for i,edge in enumerate(info.edge_connected):
        if edge: parent[i]=anchor
    chosen=[]
    for (a,b),(_,bridge) in sorted(best.items(),key=lambda item:(item[1][0],item[0])):
        ra,rb=find(a),find(b)
        if ra!=rb:
            parent[rb]=ra
            chosen.append((a,bridge))
    root=find(anchor)
    connected=list({b.rect():b for a,b in chosen if find(a)==root}.values())
    if len(connected)>MAX_BRIDGES:
        raise ValueError(f"Servirebbero più di {MAX_BRIDGES} ponticelli; pulisci la maschera")
    return tuple(connected)


class BridgeEditSession:
    """Immutable working bridge list and bounded history."""
    def __init__(self, base,w,h,bridges=()):
        self.base,self.width,self.height=base,w,h
        self.bridges=tuple(bridges)
        self.mask=render_bridges(base,w,h,self.bridges)
        self.before=connectivity(base,w,h)
        self.info=self.before if not self.bridges else connectivity(self.mask,w,h)
        self._undo=[]
        self._redo=[]

    def _set(self,bridges):
        new=tuple(bridges)
        if new==self.bridges:
            return False
        mask=render_bridges(self.base,self.width,self.height,new)
        info=connectivity(mask,self.width,self.height)
        self._undo=(self._undo+[self.bridges])[-30:]
        self._redo.clear()
        self.bridges,self.mask,self.info=new,mask,info
        return True

    def add(self,bridge):
        return self._set(self.bridges+(bridge,))

    def change(self,index,bridge):
        if not 0<=index<len(self.bridges): raise ValueError("Seleziona un ponticello")
        values=list(self.bridges)
        values[index]=bridge
        return self._set(values)

    def remove(self,index):
        if not 0<=index<len(self.bridges): raise ValueError("Seleziona un ponticello")
        return self._set(self.bridges[:index]+self.bridges[index+1:])

    def auto(self,mm,sx,sy,orientation):
        return self._set(suggest_bridges(self.base,self.width,self.height,mm,sx,sy,orientation))

    def clear(self):
        return self._set(())

    def _restore(self,source,dest):
        if not source: return False
        new=source[-1]
        mask=render_bridges(self.base,self.width,self.height,new)
        info=connectivity(mask,self.width,self.height)
        source.pop()
        dest.append(self.bridges)
        self.bridges,self.mask,self.info=new,mask,info
        return True

    def undo(self): return self._restore(self._undo,self._redo)
    def redo(self): return self._restore(self._redo,self._undo)
