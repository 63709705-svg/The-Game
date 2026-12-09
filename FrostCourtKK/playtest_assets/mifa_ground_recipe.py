"""MP_001 ground layers in Y3 terrain coordinates (one vertex every 200 cm)."""
import math


MATERIALS = {"base": 2, "moss": 72, "scree": 172, "road": 157}
RECIPE_VERSION = 2


def segment_distance(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    fraction = max(0, min(1, ((x-a[0])*dx + (y-a[1])*dy) / (dx*dx+dy*dy)))
    return math.hypot(x-a[0]-fraction*dx, y-a[1]-fraction*dy)


def surfaces(rocks, half_width, roads, boundary):
    result = []
    segments = [(a, b) for line in roads for a, b in zip(line, line[1:])]
    wall = list(zip(boundary,boundary[1:]+boundary[:1]))
    for j in range(65):
        for i in range(65):
            x, y = (i-32)*200, (j-32)*200
            road = min(segment_distance(x,y,a,b) for a,b in segments)
            distances = [(math.hypot(x-c,y-d),r) for _,c,d,r in rocks]
            edge = min(distance-r for distance,r in distances)
            field = math.sin(x/670+y/920) + math.cos(y/840-x/1160) + 0.34*math.sin(x/330-y/420)
            # Rough road shoulders break up the transition into the open arena.
            inside = sum(a[0]==b[0] and a[0]>x and (a[1]>y)!=(b[1]>y) for a,b in wall)%2
            if not inside:
                material = MATERIALS["scree"]
            elif road < half_width + 28*math.sin(x/310+y/290):
                material = MATERIALS["road"]
            elif road < half_width+185 or (edge < 170 and field < 0.85):
                material = MATERIALS["scree"]
            elif field > 0.98 or (edge < 275 and field > -0.3):
                material = MATERIALS["moss"]
            elif field < -1.54:
                material = MATERIALS["scree"]
            else:
                material = MATERIALS["base"]
            height = max((3.5*round(18*(1-distance/(0.9*r))**1.35)
                          for distance,r in distances if r>=270 and distance<0.9*r), default=0.0)
            result.append((i,j,material,height))
    return result
