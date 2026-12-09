"""Make the isolated barrage HUD candidate from the frozen H source and fail on source drift."""
from pathlib import Path
import hashlib

HERE = Path(__file__).resolve().parent
PROJECT = next(p for p in HERE.parents if (p / 'header.project').is_file())
SOURCE = PROJECT / 'maps/EntryMap/script/mifa_boss_attacks_view.lua'
dst = HERE / SOURCE.name
baseline = SOURCE.read_bytes()
content = baseline.decode('utf-8').replace('\r\n', '\n')


def substitute(old, new):
    global content
    if content.count(old) != 1:
        raise ValueError(f'Expected one exact source site: {old[:65]}')
    content = content.replace(old, new)


substitute("""    local function line(s,index,a,b,c,d,scale,thickness)""", """    local measure_writes=arg.lua_mifa_party_warm_sources=='yes' or arg.lua_mifa_overlap=='yes'
    local function line(s,index,a,b,c,d,scale,thickness)""")
substitute("""        w:set_absolute_pos((a+c)/2,(b+d)/2)
        w:set_widget_relative_scale(math.sqrt(dx*dx+dy*dy)/(11.7*scale),thickness/11.7)
        w:set_widget_relative_rotation(-math.deg(math.atan(dy,dx)))""", """        local x,y=(a+c)/2,(b+d)/2
        local sx,sy=math.sqrt(dx*dx+dy*dy)/(11.7*scale),thickness/11.7
        local rotation=-math.deg(math.atan(dy,dx))
        if s.kind~='barrage' then
            w:set_absolute_pos(x,y)
            w:set_widget_relative_scale(sx,sy)
            w:set_widget_relative_rotation(rotation)
            return
        end
        local cache=s.group_ui.edge_transforms
        local last=cache[index]
        if not last then last={};cache[index]=last end
        local count=s.hud_writes
        if count then count.original=count.original+1 end
        if last.x~=x or last.y~=y then
            w:set_absolute_pos(x,y)
            last.x,last.y=x,y
            if count then count.position=count.position+1 end
        end
        if last.sx~=sx or last.sy~=sy then
            w:set_widget_relative_scale(sx,sy)
            last.sx,last.sy=sx,sy
            if count then count.scale=count.scale+1 end
        end
        if last.rotation~=rotation then
            w:set_widget_relative_rotation(rotation)
            last.rotation=rotation
            if count then count.rotation=count.rotation+1 end
        end""")
substitute("""            s.group_ui=group
        end)
        -- Commit""", """            s.group_ui=group
            if s.kind=='barrage' then
                group.edge_transforms=group.edge_transforms or {}
                if measure_writes then
                    s.hud_writes={original=0,position=0,scale=0,rotation=0}
                end
            end
        end)
        -- Commit""")
substitute("""        api.draw(s)
        y3.player.with_local(function() s.group_ui.root:set_visible(true) end)""", """        api.draw(s)
        local count=s.hud_writes
        if count then
            count.open_original,count.open_position,count.open_scale,count.open_rotation=
                count.original,count.position,count.scale,count.rotation
        end
        y3.player.with_local(function() s.group_ui.root:set_visible(true) end)""")
substitute("""                group.width,group.height,group.scale=width,height,scale
                s.last_lines={}""", """                group.width,group.height,group.scale=width,height,scale
                s.last_lines={}
                -- Absolute child coordinates depend on the viewport and the parent transform.
                if s.kind=='barrage' then group.edge_transforms={} end""")
substitute("""            if not s.edges then return end
            if #idle""", """            if not s.edges then return end
            local count=s.hud_writes
            if count then
                world.record('BOSS_HUD_WRITES',('round=%d group=%d id=%d open_original=%d open_position=%d open_scale=%d open_rotation=%d original=%d position=%d scale=%d rotation=%d')
                    :format(world.round(),s.group,s.id,count.open_original,count.open_position,count.open_scale,count.open_rotation,
                            count.original,count.position,count.scale,count.rotation))
                s.hud_writes=nil
            end
            if #idle""")
dst.write_bytes(content.encode('utf-8'))
print(f'Before {hashlib.sha256(baseline).hexdigest()}')
print(f'After  {hashlib.sha256(dst.read_bytes()).hexdigest()}')

