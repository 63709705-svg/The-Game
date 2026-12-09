"""Offline validator tests with synthetic receipts. These do not substitute for native room evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify_duoroles import verify, ROLES, SPELLS


def fixture(folder, method):
    windows = []
    for seat in (1, 2):
        lines = []
        def event(r, tick, kind, **fields):
            fields.update(round=r, tick=tick, event=kind, client=seat, run=folder.name)
            lines.append("[MIFA] " + " ".join(f"{k}={v}" for k,v in fields.items()))
        for r, pair in enumerate(ROLES, 1):
            event(r,0,"READY",players=2,roster="1,2",session="offline")
            event(r,0,"TRAINING_PHASE",phase="prepare")
            event(r,0,"DUOROLE_PROMPT",player=seat,option=pair[seat-1],method=method,x=200,y=120,width=1280,height=720)
            for owner, role in enumerate(pair,1):
                event(r,0,"ROLE_SELECT",player=owner,role=role,starter=SPELLS[role][0],accepted=1,revision=r)
            event(r,0,"DUOROLE_LOCAL",player=seat,selected=pair[seat-1],peer=pair[2-seat])
            event(r,0,"TRAINING_PHASE",phase="battle")
            event(r,10,"DUOROLE_MOVE_BEGIN")
            for owner, role in enumerate(pair,1):
                spell, base, radius, frequency = SPELLS[role]
                stages = ("opening","general","upgraded","revived1","revived2") if r == 2 else ("opening",)
                for stage in stages:
                    rank = 2 if stage in stages[2:] else 1
                    size,haste = int(stage != "opening" and owner==1),int(stage != "opening" and owner==2)
                    life = 1+int(stage=="revived2" or stage=="revived1" and owner==1)
                    event(r,10,"DUOROLE_BUILD",stage=stage,player=owner,role=role,spell=spell,rank=rank,
                          slots=1,damage=base*(1+.1*(rank-1)),radius=radius*(1+.12*size),frequency=frequency*(1+.09*haste),
                          power=0,size=size,haste=haste,life=life,native=50+owner,model=200801,template=134218426,
                          label=f"P{owner}_·_"+("闻烛" if role=="CH_001" else "赫照"))
                rank=2 if r==2 else 1
                key=f"example{r}.{owner}"
                event(r,9,"INPUT",source="injected",player=owner,mask=8 if owner==1 else 2)
                if spell=="SP_003":
                    event(r,12,"CAST_COMMITTED",source=owner,spell=spell,cast=owner,level=rank,moving=1)
                else:
                    event(r,12,"AREA_CAST",source=owner,spell=spell,id=owner,level=rank)
                event(r,12,"HIT_RESOLVED",source=owner,target=99,spell=spell,key=key,moving=1,relation="enemy")
                event(r,12,"DAMAGE_APPLIED",source=owner,target=99,cast=owner,spell=spell,key=key,before=800,actual=800-base*(1+.1*(rank-1)))
                event(r,15,"DUOROLE_MOVE_END",player=owner,spell=spell,key=key,x0=0,y0=0,x=75,y=0)
                event(r,16,"INPUT",source="injected",player=owner,mask=0)
                if r==2:
                    for card in ("UG_007" if owner==1 else "UG_008",spell):
                        event(r,2,"CHOICE_APPLIED",player=owner,option=card,origin="ui")
                        if owner==seat:
                            event(r,2,"CHOICE_NATIVE_PROBE",source=owner,button=card,resolved=card)
                    event(r,20,"RESCUE_START",player=owner,life=1,helpers=1)
                    event(r,80,"HERO_REVIVED",player=owner,life=2)
                    event(r,80,"RESCUE_COMPLETE",player=owner,life=2,helpers=1,remaining=2-owner,hp=50)
            event(r,120,"TRAINING_PHASE",phase="result")
            for case in ("prepare","role_buttons","role_readback","start","battle_ui","return"):
                event(r,1,"DUOROLE_CASE",name=f"{case}_{r}",**{"pass":1})
            if method=="os_mouse":
                hwnd=20+seat
                windows.append(dict(seat=seat,round=r,role=pair[seat-1],native_receipt=dict(option=pair[seat-1],after_count=1),
                                    success=True,down=dict(accepted=1),up=dict(accepted=1),window_id=hwnd,foreground=hwnd,
                                    hit_root=hwnd,client_size=[1280,720],screen_xy=[210,150],cursor_xy=[210,150],x=200,y=120))
        event(4,0,"TRAINING_PHASE",phase="prepare")
        for case in ("expansion_level_2","expansion_level_3","owner_growth_hud","three_rounds_returned"):
            event(4,0,"DUOROLE_CASE",name=case,**{"pass":1})
        event(4,0,"DUOROLE_END",failures=0,owners=2,cases=22)
        (folder/f"lua_player{seat:02d}_mock.log").write_text("\n".join(lines),encoding="utf-8")
    (folder/"window_input.json").write_text(json.dumps(dict(run=folder.name,method="win32_sendinput",clicks=windows)),encoding="utf-8")


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)

    def test_native_path(self):
        fixture(self.folder,"native_event")
        self.assertEqual(verify(self.folder,2,False)["partner_revivals"],2)

    def test_os_path_and_temporary_foreign_window(self):
        fixture(self.folder,"os_mouse")
        self.assertEqual(verify(self.folder,2,True)["camp_selection_input"],"os_mouse")
        p=self.folder/"window_input.json"
        data=json.loads(p.read_text())
        data["clicks"][2]["hit_root"]=77
        p.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            verify(self.folder,2,True)

    def test_both_clients_with_same_defect_are_rejected(self):
        for original,replacement in (("actual=743.9","actual=749"),("event=RESCUE_START","event=REMOVED"),
                                     ("rank=2 slots=1","rank=1 slots=1"),("mask=8 ","mask=0 "),
                                     ("revision=2","revision=1"),("x=75 y=0","x=0 y=0")):
            with self.subTest(original=original):
                fixture(self.folder,"native_event")
                for p in self.folder.glob("*.log"):
                    text=p.read_text("utf-8")
                    self.assertIn(original,text)
                    p.write_text(text.replace(original,replacement),encoding="utf-8")
                with self.assertRaises(ValueError):
                    verify(self.folder,2,False)


if __name__=="__main__":
    unittest.main()
