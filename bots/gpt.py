"""Ricochet Rumble: geometric fire control and receding-horizon evasion."""
import math
import heapq
from functools import lru_cache
from ricochet.bot import run
from ricochet.engine import DIRS, Bullet, bullet_substep, tank_move, heading_to, turn_toward

# A ray segment stores start tick, end tick, origin, and velocity in cells/tick.
# Trace straight flights in batches. Wall hits are still quantized to the
# engine's substeps, including the lost component of motion on a bounce.
class Field:
    def __init__(self, maze):
        self.maze = maze
        self.tiles = {}
        self.space={(i,j):len(maze.neighbors(i,j)) for i in range(maze.w) for j in range(maze.h)}
        self.rects = {}
        for pad in (0.04, 0.01):
            self.rects[pad] = [(a-pad,b-pad,c+pad,d+pad) for a,b,c,d in maze.rects]

    def nearby(self, x, y, dx, dy, pad):
        i,j = int(x),int(y)
        key = i,j,dx >= 0,dy >= 0,pad
        vals = self.tiles.get(key)
        if vals is None:
            a,c = (i,i+4) if dx >= 0 else (i-3,i+1)
            b,d = (j,j+4) if dy >= 0 else (j-3,j+1)
            vals = self.tiles[key] = tuple(r for r in self.rects[pad]
                if r[0]<c and r[2]>a and r[1]<d and r[3]>b)
        return vals

    @lru_cache(maxsize=2500)
    def ray(self, x, y, h, weapon='bullet', ticks=140):
        ux,uy = DIRS[h//6]
        if weapon == 'laser':
            speed,unit,limit,pad = 0.04,1,350,0.01
        elif weapon == 'scatter':
            speed,unit,limit,pad = 0.24,3,72,0.04
        else:
            speed,unit,limit,pad = 0.18,3,3*ticks,0.04
        dx,dy = ux*speed/unit,uy*speed/unit
        ix = 1/dx if dx else 0
        iy = 1/dy if dy else 0
        chunk = int(2.99/max(abs(dx),abs(dy)))
        n = bounces = start = 0
        sx,sy = x,y
        result = []
        while n < limit:
            count = min(chunk,limit-n)
            first = count+1
            flipx = flipy = False
            for a,b,c,d in self.nearby(x,y,dx,dy,pad):
                if dx > 0:
                    lo,hi = (a-x)*ix,(c-x)*ix
                elif dx < 0:
                    lo,hi = (c-x)*ix,(a-x)*ix
                elif a<x<c:
                    lo,hi = -99999,99999
                else:
                    continue
                if hi <= 1 or lo >= first:
                    continue
                if dy > 0:
                    low,high = (b-y)*iy,(d-y)*iy
                elif dy < 0:
                    low,high = (d-y)*iy,(b-y)*iy
                elif b<y<d:
                    low,high = -99999,99999
                else:
                    continue
                # Test y at its old coordinate for the x part of the move.
                hitx = max(1,math.floor(max(lo,low+1))+1)
                hity = max(1,math.floor(max(lo,low))+1)
                if hitx >= min(hi,high+1): hitx = count+2
                if hity >= min(hi,high): hity = count+2
                k = min(hitx,hity)
                if k > count or k > first:
                    continue
                if k < first:
                    first,flipx,flipy = k,False,False
                flipx |= hitx == k
                flipy |= hity == k
            if first > count:
                x += dx*count
                y += dy*count
                n += count
                continue
            k = first-1
            x += dx*k
            y += dy*k
            n += k
            if n>start:
                result.append((start/unit,n/unit,sx,sy,dx*unit,dy*unit))
            if flipx:
                # With x blocked, y is tested at the old x rather than new x.
                flipy = self.maze.point_hits(x,y+dy,pad)
            mx,my = (0 if flipx else dx),(0 if flipy else dy)
            result.append((n/unit,(n+1)/unit,x,y,mx*unit,my*unit))
            x += mx
            y += my
            n += 1
            start,sx,sy = n,x,y
            if flipx: dx,ix = -dx,-ix
            if flipy: dy,iy = -dy,-iy
            bounces += 1
            if weapon=='laser' and bounces>4: break
        if n>start:
            result.append((start/unit,n/unit,sx,sy,dx*unit,dy*unit))
        return result


    @lru_cache(maxsize=90)
    def cover_map(self,x,y):
        # Fraction of the firing circle reaching each cell. Includes corner
        # and bank approaches, so a thin intervening wall can still be poor
        # cover when a nearby opening gives the shooter another line.
        hits={}
        for h in range(0,360,6):
            trace=self.ray(x,y,h,'laser')
            seen=set()
            for a,b,sx,sy,vx,vy in trace:
                if b-a<1.1: continue
                n=math.ceil((b-a)*.04/.35)
                for k in range(n+1):
                    u=(b-a)*k/n
                    seen.add((int(sx+vx*u),int(sy+vy*u)))
            for p in seen: hits[p]=hits.get(p,0)+1
        return hits


    @lru_cache(maxsize=400)
    def distances(self, i, j):
        return self.maze.distances_from(i,j)


def bound(v,lo,hi):
    return lo if v<lo else hi if v>hi else v


def angle_diff(h,target):
    return (target-h+180)%360-180


def seg_near(seg,x,y):
    a,b,sx,sy,vx,vy = seg
    u = bound(((x-sx)*vx+(y-sy)*vy)/(vx*vx+vy*vy+1e-20),0,b-a)
    dx,dy = sx+vx*u-x,sy+vy*u-y
    return dx*dx+dy*dy,a+u


def controls(h,x,y,tx,ty):
    aim = heading_to(x,y,tx,ty)
    delta = angle_diff(h,aim)
    if abs(delta)>114:
        rev = angle_diff(h,(aim+180)%360)
        return (-1 if abs(rev)<=60 else 0), (rev>0)-(rev<0)
    return (1 if abs(delta)<=66 else 0), (delta>0)-(delta<0)


def waypoint(field, x,y, gx,gy):
    cell,target = (int(x),int(y)),(int(gx),int(gy))
    if cell==target:
        return gx,gy
    dist = field.distances(*target)
    neighbors = field.maze.neighbors(*cell)
    nxt = min(neighbors,key=lambda p: (dist[p],(p[0]+0.5-x)**2+(p[1]+0.5-y)**2))
    tx,ty = nxt[0]+0.5,nxt[1]+0.5
    # Keep a radius of clearance at the inside corner of a turn.
    if nxt[0]!=cell[0] and abs(y-ty)>.23 and abs(x-(nxt[0]+cell[0]+1)*.5)<.33:
        tx = cell[0]+.5
    if nxt[1]!=cell[1] and abs(x-tx)>.23 and abs(y-(nxt[1]+cell[1]+1)*.5)<.33:
        ty = cell[1]+.5
    return tx,ty


class Enemy:
    def __init__(self,t,old,maze):
        self.t = t
        self.x,self.y,self.h = x,y,h = t['x'],t['y'],t['h']
        ox,oy,oh = old if old else (x,y,h)
        self.vx,self.vy = vx,vy = x-ox,y-oy
        ux,uy = DIRS[h//6]
        dot = vx*ux+vy*uy
        self.drive = drive = 1 if dot>.001 else -1 if dot<-.001 else 0
        self.steer = steer = angle_diff(oh,h)//6
        self.path = path = [(x,y)]
        for k in range(64):
            if k<4: h = (h+steer*6)%360
            x,y = tank_move(maze,x,y,h,drive)
            path.append((x,y))
        self.moving = abs(vx)+abs(vy)>.003



# Reachable opponent paths at two-tick intervals. A spatial lookup returns a
# bit for every still-safe path a shot intercepts; hitting different escape
# routes matters more than repeatedly covering an already threatened route.
STENCIL={}
for fx in range(4):
    for fy in range(4):
        STENCIL[fx,fy]=tuple(dx+192*dy for dx in range(-2,3) for dy in range(-2,3)
                             if ((dx-fx*.25)*.2)**2+((dy-fy*.25)*.2)**2<.29**2)

def predict_intent(t,e,field,live):
    # One branch follows objectives, another holds a firing position. In both
    # branches the driver can react to bullets already travelling toward it.
    x0,y0,h0=e.x,e.y,e.h
    ds=field.distances(int(x0),int(y0))
    goal=t.me['x'],t.me['y']
    options=[]
    if e.t['item'] is None:
        for it in t.items:
            c=int(it['x']),int(it['y'])
            cost=ds[c]-(7 if it['kind']=='laser' else 1)
            if cost<ds[int(goal[0]),int(goal[1])]+2: options.append((cost,it['id'],it))
    if options:
        it=min(options)[-1]
        goal=it['x'],it['y']
    positions=[]
    for branch in range(2):
        x,y,h=x0,y0,h0
        path=[(x,y)]
        action=(e.drive,e.steer)
        for k in range(72):
            if k%4==0:
                if branch==0:
                    tx,ty=waypoint(field,x,y,*goal)
                    a=heading_to(x,y,tx,ty)
                    s=turn_toward(h,a)
                    action=(1 if abs(angle_diff(h,a))<=42 else 0,s)
                    if math.hypot(x-goal[0],y-goal[1])<.48: action=(0,0)
                else:
                    action=(e.drive,e.steer if k<4 else 0) if k<12 else (0,0)
                near=[]
                for j in range(k,min(72,k+14)):
                    for bx,by in live[j]:
                        if (bx-x)**2+(by-y)**2<(.38+.06*(j-k+1))**2:
                            near.append((j-k,bx,by))
                if near:
                    def clearance(act):
                        xx,yy,hh=x,y,h
                        score=1.
                        points=[]
                        for j in range(near[-1][0]+1):
                            hh=(hh+act[1]*6)%360
                            xx,yy=tank_move(t.maze,xx,yy,hh,act[0])
                            points.append((xx,yy))
                        for j,bx,by in near:
                            px,py=points[j]
                            score=min(score,(px-bx)**2+(py-by)**2)
                        return score
                    if clearance(action)<.32**2:
                        action=max(ACTIONS,key=lambda z:min(.20,clearance(z)))
            h=(h+action[1]*6)%360
            x,y=tank_move(t.maze,x,y,h,action[0])
            path.append((x,y))
        positions.append(path)
    return positions


class Belief:
    def __init__(self,t,es,tracks,field):
        self.tick=t.tick
        self.grids=grids=[{} for _ in range(36)]
        self.count=0
        for e in es:
            if math.hypot(t.me['x']-e.x,t.me['y']-e.y)>8.5: continue
            live=[[] for _ in range(72)]
            incoming=[[] for _ in range(36)]
            for b in t.bullets:
                entry=tracks.get(b['id'])
                if entry is None: continue
                born,path=entry
                for j in range(min(72,len(path)-(t.tick-born))):
                    bx,by=path[t.tick-born+j][:2]
                    if (bx-e.x)**2+(by-e.y)**2<(.46+.06*j)**2 and (b['owner']!=e.t['id'] or b['armed'] or j>4):
                        live[j].append((bx,by))
                for k in range(36):
                    j=t.tick-born+2*k+1
                    if j>=len(path): break
                    mx,my=path[j][:2]
                    if abs(mx-e.x)+abs(my-e.y)<.52+.16*(k+1) and (b['owner']!=e.t['id'] or b['armed'] or k>2):
                        incoming[k].append((mx,my))
            opts=[(0,0,0,3),(e.drive,e.steer,4,4),(1,0,0,2),(-1,0,0,2)]
            opts += [(d,s,n,1) for d in (1,-1) for s in (-1,1) for n in (5,13)]
            for d,s,n,weight in opts:
                mask=((1<<weight)-1)<<self.count
                self.count+=weight
                x,y,h=e.x,e.y,e.h
                for k,g in enumerate(grids):
                    for j in range(2):
                        if 2*k+j<n: h=(h+6*s)%360
                        if d: x,y=tank_move(t.maze,x,y,h,d)
                    if any((x-bx)**2+(y-by)**2<.3**2 for bx,by in incoming[k]): break
                    ix,iy=round(x*20),round(y*20)
                    key=ix//4+192*(iy//4)
                    for off in STENCIL[ix%4,iy%4]:
                        z=key+off
                        g[z]=g.get(z,0)|mask

            for path,weight in zip(predict_intent(t,e,field,live),(8,5)):
                mask=((1<<weight)-1)<<self.count
                self.count+=weight
                for k,g in enumerate(grids):
                    x,y=path[2*k+2]
                    ix,iy=round(x*20),round(y*20)
                    key=ix//4+192*(iy//4)
                    for off in STENCIL[ix%4,iy%4]:
                        z=key+off
                        g[z]=g.get(z,0)|mask

    def score(self,path,delay):
        if not self.count or delay>=72: return 0.
        seen=0
        quality=0.
        grids=self.grids
        # Queries use the same temporal slices for either an immediate shot
        # or a planned shot after a few turns of alignment.
        for a,b,x,y,vx,vy in path:
            if a+delay>72: break
            k=max(0,math.ceil((a+delay)*.5)-1)
            end=min(36,int((b+delay)*.5))
            for j in range(k,end):
                u=2*j+2-delay-a
                if u<0: continue
                z=round((x+u*vx)*5)+192*round((y+u*vy)*5)
                hits=grids[j].get(z,0)&~seen
                if hits:
                    quality+=hits.bit_count()/(1+.032*(2*j+2))
                    seen|=hits
        return quality/32


shot_cache={}
def score_ray(path,enemies,delay,x,y,laser):
    key=id(path),delay
    out=shot_cache.get(key)
    if out is None or out[0] is not path:
        out=(path,evaluate_ray(path,enemies,delay,x,y,laser))
        shot_cache[key]=out
    return out[1]

def evaluate_ray(path, enemies, delay, x, y, laser):
    best = 0.
    recoil = 999
    for seg in path:
        a,b,sx,sy,vx,vy = seg
        length = b-a
        ex,ey = sx+vx*length,sy+vy*length
        if a>(5 if laser else 1.6) and abs(sx-x)<abs(vx)*length+.35 and abs(sy-y)<abs(vy)*length+.35:
            ds,at = seg_near(seg,x,y)
            if ds<(.248 if laser else .32)**2:
                recoil = min(recoil,at)
        if length<=.34:
            continue
        for e in enemies:
            if laser:
                tx,ty = e.path[min(64,1+delay)]
                if abs(tx-sx)>abs(ex-sx)+.28 or abs(ty-sy)>abs(ey-sy)+.28: continue
                ds,at = seg_near(seg,tx,ty)
                if ds<.24**2:
                    best = max(best,2.8-.6*ds/.24**2)
                continue
            i0,i1 = min(64,int(a+delay+0.5)),min(64,int(b+delay+0.5))
            px,py = e.path[i0]
            qx,qy = e.path[i1]
            # Closest approach between a straight portion of the bank shot
            # and the chord of the enemy's predicted movement.
            if (max(sx,ex)+.45>=min(px,qx) and min(sx,ex)-.45<=max(px,qx)
                and max(sy,ey)+.45>=min(py,qy) and min(sy,ey)-.45<=max(py,qy)):
                rx,ry = sx-px,sy-py
                rvx,rvy = ex-sx-qx+px,ey-sy-qy+py
                u = bound(-(rx*rvx+ry*rvy)/(rvx*rvx+rvy*rvy+1e-12),0,1)
                dx,dy = rx+u*rvx,ry+u*rvy
                ds = dx*dx+dy*dy
                if ds<.45**2:
                    at = a+u*length
                    prob = 1.18 if ds<.22**2 else max(0,1.18-(math.sqrt(ds)-.22)*5)
                    best = max(best,prob/(1+at*.032))
            if e.moving and min(sx,ex)-.3<=e.x<=max(sx,ex)+.3 and min(sy,ey)-.3<=e.y<=max(sy,ey)+.3:
                ds,at = seg_near(seg,e.x,e.y)
                if ds<.3**2:
                    best = max(best,(.91-.2*ds/.09)/(1+at*.039))
    if laser:
        return best if recoil==999 else 0
    if enemies and enemies[0].belief:
        best=max(.73*best,.55*best+.98*enemies[0].belief.score(path,delay+enemies[0].belief_age))
    if recoil<9: return best*.06
    if recoil<17: return best*.54
    if recoil<28: return best*.83
    return best


def candidate_angles(t, enemies, aim):
    h = t.me['h']
    out = {h,(h+6)%360,(h-6)%360,aim,(aim+6)%360,(aim-6)%360}
    for e in enemies:
        for tx,ty in ((e.x,e.y),e.path[12]):
            a = heading_to(t.me['x'],t.me['y'],tx,ty)
            out.update((a,(a-6)%360,(a+6)%360))
    offset = t.tick%4
    out.update(range(offset*6,360,24))
    return out


def attack(t,field,es,aim):
    me = t.me
    x,y,h,item = me['x'],me['y'],me['h'],me['item']
    if item=='mine' or (item is None and me['bullets']>=5):
        return 0,h,0
    laser = item=='laser'
    if min(math.hypot(x-e.x,y-e.y) for e in es)>17: return 0,h,0
    weapon = item or 'bullet'
    cand = candidate_angles(t,es,aim)
    best = (0,h,0)
    for angle in cand:
        delay = max(0,abs(angle_diff(h,angle))//6-1,me['cooldown'])
        path = field.ray(x,y,angle,weapon)
        score = score_ray(path,es,delay,x,y,laser)
        if item=='scatter':
            # Evaluate off-axis pellets too. Neighbouring aims share traces.
            for off in (-12,12):
                q = field.ray(x,y,(angle+off)%360,weapon)
                s = score_ray(q,es,delay,x,y,False)
                score = max(score,s*.96)+min(score,s)*.12
        merit = score/(1+delay*(.055 if laser else .105))
        if merit>best[0]: best = merit,angle,score
    return best





def travel_control(maze,x,y,h,tx,ty,continuation,prev):
    # Compare forward and reverse arrival times, including real wall slides
    # and the turn needed to carry speed into the following leg.
    best=999.
    result=(0,0)
    gear=1
    for intended in (1,-1):
        px,py,hh=x,y,h
        first=(0,0)
        for k in range(24):
            aim=heading_to(px,py,tx,ty)
            face=aim if intended==1 else (aim+180)%360
            s=turn_toward(hh,face)
            hh=(hh+s*6)%360
            off=abs(angle_diff(hh,face))
            d=intended if off<=47 else -intended if off>=133 else 0
            if k==0: first=d,s
            px,py=tank_move(maze,px,py,hh,d)
            if (px-tx)**2+(py-ty)**2<.09**2: break
        rem=math.hypot(px-tx,py-ty)
        eta=k+1+rem/(.06 if intended==1 else .04)
        if rem>.12:
            aim=heading_to(px,py,tx,ty)
            if intended==-1: aim=(aim+180)%360
            eta+=.075*abs(angle_diff(hh,aim))
        if continuation:
            nh=heading_to(tx,ty,*continuation)
            delta=abs(angle_diff(hh,nh))
            eta+=min(delta*.045,3+(180-delta)*.045)
        eta+=.85*(intended!=prev)
        if eta<best: best,result,gear=eta,first,intended
    return result,gear


class Roads:
    """Visibility graph around the exposed ends and convex bends of walls."""
    def __init__(self,maze):
        self.maze=maze
        self.nodes=[]
        self.edges=None
        self.target=None
        self.dist=[]
        self.route=[]
        self.successor=[]
        self.last_target=None
        for j in range(1,maze.h):
            for i in range(1,maze.w):
                n,s=maze.vwalls[j-1][i],maze.vwalls[j][i]
                w,e=maze.hwalls[j][i-1],maze.hwalls[j][i]
                if not (n or s or w or e): continue
                for dx,wx in ((-1,w),(1,e)):
                    for dy,wy in ((-1,n),(1,s)):
                        if not wx and not wy:
                            self.nodes.append((i+dx*.31,j+dy*.31))
        self.edges=[[] for _ in self.nodes]
        self.built=0

    def clear(self,x,y,tx,ty):
        dx,dy=tx-x,ty-y
        n=int(max(abs(dx),abs(dy))/.115)+1
        for i in range(1,n+1):
            if self.maze.circle_hits(x+dx*i/n,y+dy*i/n,.249): return False
        return True

    def build(self,quota):
        end=min(len(self.nodes),self.built+quota)
        for k in range(self.built,end):
            x,y=self.nodes[k]
            for i in range(k):
                px,py=self.nodes[i]
                d=math.hypot(x-px,y-py)
                if d<9 and self.clear(x,y,px,py):
                    self.edges[k].append((i,d+.055))
                    self.edges[i].append((k,d+.055))
        self.built=end

    def guide(self,x,y,h,target):
        if self.built<len(self.nodes): return None
        tx,ty=target
        if self.last_target!=target:
            self.route=[]
            self.last_target=target
        if self.clear(x,y,tx,ty):
            self.route=[]
            return target
        if target!=self.target:
            dist=[999.]*len(self.nodes)
            queue=[]
            successor=[None]*len(self.nodes)
            for i,(px,py) in enumerate(self.nodes):
                d=math.hypot(tx-px,ty-py)
                if d<10 and self.clear(tx,ty,px,py):
                    dist[i]=d
                    queue.append((d,i))
            heapq.heapify(queue)
            while queue:
                d,i=heapq.heappop(queue)
                if dist[i]!=d: continue
                for n,edge in self.edges[i]:
                    val=d+edge
                    if val<dist[n]:
                        dist[n]=val
                        successor[n]=i
                        heapq.heappush(queue,(val,n))
            self.target=target
            self.dist=dist
            self.successor=successor
        if self.route:
            # Keep the selected path through a turn. Re-selecting its first
            # corner each frame can send the tank backwards after it passes.
            for j in range(min(4,len(self.route))-1,0,-1):
                px,py=self.nodes[self.route[j]]
                if self.clear(x,y,px,py):
                    self.route=self.route[j:]
                    break
            px,py=self.nodes[self.route[0]]
            if math.hypot(x-px,y-py)<.18:
                self.route.pop(0)
                if self.route: return self.nodes[self.route[0]]
                return target
            if self.clear(x,y,px,py): return px,py
            self.route=[]
        opts=[]
        for i,(px,py) in enumerate(self.nodes):
            d=math.hypot(x-px,y-py)
            if d<.16 or d>8 or self.dist[i]>=999: continue
            off=abs(angle_diff(h,heading_to(x,y,px,py)))
            opts.append((self.dist[i]+d+.0016*min(off,180-off)+.02/(.10+d),i))
        for _,i in sorted(opts):
            px,py=self.nodes[i]
            if self.clear(x,y,px,py):
                while i is not None:
                    self.route.append(i)
                    i=self.successor[i]
                return px,py
        return None



class Navigator:
    def __init__(self,field):
        self.field=field
        maze=field.maze
        self.links={p:maze.neighbors(*p) for p in field.space}
        self.route=[]
        self.expires=-1
        self.sig=None
        self.centering=None
        self.roads=Roads(maze)
        self.road_wp=None
        self.road_target=None
        self.road_expiry=-1
        self.road_block=-1
        self.road_checks=[]
        self.gear=1
        self.mode='hunt'

    def plan(self,t,es):
        m=t.me
        field=self.field
        x,y=m['x'],m['y']
        here=int(x),int(y)
        cells=[(int(e.x),int(e.y)) for e in es]
        fields=[field.distances(*p) for p in cells]
        dmap={c:min(f[c] for f in fields) for c in self.links}
        emap={c:min(math.hypot(c[0]+.5-e.x,c[1]+.5-e.y) for e in es) for c in self.links}
        ed=dmap[here]
        crowd=len(es)>1
        hostile=any(e.t['item']=='laser' for e in es)
        armed=m['item']=='laser'
        danger_sources=[]
        for e in es:
            if e.t['item']=='laser': danger_sources.append((e.x,e.y))
            elif e.t['item'] is None:
                for it in t.items:
                    if it['kind']=='laser' and math.hypot(e.x-it['x'],e.y-it['y'])<1.55:
                        if field.distances(int(e.x),int(e.y))[int(it['x']),int(it['y'])]<=2:
                            danger_sources.append((it['x'],it['y']))
        hostile=bool(danger_sources)
        avoid=not armed
        maps=[]
        if danger_sources or armed:
            for px,py in (danger_sources or [(e.x,e.y) for e in es]):
                c=int(px),int(py)
                near=c[0]+.5,c[1]+.5
                maps.append(field.cover_map(*near))
                nx=min(self.links[c],key=lambda n:field.distances(*here)[n])
                maps.append(field.cover_map(nx[0]+.5,nx[1]+.5))
        exposure={c:max((v.get(c,0) for v in maps),default=0) for c in self.links}

        costs={}
        for c in self.links:
            danger=max(0,5.3-emap[c])*.43+max(0,4-dmap[c])*.42
            if crowd or hostile: danger*=2.3
            else: danger*=.27
            costs[c]=1+(danger if avoid else danger*.13)
            if hostile and avoid: costs[c]+=min(4,exposure[c])*.90
        for mine in t.mines:
            c=int(mine['x']),int(mine['y'])
            costs[c]+=15
        pathlen={here:0}
        parent={}
        heap=[(0,here)]
        while heap:
            d,p=heapq.heappop(heap)
            if d!=pathlen[p]: continue
            for c in self.links[p]:
                v=d+costs[c]
                if v<pathlen.get(c,9999):
                    pathlen[c]=v
                    parent[c]=p
                    heapq.heappush(heap,(v,c))
        # Movement cost matters even for a desirable crate. If someone else
        # is about to take it, position to contest the *next* spawn.
        options=[]
        if m['item']!='laser':
            for it in t.items:
                c=int(it['x']),int(it['y'])
                d=pathlen[c]
                behind=max(0,field.distances(*here)[c]-dmap[c]-1)
                bonus={'laser':32,'scatter':19,'mine':16}[it['kind']]
                v=bonus-.8*d-1.5*behind
                if hostile or crowd: v-=2*max(0,6-emap[c])
                if hostile and (it['kind']!='laser' or emap[c]<5 or exposure[c]>0): v-=30
                options.append((v,it['id'],c))
        crate=max(options,default=(-999,0,None))
        laser_ids={it['id'] for it in t.items if it['kind']=='laser'}
        if crate[0]>(-4 if crate[1] in laser_ids and not hostile else 2 if crowd or hostile else 10):
            target=crate[2]
            self.mode='laser race' if crate[1] in laser_ids else 'crate'
        else:
            want=2.0 if armed else 12 if hostile or crowd else 5. if m['bullets']>=4 else 2.5
            center=(field.maze.w*.5,field.maze.h*.5)
            def value(c):
                r=emap[c]
                v=-2.5*max(0,want-r)-.22*max(0,r-want)
                v-=.40*pathlen[c]
                v-=1.4*max(0,want*.85-dmap[c])
                v+=.28*len(self.links[c])
                if hostile and not armed:
                    v-=2.9*min(3,exposure[c])+.3*min(12,exposure[c])
                if armed:
                    v+=.95*min(5,exposure[c])
                if hostile:
                    v+=.3*min(15,dmap[c])+.3*min(11,r)
                if not armed:
                    v-=.24*(abs(c[0]+.5-center[0])+abs(c[1]+.5-center[1]))
                else:
                    v-=.85*dmap[c]
                if not (hostile or crowd): v-=.72*dmap[c]
                return v
            target=max(self.links,key=value)
            self.mode='withdraw' if avoid and (emap[here]<want-.5 or hostile or crowd) else 'hunt'
        route=[target]
        while route[-1]!=here: route.append(parent[route[-1]])
        self.route=list(reversed(route))
        self.expires=t.tick+11

    def step(self,t,es):
        m=t.me
        x,y,h=m['x'],m['y'],m['h']
        here=int(x),int(y)
        if self.roads.built<len(self.roads.nodes): self.roads.build(3)
        sig=(m['item'],tuple(i['id'] for i in t.items),tuple(e.t['item'] for e in es),tuple(i['id'] for i in t.mines))
        if self.sig!=sig or t.tick>=self.expires or here not in self.route[:4]:
            self.plan(t,es)
            self.sig=sig
        idx=self.route.index(here)
        route=self.route[idx:idx+4]
        tx,ty=here[0]+.5,here[1]+.5
        if self.centering!=here or math.hypot(tx-x,ty-y)<.14:
            self.centering=None
        if len(route)>1 and self.centering is None:
            # String-pull the first few grid edges. Checking tank clearance
            # makes turns possible as soon as the inside corner is clear.
            for c in reversed(route[1:]):
                cx,cy=c[0]+.5,c[1]+.5
                dx,dy=cx-x,cy-y
                steps=max(1,math.ceil(math.hypot(dx,dy)/.12))
                if all(not t.maze.circle_hits(x+dx*k/steps,y+dy*k/steps,.252) for k in range(1,steps+1)):
                    tx,ty=cx,cy
                    break
            else:
                self.centering=here
        road_active=False
        if (self.mode=='laser race' or self.mode=='crate' and len(es)>1) and not t.mines and t.tick>=self.road_block:
            c=self.route[-1]
            target=c[0]+.5,c[1]+.5
            if t.tick%11==0:
                if any(math.hypot(x-px,y-py)<.18 and target==old for px,py,old in self.road_checks[:-1]):
                    self.road_block=t.tick+48
                    self.road_checks=[]
                    self.roads.route=[]
                self.road_checks=(self.road_checks+[(x,y,target)])[-5:]
            if (t.tick>=self.road_expiry or self.road_target!=target or
                self.road_wp and math.hypot(x-self.road_wp[0],y-self.road_wp[1])<.18):
                self.road_wp=self.roads.guide(x,y,h,target)
                self.road_target=target
                self.road_expiry=t.tick+4
            if self.road_wp and t.tick>=self.road_block:
                tx,ty=self.road_wp
                road_active=True
        if road_active and math.hypot(tx-x,ty-y)>.10:
            act,self.gear=travel_control(t.maze,x,y,h,tx,ty,None,self.gear)
            return act,(tx,ty),self.mode
        if math.hypot(tx-x,ty-y)<.12:
            e=min(es,key=lambda e:math.hypot(x-e.x,y-e.y))
            aim=heading_to(x,y,e.x,e.y)
            return (0,turn_toward(h,aim)),(tx,ty),self.mode
        d,s=controls(h,x,y,tx,ty)
        aim=heading_to(x,y,tx,ty)
        delta=angle_diff(h,aim)
        if d and abs(angle_diff(h,aim if d>0 else (aim+180)%360))>42:
            d=0
        if abs(delta)>110 and len(route)>2 and math.hypot(tx-x,ty-y)>1.3:
            # Turn the nose forward on long straights while backing up.
            s=turn_toward(h,aim)
        return (d,s),(tx,ty),self.mode

LOOK = 36

def bullet_track(maze,x,y,vx,vy,ttl):
    b = Bullet(0,0,x,y,vx,vy,ttl)
    out = []
    for _ in range(ttl):
        bullet_substep(maze,b)
        ax,ay = b.x,b.y
        bullet_substep(maze,b)
        mx,my = b.x,b.y
        bullet_substep(maze,b)
        out.append((mx,my,ax,ay,b.x,b.y))
    return out



class LaserRisk:
    def __init__(self,t,field,e):
        self.lines=[]
        self.cache={}
        self.snap=[]
        me=t.me
        x,y=me['x'],me['y']
        for ang in range(0,360,6):
            turn=abs(angle_diff(e.h,ang))//6
            delay=max(e.t['cooldown'],turn-1)
            shots=[(e.x,e.y)]
            if delay<9 and e.moving:
                shots.append(e.path[min(4,delay+1)])
            if delay==0:
                for d in (-1,1):
                    pos=tank_move(t.maze,e.x,e.y,ang,d)
                    if pos not in shots: shots.append(pos)
            for px,py in shots:
                path=field.ray(px,py,ang,'laser')
                if any(seg[0]>5 and seg_near(seg,px,py)[0]<.236**2 for seg in path):
                    continue
                for a,b,sx,sy,vx,vy in path:
                    if b-a<1.01: continue
                    ex,ey=sx+(b-a)*vx,sy+(b-a)*vy
                    lx,hx=min(sx,ex)-.32,max(sx,ex)+.32
                    ly,hy=min(sy,ey)-.32,max(sy,ey)+.32
                    if x+2.2<lx or x-2.2>hx or y+2.2<ly or y-2.2>hy: continue
                    ux,uy=ex-sx,ey-sy
                    line=(lx,hx,ly,hy,sx,sy,ux,uy,1/(ux*ux+uy*uy),delay)
                    self.lines.append(line)
                    if delay==0 and lx-.1<x<hx+.1 and ly-.1<y<hy+.1:
                        self.snap.append(line)
        self.lines.sort(key=lambda line:line[-1])

    def time_to_hit(self,x,y,lines):
        for lx,hx,ly,hy,sx,sy,ux,uy,inv,delay in lines:
            if lx<=x<=hx and ly<=y<=hy:
                dx,dy=x-sx,y-sy
                u=bound((dx*ux+dy*uy)*inv,0,1)
                if (dx-u*ux)**2+(dy-u*uy)**2<.261**2:
                    return delay
        return 100

    def risk(self,k,x,y):
        if not k and self.snap and self.time_to_hit(x,y,self.snap)==0: return 75.
        key=round(x*12),round(y*12)
        at=self.cache.get(key)
        if at is None:
            at=self.cache[key]=self.time_to_hit(key[0]/12,key[1]/12,self.lines)
        if at>min(k+3,9): return 0.
        return (3.4 if at<=k else .85)/(1+.31*at+.19*k)



class Hazards:
    def __init__(self,t,field,es,tracks):
        self.lasers=[]
        self.actual = [[] for _ in range(LOOK)]
        self.likely = [[] for _ in range(LOOK)]
        self.mines = [[] for _ in range(LOOK)]
        self.me = t.me
        x,y,h = t.me['x'],t.me['y'],t.me['h']
        self.active = False
        alive_ids = set()
        for b in t.bullets:
            idx = b['id']
            alive_ids.add(idx)
            if idx not in tracks:
                tracks[idx] = (t.tick,bullet_track(t.maze,b['x'],b['y'],b['vx'],b['vy'],b['ttl']))
            born,track = tracks[idx]
            self.add(track,t.tick-born,b['owner']!=t.you or b['armed'])
        for idx in list(tracks):
            if idx not in alive_ids: del tracks[idx]
        for m in t.mines:
            for k in range(max(0,m['arm']),min(LOOK,m['ttl'])):
                if (m['x']-x)**2+(m['y']-y)**2 < (.43+.06*(k+1))**2:
                    self.mines[k].append((m['x'],m['y']))
                    self.active = True
        for e in es:
            d2 = (x-e.x)**2+(y-e.y)**2
            if e.t['item']=='laser':
                if d2<14**2:
                    l=LaserRisk(t,field,e)
                    if l.lines:
                        self.lasers.append(l)
                        self.active=True
                continue
            if d2>5.6**2 or e.t['item']=='mine' or (e.t['item'] is None and e.t['bullets']>=5): continue
            weapon = e.t['item'] or 'bullet'
            direct = heading_to(e.x,e.y,x,y)
            angles = {e.h,(e.h+6)%360,(e.h-6)%360}
            if abs(angle_diff(e.h,direct))<=48: angles.add(direct)
            for a in angles:
                dt = max(e.t['cooldown'],abs(angle_diff(e.h,a))//6-1)
                px,py = e.path[min(64,dt+1)]
                path = field.ray(px,py,a,weapon,26)
                short = min(26,LOOK-dt)
                for a0,b0,sx,sy,vx,vy in path:
                    for k in range(max(0,math.ceil(a0-.67)),min(short,math.ceil(b0-.67))):
                        u=k+.67-a0
                        bx,by=sx+vx*u,sy+vy*u
                        j=dt+k
                        if (bx-x)**2+(by-y)**2<(.43+.06*(j+1))**2:
                            self.likely[j].append((bx,by,.37))
                            self.active=True

    def add(self,track,offset,armed,origin=None):
        x,y = self.me['x'],self.me['y']
        ox,oy = origin or (x,y)
        for k,rec in enumerate(track[offset:offset+LOOK]):
            mx,my,ax,ay,bx,by = rec
            if not armed:
                # The tank may still overlap the departing shot during the
                # first part of the arming tick. Keep only armed substeps.
                valid=[]
                for px,py in ((ax,ay),(mx,my),(bx,by)):
                    armed = armed or (px-ox)**2+(py-oy)**2>.285**2
                    if armed: valid.append((px,py))
                if not armed: continue
                ax,ay=valid[0]
                mx,my=valid[len(valid)//2]
                rec=mx,my,ax,ay,bx,by
            if (mx-x)**2+(my-y)**2 < (.49+.06*(k+1))**2:
                self.actual[k].append(rec)
                self.active=True

    def cost(self,k,x,y):
        # A collision earlier in the horizon dominates every positional term.
        soft = 0
        hit = False
        for mx,my,ax,ay,bx,by in self.actual[k]:
            dx,dy=mx-x,my-y
            ds=dx*dx+dy*dy
            if ds>.45**2: continue
            ds=min(ds,(ax-x)**2+(ay-y)**2,(bx-x)**2+(by-y)**2)
            if ds<.281**2: hit=True
            soft += max(0,.42**2-ds)*6
        for mx,my in self.mines[k]:
            ds=(mx-x)**2+(my-y)**2
            if ds < .405**2: hit=True
            soft += max(0,.46**2-ds)*8
        for mx,my,r in self.likely[k]:
            ds=(mx-x)**2+(my-y)**2
            if ds<r*r: soft = max(soft,(r*r-ds)*7.5)
        for laser in self.lasers:
            soft+=laser.risk(k,x,y)
        return (180+5*(LOOK-k) if hit else 0)+soft/(1+.045*k)


ACTIONS = [(d,s) for d in (1,-1,0) for s in (0,-1,1)]

def move(t,x,y,h,drive,es,k):
    if drive==0: return x,y
    nx,ny = tank_move(t.maze,x,y,h,drive)
    for e in es:
        ex,ey = e.path[min(k,64)]
        if abs(nx-ex)<.48 and (nx-ex)**2+(ny-ey)**2<.48**2: return x,y
    return nx,ny


def escape(t,haz,es,pref,wp,prior,lock=False):
    if not haz.active:
        return pref,[pref]*LOOK,0.
    x0,y0,h0 = t.me['x'],t.me['y'],t.me['h']
    x,y,h = x0,y0,h0
    d,s = pref
    primary = [pref]*LOOK
    if s:
        primary = [pref]*3+[(d,0)]*(LOOK-3)
    def check(plan):
        x,y,h=x0,y0,h0
        cost=0.
        for k,(d,s) in enumerate(plan):
            h=(h+s*6)%360
            x,y=move(t,x,y,h,d,es,k)
            cost+=haz.cost(k,x,y)
        return cost
    orig = check(primary)
    if orig<.08: return pref,primary,orig
    best_plan,best_cost=primary,orig
    if prior and (not lock or prior[1]==pref):
        old=prior[1:]+[prior[-1]]
        val=check(old)+.24*(old[0]!=pref)
        if val<best_cost: best_plan,best_cost=old,val
    # Keep geographically distinct escapes. Actions may change between
    # blocks, so an exit can include braking, a turn, and a second sprint.
    aims = wp
    if lock:
        d,s=pref
        hh=(h0+s*6)%360
        xx,yy=move(t,x0,y0,hh,d,es,0)
        nodes=[(haz.cost(0,xx,yy),xx,yy,hh,[pref])]
        k0=1
    else:
        nodes=[(0.,x0,y0,h0,[])]
        k0=0
    for length,width in ((4-k0,10),(7,10),(10,8),(15,1)):
        options=[]
        for cost,x,y,h,blocks in nodes:
            for d,s in ACTIONS:
                cx,cy,ch=x,y,h
                c=cost
                if not k0:
                    c += .40*(d!=pref[0])+.36*(s!=pref[1])
                for k in range(k0,k0+length):
                    ch=(ch+6*s)%360
                    cx,cy=move(t,cx,cy,ch,d,es,k)
                    c+=haz.cost(k,cx,cy)
                    if c>best_cost+.35: break
                else:
                    progress=math.hypot(cx-aims[0],cy-aims[1])-math.hypot(x0-aims[0],y0-aims[1])
                    rank=c+.07*progress+.002*abs(angle_diff(ch,h0))
                    options.append((rank,c,cx,cy,ch,blocks+[(d,s)]*length))
        k0+=length
        if not options: break
        options.sort(key=lambda n:n[0])
        nodes=[]
        occupied=set()
        for _,c,cx,cy,ch,p in options:
            key=(round((cx-x0)*8),round((cy-y0)*8),(ch+9)//18)
            if key in occupied: continue
            occupied.add(key)
            nodes.append((c,cx,cy,ch,p))
            if len(nodes)>=width: break
        if k0==LOOK and nodes and nodes[0][0]<best_cost:
            best_cost,_,_,_,best_plan=nodes[0]
    return best_plan[0],best_plan,best_cost



def laser_grade(field,px,py,h,es,dt):
    ray=field.ray(px,py,h,'laser')
    best=0.
    for seg in ray:
        a,b,x,y,vx,vy=seg
        if a>5 and seg_near(seg,px,py)[0]<.24**2: return 0.
        if b-a<1.01: continue
        ex,ey=x+(b-a)*vx,y+(b-a)*vy
        for e in es:
            qx,qy=e.path[min(dt+1,64)]
            if (max(x,ex)+.25<min(qx,e.x) or min(x,ex)-.25>max(qx,e.x)
                or max(y,ey)+.25<min(qy,e.y) or min(y,ey)-.25>max(qy,e.y)): continue
            ds=seg_near(seg,qx,qy)[0]
            old=seg_near(seg,e.x,e.y)[0] if e.moving else ds
            if min(ds,old)>.238**2: continue
            # A beam through the middle remains valid even if the target
            # changes between forward, reverse, and stationary this tick.
            def hit(v): return bound((.25-math.sqrt(v))/.11,0,1)
            best=max(best,.62*hit(ds)+.38*hit(old))
    return best


class LaserAim:
    def __init__(self):
        self.plan=[]
        self.expires=-1

    def choose(self,t,field,es,nav):
        m=t.me
        x,y,h=m['x'],m['y'],m['h']
        best=(0.,nav)
        for d,s in ACTIONS:
            hh=(h+s*6)%360
            px,py=move(t,x,y,hh,d,es,0)
            q=laser_grade(field,px,py,hh,es,0)
            if q>0: q+=.012*((d,s)==nav)+.002*(d==0)
            if q>best[0]: best=(q,(d,s))
        if best[0]>.12 and m['cooldown']==0: return best[1],True
        if self.plan and t.tick<self.expires: return self.plan.pop(0),False
        inverse=[]
        # Reflection is approximately reversible. Tracing outward from the
        # target proposes otherwise inconspicuous headings at nearby future
        # muzzle positions; every proposed shot is checked in its true direction.
        for e in sorted(es,key=lambda e:(e.x-x)**2+(e.y-y)**2)[:2]:
            if math.hypot(e.x-x,e.y-y)>14.8: continue
            for a in range(0,360,6):
                rev=field.ray(e.x,e.y,a,'laser')
                for seg in rev:
                    if seg[1]-seg[0]<1.1 or seg_near(seg,x,y)[0]>1.28**2: continue
                    inv=heading_to(0,0,-seg[4],-seg[5])
                    inverse.append((seg,inv))


        cost=99.
        best_plan=[]
        def try_pose(px,py,hh,actions,angles):
            nonlocal cost,best_plan
            for a in angles:
                rot=angle_diff(hh,a)//6
                total=len(actions)+abs(rot)
                if total<1 or total>=cost+1: continue
                grade=laser_grade(field,px,py,a,es,total-1)
                if grade<.14: continue
                val=total+5*(1-grade)+.5*(actions and actions[0]!=nav or 0)
                if val<cost:
                    cost=val
                    best_plan=actions+[(0,1 if rot>0 else -1)]*abs(rot)
        try_pose(x,y,h,[],range(0,360,6))
        for d,s in ((1,0),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1)):
            px,py,hh=x,y,h
            for k in range(1,17):
                if k>cost: break
                hh=(hh+6*s)%360
                px,py=move(t,px,py,hh,d,es,k-1)
                if k not in (2,5,9,15): continue
                angles={hh,(hh+6)%360,(hh-6)%360,(hh+18)%360,(hh-18)%360}
                for e in es:
                    angles.add(heading_to(px,py,*e.path[k]))
                # Spread the wider search over replans.
                if k==5: angles.update(range(6*(t.tick%6),360,36))
                for seg,inv in inverse:
                    if seg_near(seg,px,py)[0]<.35**2: angles.add(inv)
                try_pose(px,py,hh,[(d,s)]*k,angles)
        self.expires=t.tick+(4 if best_plan else 3)
        self.plan=best_plan or [nav]*3
        return self.plan.pop(0),False


class Pilot:
    def __init__(self,maze):
        self.field=Field(maze)
        self.nav=Navigator(self.field)
        self.laser_aim=LaserAim()
        self.tracks={}
        self.belief=None
        self.old={}
        self.aim=0
        self.escape_plan=None
        self.last_say=None
        self.held=None
        self.since=0

    def decide(self,t):
        shot_cache.clear()
        if not t.enemies: return 0,0,False
        es=[Enemy(e,self.old.get(e['id']),t.maze) for e in t.enemies]
        self.old={e.t['id']:(e.x,e.y,e.h) for e in es}
        m=t.me
        x,y,h=m['x'],m['y'],m['h']
        if self.held!=m['item']:
            self.held=m['item']
            self.since=t.tick
        haz=Hazards(t,self.field,es,self.tracks)
        if self.belief is None or (t.tick-self.belief.tick>=6 and (m['item']!='laser')):
            self.belief=Belief(t,es,self.tracks,self.field)
        for e in es:
            e.belief=self.belief
            e.belief_age=t.tick-self.belief.tick
        pref,wp,mode=self.nav.step(t,es)
        laser_now=False
        if m['item']=='laser':
            pref,laser_now=self.laser_aim.choose(t,self.field,es,pref)
            merit,angle,raw=0,h,0
        else:
            merit,angle,raw=attack(t,self.field,es,self.aim)
        item=m['item']
        threshold=(.17,.23,.29,.40,.62)[min(4,m['bullets'])] if item is None else .22
        aim_min=threshold
        if mode=='crate': aim_min=max(aim_min,.49)
        if mode=='laser race': aim_min=max(aim_min,.76)
        if mode=='withdraw': aim_min=max(aim_min,.49)
        if item=='laser': aim_min=.27
        retreat=not item=='laser' and any(e.t['item']=='laser' for e in es)
        if retreat: aim_min=1.20
        nav=pref
        if merit>aim_min:
            self.aim=angle
            pref=(0,turn_toward(h,angle))
        else:
            self.aim=(h+pref[1]*6)%360
        can=m['cooldown']==0 and (item or m['bullets']<5)
        weapon=item or 'bullet'
        def shot_value(d,s):
            hh=(h+s*6)%360
            px,py=move(t,x,y,hh,d,es,0)
            if item=='mine': return .51
            discard=item=='scatter' and (any(v['kind']=='laser' for v in t.items) or t.tick-self.since>28 or len(es)>1)
            ray=self.field.ray(px,py,hh,weapon)
            q=score_ray(ray,es,0,px,py,item=='laser')
            if item=='scatter':
                scores=[q]+[score_ray(self.field.ray(px,py,(hh+off)%360,weapon),es,0,px,py,False)
                            for off in (-12,-6,6,12)]
                q=max(scores)+.12*(sum(scores)-max(scores))
            return max(.231 if discard else 0.,q)
        if can and item not in ('mine','laser') and any((x-e.x)**2+(y-e.y)**2<12**2 for e in es):
            # Moving the muzzle changes a bank's impact point even at fixed
            # heading. Compare all shots that can actually leave this tick.
            best=max(((shot_value(d,s)*(1+.018*((d,s)==nav)),d,s) for d,s in ACTIONS))
            if best[0]>max(threshold,merit*.82):
                if mode not in ('withdraw','crate','laser race') or best[0]>(1.2 if retreat else .69 if mode=='laser race' else .46) or best[1:]==nav:
                    pref=best[1],best[2]
        act,plan,cost=escape(t,haz,es,pref,wp,self.escape_plan)
        if laser_now and (len(es)==1 or haz.cost(0,x,y)<150):
            act=pref
        fire=bool(can and (laser_now if item=='laser' else shot_value(*act)>threshold))
        if fire and item is None and mode=='laser race' and any(
                v['kind']=='laser' and (v['x']-x)**2+(v['y']-y)**2<.54**2 for v in t.items):
            fire=False
        if fire:
            d,s=act
            hh=(h+6*s)%360
            px,py=move(t,x,y,hh,d,es,0)
            if item=='laser':
                w=t.world()
                mt=w.tanks[t.you]
                mt.h,mt.x,mt.y=hh,px,py
                _,victims=w.trace_laser(t.you)
                clear=t.you not in victims
                for e in es:
                    en=w.tanks[e.t['id']]
                    en.x,en.y=e.path[1]
                _,pred=w.trace_laser(t.you)
                fire=clear and bool(victims or pred)
            else:
                if item=='mine':
                    for k in range(30,LOOK): haz.mines[k].append((px,py))
                    haz.active=True
                else:
                    speed=.24 if item=='scatter' else .18
                    for off in ((-12,-6,0,6,12) if item=='scatter' else (0,)):
                        ux,uy=DIRS[((hh+off)%360)//6]
                        track=bullet_track(t.maze,px,py,ux*speed,uy*speed,24 if item else LOOK)
                        haz.add(track,0,False,(px,py))
                _,after,risk=escape(t,haz,es,act,wp,self.escape_plan,lock=True)
                if risk<min(168,cost+11):
                    plan=after
                else:
                    fire=False
        self.escape_plan=plan
        d,s=act
        say=('Evasive turn' if act!=pref else 'Bank shot' if fire and not item else
             item.capitalize() if fire and item else 'Lining up' if merit>threshold else
             'Taking cover' if len(es)>1 else 'On the move')
        out=dict(drive=d,turn=s,fire=fire)
        if say!=self.last_say: out['say']=say
        self.last_say=say
        return out


pilot=None
def decide(turn):
    global pilot
    if pilot is None or turn.tick==0:
        pilot=Pilot(turn.maze)
    return pilot.decide(turn)


if __name__=='__main__':
    run(decide)

