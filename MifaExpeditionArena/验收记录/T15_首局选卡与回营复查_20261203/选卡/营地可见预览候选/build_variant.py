"""Create the isolated camp experiment from the validated position-cache view and the pinned current offer algorithm."""
from pathlib import Path
from hashlib import sha256
import argparse
import textwrap

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parents[3]
ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('--base',choices=('position','compact','active'),default='position')
base=ap.parse_args().base
view=(PROJECT/'maps/EntryMap/script/mifa_choice_view.lua' if base=='active' else
      HERE.parent/('mifa_choice_view.lua' if base=='position' else 'before.lua'))
progression=PROJECT/'maps/EntryMap/script/mifa_progression.lua'
assert sha256(view.read_bytes()).hexdigest() in ('e6fd5838698c30f833da26f8c6a3263d5d54fd0dd70311d55cbec4f1885255db',
                                                'a73a2501b3d1f0b562fe749ee6b59acddab16541d3062e73a5f4f1d4b07c985a')
assert sha256(progression.read_bytes()).hexdigest()=='aea469b5e258cb0e0fa614782138a8576d77b43575c721cbc2b4fb0f4ce71385'
(HERE/'base_for_replay.lua').write_bytes(view.read_bytes())
v=view.read_text('utf8')
g=progression.read_text('utf8')
def once(source, old, new):
    assert source.count(old)==1,old
    return source.replace(old,new)

v=once(v,'    local prepare_delay = 6','    local camp_preview\n    local prepare_delay = 6')
v=once(v,'                box(button,x,-15,249,168','                entry.background=box(button,x,-15,249,168')
start=v.index('                local style=STYLE[c.id]')
end=v.index('            end\n        end\n        fit_centered_label',start)
body=textwrap.indent(textwrap.dedent(v[start:end]),'        ')
body=once(body,"bind_image(b,b.image_id,'offer')","bind_image(b,b.image_id,origin or 'offer')")
v=v[:start]+'                fill_card(p,b,c)\n'+v[end:]
hook='    local function advance_prepare()'
v=once(v,hook,'    local function fill_card(p,b,c,origin)\n'+body+'    end\n'
       "    if trace_cards and ctx.test and not legacy_choice and arg.lua_mifa_camp_card_preview then\n"
       "        camp_preview=require('mifa_choice_camp_preview').new(ctx,fill_card,set_label)\n"
       "    end\n"+hook)
v=once(v,'    function api.prepare_step()\n','    function api.prepare_step()\n'
       '        if camp_preview and not camp_preview.finished() then\n'
       '            y3.player.with_local(function(viewer) camp_preview.step(viewer,panels) end)\n'
       '        end\n')
v=once(v,'    function api.step()\n','    function api.step()\n        if camp_preview then camp_preview.depart() end\n')
v=once(v,'    function api.reset()\n','    function api.reset()\n        if camp_preview then camp_preview.depart() end\n')
v=once(v,"                card_trace('cards_visible','options='..table.concat(actual,','))",
       "                card_trace('cards_visible','options='..table.concat(actual,','))\n"
       "                if camp_preview then camp_preview.real_cards(seat,p.token) end")
g=once(g,'    function api.choice_state(seat)\n',"""    function api.choice_state(seat,query)
        if query=='camp_card_preview' then
            local hero=combat.hero(seat)
            if not hero or not hero.build or active or #batches>0 then return nil end
            local _,choices,kind=candidates(hero,'level',level+1)
            return {round=round,level=level+1,choices=choices,offer_kind=kind}
        end
""")
(HERE/'mifa_choice_view.lua').write_bytes(v.encode('utf8'))
(HERE/'mifa_progression.lua').write_bytes(g.encode('utf8'))
