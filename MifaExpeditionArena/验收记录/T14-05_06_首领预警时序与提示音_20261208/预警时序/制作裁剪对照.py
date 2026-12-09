"""Make the isolated clipping candidate from the exact production renderer."""
from pathlib import Path
import sys


def replace_once(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


source, output = map(Path, sys.argv[1:])
text = source.read_text(encoding="utf-8")
text = replace_once(text, "                    fan_layer:set_visible(false)", """                    -- Keep the subtree laid out. Its closed clip is entirely outside the window.
                    fan_layer:set_ui_size(1,1)
                    fan_layer:set_absolute_pos(-4,-4)
                    GameAPI.set_layout_clipping_enable(player.handle,fan_layer.handle,true)""")
text = replace_once(text, "            fan_layer:set_visible(true)",
                    "            GameAPI.set_layout_clipping_enable(fan_layer.player.handle,fan_layer.handle,false)")
text = replace_once(text, """                if s.kind=='barrage' then
                    fan_layer:set_ui_size(width/scale,height/scale)
                    fan_layer:set_absolute_pos(width/2,height/2)
                end
""", "")
text = replace_once(text, "                if fan_members==0 then fan_layer:set_visible(false);fan_visible=false end",
                    """                if fan_members==0 then
                    GameAPI.set_layout_clipping_enable(fan_layer.player.handle,fan_layer.handle,true)
                    fan_visible=false
                end""")
output.write_text(text, encoding="utf-8")
