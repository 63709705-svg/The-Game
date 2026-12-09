"""Build the exterior of MP_001 in world coordinates, in metres."""
import math
import random


PREFIX = "原野外景 "
# FBX half width, full height, and half depth at the official editor model size.
SIZES = {
    40112: (.55, .79, 1.00), 40115: (1.50, 3.28, 1.03),
    40116: (1.14, 1.08, 1.57), 100575: (.9324, .6768, .6954),
    40201: (1.85, 2.56, 1.91),
    40001: (2.916, 6.684, 3.732),
}


def perimeter_props(place, outline):
    boundary = [(x / 100, y / 100) for x, y in outline]
    edges = list(zip(boundary, boundary[1:] + boundary[:1]))
    rng = random.Random(272611)
    counter = 0

    def add(kind, model, x, y, bottom, radius_x, height, radius_y, yaw=0):
        nonlocal counter
        counter += 1
        width, tall, depth = SIZES[model]
        place(f"{PREFIX}{kind} {counter:03}", model, x * 100, y * 100, bottom * 100,
              (radius_x / width, height / tall, radius_y / depth), yaw)

    def clearance(x, y):
        inside = False
        minimum = math.inf
        for (x0, y0), (x1, y1) in edges:
            dx, dy = x1 - x0, y1 - y0
            if (y1 > y) != (y0 > y) and x < x0 + dx * (y - y0) / dy:
                inside = not inside
            t = max(0, min(1, ((x-x0)*dx + (y-y0)*dy) / (dx*dx+dy*dy)))
            minimum = min(minimum, math.hypot(x-x0-t*dx, y-y0-t*dy))
        return -minimum if inside else minimum

    # Four stretches of ridgeline share the same walkable edge. Inward tips
    # stay low, the occasional taller fragment sits behind, and the shelf sinks
    # into the same textured native terrain that covers both sides of the wall.
    area = sum(a*d-c*b for (a,b),(c,d) in edges)
    for i, ((x0,y0),(x1,y1)) in enumerate(edges):
        length = math.hypot(x1-x0,y1-y0)
        tx,ty = (x1-x0)/length,(y1-y0)/length
        nx,ny = (ty,-tx) if area>0 else (-ty,tx)
        yaw = math.atan2(ty,tx)
        count = max(1,round(length/3.15))
        for k in range(count):
            u = (k+rng.uniform(.45,.55))*length/count
            x,y = x0+tx*u,y0+ty*u
            def at(distance,along=0):
                return x+nx*distance+tx*along,y+ny*distance+ty*along
            ax,ay = at(rng.uniform(.68,.93))
            if clearance(ax,ay)>.46:
                length_half=length/count*rng.uniform(.54,.66)
                near_height=(.90 if x< -46 else 1.08)+.16*math.sin(.65*k+i)
                add("贴墙石脊",40112 if (i+k)%3 else 40116,ax,ay,-.17,length_half,near_height,
                    rng.uniform(.72,1.00),yaw+rng.uniform(-.12,.12))
                if (i+2*k)%5!=0:
                    cx,cy=at(rng.uniform(.94,1.23),rng.uniform(-.20,.20))
                    add("苔顶冠石",100575,cx,cy,-.12,length_half*rng.uniform(.62,.99),
                        near_height+rng.uniform(.04,.36),rng.uniform(.63,1.12),yaw+rng.uniform(-.21,.21))
            bx,by = at(rng.uniform(2.5,4.2))
            if clearance(bx,by)<1.8:
                continue
            if (i+k)%3:
                add("次层岩台",40116 if (i+k)%2 else 100575,bx,by,-.25,rng.uniform(1.3,2.35),
                    rng.uniform(.92,1.78),rng.uniform(1.0,1.75),yaw+rng.uniform(-.35,.35))
            if (i+k)%3==0:
                hx,hy=at(rng.uniform(2.7,3.9),rng.uniform(-.8,.8))
                if clearance(hx,hy)>1.6:
                    add("草缝",40201,hx,hy,-.04,1.05,rng.uniform(.55,1.0),.82,yaw+.3)
            if (i+k)%4==0:
                cx,cy=at(rng.uniform(7.0,10.4),rng.uniform(-1.0,1.0))
                if clearance(cx,cy)>4:
                    add("错层岩脊",40115,cx,cy,-.36,rng.uniform(1.15,1.85),rng.uniform(2.0,3.3),
                        rng.uniform(1.05,1.65),yaw+rng.uniform(-.4,.4))
                    gx,gy=at(7.0,.8)
                    add("岩隙草",40201,gx,gy,-.06,1.52,rng.uniform(.90,1.40),1.20,yaw)
            if (i*3+k)%8==1:
                px,py=at(rng.uniform(9.0,14.0),rng.uniform(-1.5,1.5))
                if clearance(px,py)>6:
                    add("外坡松",40001,px,py,-.23,rng.uniform(1.6,2.2),rng.uniform(3.5,5.4),
                        rng.uniform(1.7,2.5),rng.uniform(0,2*math.pi))
    # Modest boulder-and-grass pockets continue beyond the near ridge. Leave
    # runs of open ground between them to show the native scree and moss.
    for _ in range(150):
        x,y=rng.uniform(-101,101),rng.uniform(-101,101)
        if not 13<clearance(x,y)<40:
            continue
        yaw=rng.uniform(0,2*math.pi)
        add("外坡散石",40116,x,y,-.17,rng.uniform(.95,1.9),rng.uniform(.82,1.60),rng.uniform(.9,1.58),yaw)
        add("外坡草丛",40201,x+.75,y+1.05,-.06,1.24,.88,1.04,yaw-.7)
