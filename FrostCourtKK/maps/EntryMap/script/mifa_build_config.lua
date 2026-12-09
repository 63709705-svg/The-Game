-- All build consumers share the same checked configuration for this map session.
local loader = require 'mifa_build_config_loader'
return loader.load(require 'mifa_build_config_data')
