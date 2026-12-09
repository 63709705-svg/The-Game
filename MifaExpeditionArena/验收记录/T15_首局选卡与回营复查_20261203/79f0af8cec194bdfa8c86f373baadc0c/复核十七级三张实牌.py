"""Reconstruct the visible source text for G and J separately from their identical real P2 offer prefix."""
import json
import re
from pathlib import Path

HERE=Path(__file__).resolve().parent
EVIDENCE=HERE.parent
G=EVIDENCE/'d0899f7c2233412db82149b098de70d2'
SCRIPTS=EVIDENCE/'选卡/图标与备用字形最终显隐'
META=EVIDENCE.parent/'T15-06_选卡与回营内存复测_20261129/四席选卡/慢席调用栈_20261130'
read=lambda path:json.loads(path.read_text('utf8'))

def replay(version):
    script=SCRIPTS/'replay.py'
    scope={'__file__':str(script)}
    exec(script.read_text('utf8').split('for label,prep,probe,limit in [')[0],scope)
    lib=scope['lib'];src=scope['source'].split('for seat=1,4 do')[0]
    head,tail=src.split('    local function capture(tag)',1)
    tail=tail.split('    for _=1,prep do',1)[1]
    hook="""    local function capture(tag)
            if not tag:match('^shown ') and not tag:match('^waiting ') then return end
            for _,w in ipairs(nodes) do
                local v=w.values
                if w:is_visible() and w.kind=='TextLabel' and v.set_text then
                    local row={tag,w.handle,w.parent.handle,v.set_font_size[1],table.concat(v.set_text_color,','),table.concat(v.set_ui_size,','),v.set_text[1]}
                    lines[#lines+1]=table.concat(row,'\\t')
                end
            end
        end
        for _=1,prep do """
    src='local lines={}\n'+head+hook+tail
    src=src.replace("capture('waiting')","capture('waiting '..batch)")
    src+=f"\nrun('{version}',2,'G',120,false,17)\nreturn table.concat(lines,'\\n')\n"
    chunk=src.encode(); st=lib.luaL_newstate();lib.luaL_openlibs(st)
    assert not lib.luaL_loadbufferx(st,chunk,len(chunk),b'@P2-offline-reconstruction',None)
    rc=lib.lua_pcallk(st,0,1,0,0,None)
    out=lib.lua_tolstring(st,-1,None).decode('utf8')
    if rc:raise ValueError(out)
    lib.lua_close(st)
    
    return [r.split('\t') for r in out.splitlines()]

def actual(room):
    doc=read(room/'逐局逐席原生帧时.json')
    rows=sorted((r for r in doc['cycles'][0]['local_windows'] if r['seat']=='2'),key=lambda r:r['begin'])
    end=next(n for n,r in enumerate(rows) if r['batch']=='r1.level17')
    return [{k:w[k] for k in ('batch','reward','mode','cards','picked')} for w in rows[:end+1]]

def run():
    menus=actual(HERE)
    assert menus==actual(G) and len(menus)==17
    tsv=[]
    for row in (SCRIPTS/'G_offers.tsv').read_text('utf8').splitlines():
        rnd,seat,batch,reward,mode,ids,picked,*_=row.split('\t')
        if (rnd,seat)==('1','2'):
            tsv.append((batch,reward,mode,ids,picked))
    assert len(tsv)>=17
    assert tsv[:17]==[(w['batch'],w['reward'],w['mode'],','.join(c.split(':')[0] for c in w['cards']),w['picked']) for w in menus]
    old=replay('../mifa_choice_view.lua')
    rows=replay('mifa_choice_view.lua')
    assert old==rows
    group=[r for r in rows if r[0]=='shown r1.level17']
    prior=rows[:rows.index(group[0])]
    result=[]
    for r in group:
        tag,handle,parent,font,color,dimensions,value=r
        if value=='■':continue
        same_font=[p for p in prior if p[3]==font]
        style=[p for p in same_font if p[4]==color]
        def first(values):return next((p[0] for p in values if p[-1]==value),None)
        def new(values):return ''.join(sorted(set(value.replace(' ',''))-{c for p in values for c in p[-1] if c!=' '}))
        result.append(dict(model_widget=handle,source_font=font,source_color=color,source_dimensions=dimensions,text=value,
                           previous_same_string_at_style=first(style),previous_same_string_in_widget=first(p for p in same_font if p[1]==handle),
                           new_at_size=new(same_font),new_at_style=new(style)))
    found={r['text']:r['new_at_size'] for r in result if r['new_at_size']}
    assert found=={'巡刃环':'刃巡环','绕身两圈，同一目标每圈一击':'同圈绕'}
    physical={}
    stages={}
    for label,room in [('G',G),('J',HERE)]:
        native=read(room/'选卡长帧取栈与内存原生对时.json')
        m,=[w for w in native['all_menus'] if w['seat']=='2' and w['batch']=='r1.level17']
        physical[label]=m
        receipt=read(room/'performance/seat_processes.json')
        log=room/receipt['seats']['2']['log']
        active=False
        stage=[]
        for line in log.open('rb'):
            if b' event=NATURAL_CARD_TRACE ' not in line:continue
            r={k.decode():v.decode() for k,v in re.findall(rb'(\w+)=([^\s]+)',line)}
            assert r['run']==room.name and r['client']=='2'
            if r['action']=='rebuild_begin':active=r.get('token')=='1/r1.level17/r1.p2.q17'
            if active:stage.append(r)
            if active and r['action']=='cards_visible':break
        assert [r['icon'] for r in stage if r['action']=='image_begin']==['905040','905024']
        assert any(r['action']=='mode_begin' and r['cached']=='true' for r in stage)
        assert any(r['action']=='layout_reused' for r in stage)
        stages[label]=stage
    metadata=read(META/'四席慢帧现场栈映像元数据.json')
    expected={v['return_rva']:v for v in metadata['candidate_frames']}
    nat=read(HERE/'选卡长帧取栈与内存原生对时.json')
    window,=[w for w in nat['windows'] if w['seat']=='2' and w['batch']=='r1.level17']
    native_stacks=[]
    for samp in window['samples']:
        for thread in samp['capture']['threads']:
            clear=thread.get('texture_clear')
            if not clear:continue
            stack=thread['stack']
            rvas=[s['rva'] for s in stack if s['module']=='Game_x64h.exe']
            assert rvas[:2]==['0x329e6b9','0xa14fa8'] and any('DynamicTextTexture' in str(v) for v in expected['0xa14fa8']['rtti_vtable_members'])
            assert all(clear[k]['r8_input_bytes']==8388608 and clear[k]['al_fill_byte']==0 for k in ('first','second'))
            native_stacks.append(dict(tid=thread['tid'],trigger=samp['trigger'],rvas=rvas,clear=clear))
    assert len(native_stacks)==2
    result=dict(real_P2_offers=menus,source_text_model=result,matched_native=physical,native_display_stages=stages,j_worker_samples=native_stacks,
                same_build_sha256=metadata['pe_sha256'],texture_owner_metadata=expected['0xa14fa8'])
    (HERE/'十七级原图文字与原生线程.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print('verified',len(menus),'real pairs;',len(native_stacks),'native double reads;',found)

if __name__=='__main__':run()
