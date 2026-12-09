"""Select one predeclared P1 warm menu from native team-XP and QPC logs."""
import re


class MenuTrigger:
    round = 3
    from_level = 24
    level = 25
    lead_xp = 24
    delay_s = 6.0

    def __init__(self, run):
        self.run = run.encode()
        self.threshold = None
        self.marker_ns = None
        self.due_s = None
        self.marker_tick = None
        self.rebuild_ns = None
        self.click_ns = None

    def observe(self, line):
        if not any(tag in line for tag in (b' event=XP_TEAM ',b' event=NATURAL_POP ',b' event=NATURAL_CARD_TRACE ')):
            return
        f = dict(re.findall(rb'\b(\w+)=([^\s]+)',line.split(b'[MIFA] ',1)[-1]))
        if f.get(b'run')!=self.run or f.get(b'client')!=b'1' or int(f.get(b'round',0))!=self.round:
            return
        event=f[b'event']
        if event==b'NATURAL_CARD_TRACE':
            if f.get(b'token',b'').startswith(b'3/r3.level25/r3.p1.q'):
                if f[b'action']==b'rebuild_begin':
                    self.rebuild_ns=int(f[b'counter_ns'])
                if f[b'action']==b'request_begin':
                    self.click_ns=int(f[b'counter_ns'])
            return
        if int(f[b'level'])!=self.from_level:
            return
        if event==b'XP_TEAM':
            threshold=int(f[b'total'])-int(f[b'xp'])+int(f[b'threshold'])
            if self.threshold is not None and self.threshold!=threshold:
                raise ValueError("Team XP base changed within the same level")
            self.threshold=threshold
        elif self.threshold is not None and self.due_s is None and 0<self.threshold-int(f[b'xp'])<=self.lead_xp:
            self.marker_ns=int(f[b'counter_ns'])
            self.marker_tick=int(f[b'tick'])
            self.due_s=self.marker_ns/1e9+self.delay_s

