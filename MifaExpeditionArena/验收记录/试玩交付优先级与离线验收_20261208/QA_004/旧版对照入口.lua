-- Run the same assertions with only the combat implementation supplied by the historical snapshot.
local self=assert(debug.getinfo(1,'S').source:match('^@(.+[/\\])'))
package.loaded.mifa_combat=assert(loadfile(self..'mifa_combat.before.lua'))()
dofile('playtest_assets/test_qa004_relations_offline.lua')
