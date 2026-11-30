-- Duo Tracker: gold and professions for each character.
local ADDON, ns = ...

local dirty, sendDue, lastSig = true, false, nil

------------------------------------------------------------------------
-- Collecting this character
------------------------------------------------------------------------

local function Collect()
    local me = ns.Me()
    if not me then return end
    local x = { gold = ns.plain(GetMoney and GetMoney()) or 0, profs = {} }
    if GetProfessions and GetProfessionInfo then
        local list = { GetProfessions() }
        for i = 1, 6 do
            local index = list[i]
            if index then
                local name, _, rank, maxRank = GetProfessionInfo(index)
                if name then
                    x.profs[#x.profs + 1] = { name, rank or 0, maxRank or 0 }
                    if i <= 2 then x.np = (x.np or 0) + 1 end -- the first two are the main professions
                end
            end
        end
    end
    local sig = ns.BuildExtras("", x, 0)
    if sig ~= lastSig or not me.x then
        lastSig = sig
        me.x = x
        me.xrev = time()
        sendDue = true
        ns.Changed()
    end
    dirty = false
end

------------------------------------------------------------------------
-- Sync
------------------------------------------------------------------------

-- Fields 5, 6, 8, 10 and 11 carried gear, bags and recipes until 1.12.0. They
-- stay, empty, so older versions still read gold and professions from 4, 7 and 9.
function ns.BuildExtras(key, x, rev)
    local profs = {}
    for i, p in ipairs(x.profs) do profs[i] = ns.esc(p[1]) .. ":" .. p[2] .. ":" .. p[3] end
    return table.concat({ "X", ns.esc(key), rev, x.gold or 0, "", "", table.concat(profs, ","), "", x.np or 0, "", "" }, "~")
end

ns.handlers.X = function(f)
    if #f < 8 then return end
    local key = ns.unesc(f[2])
    local c = ns.db.chars[key]
    if c and c.mine then return end
    c = c or {}
    ns.db.chars[key] = c
    local x = { gold = tonumber(f[4]) or 0, profs = {} }
    for entry in f[7]:gmatch("[^,]+") do
        local name, rank, max = entry:match("^(.-):(%d+):(%d+)$")
        if name then x.profs[#x.profs + 1] = { ns.unesc(name), tonumber(rank), tonumber(max) } end
    end
    x.np = tonumber(f[9]) or math.min(2, #x.profs)
    c.x, c.xrev = x, tonumber(f[3])
    c.synced = time()
end

function ns.HelloExtra()
    local parts = {}
    for key, c in pairs(ns.db.chars) do
        if c.xrev and not ns.Private(c) then parts[#parts + 1] = ns.esc(key) .. ":" .. c.xrev end
    end
    return table.concat(parts, ",")
end

ns.helloHooks[#ns.helloHooks + 1] = function(_, extra)
    local known = {}
    for entry in extra:gmatch("[^,]+") do
        local key, rev = entry:match("^(.-):(%d+)$")
        if key then known[ns.unesc(key)] = tonumber(rev) end
    end
    for key, c in pairs(ns.db.chars) do
        if c.mine and not ns.Private(c) and c.x and known[key] ~= c.xrev then
            ns.SendToPartner(ns.BuildExtras(key, c.x, c.xrev))
        end
    end
    sendDue = false
end

function ns.OnTick()
    if dirty then Collect() end
end

local lastSend = 0
function ns.OnFlush()
    local me = ns.Me()
    if sendDue and me and me.x and not ns.Private(me) and time() - lastSend >= 60 then
        lastSend = time()
        sendDue = false
        ns.SendToPartner(ns.BuildExtras(ns.norm(me.name), me.x, me.xrev))
    end
end

local events = CreateFrame("Frame")
for _, e in ipairs({ "PLAYER_MONEY", "SKILL_LINES_CHANGED" }) do
    pcall(events.RegisterEvent, events, e)
end
events:SetScript("OnEvent", function()
    if ns.db then dirty = true end
end)

------------------------------------------------------------------------
-- What the window shows
------------------------------------------------------------------------

function ns.Money(copper)
    copper = copper or 0
    local g, s = math.floor(copper / 10000), math.floor(copper % 10000 / 100)
    if g > 0 then return g .. "g " .. s .. "s" end
    return s .. "s " .. (copper % 100) .. "c"
end

-- One short line: gold, then each main profession with its skill, e.g.
-- "34g 48s · Leatherworking 225 · Alchemy 150". Empty until the character has synced.
function ns.ExtraLine(c)
    local x = c and c.x
    if not x then return "" end
    local parts = { ns.Money(x.gold) }
    local primary = math.min(x.np or 2, #x.profs, 2)
    for i = 1, primary do parts[#parts + 1] = x.profs[i][1] .. " " .. x.profs[i][2] end
    return table.concat(parts, " · ")
end
