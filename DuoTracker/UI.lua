-- Duo Tracker: the window. One screen: every pair, yours on the left, your partner's on the right.
local ADDON, ns = ...

local W = 880
local INNER = W - 16
local TOP = 66            -- where the page's content starts
local ROW_H = 58
local BAR_W = 190
local LEFT_EDGE, RIGHT_EDGE, FAR_EDGE = 428, 452, 850

local GOLD = { 0.91, 0.78, 0.47 }
local BODY = { 0.93, 0.89, 0.82 }
local MUTED = { 0.71, 0.65, 0.55 }
local RED = { 1.00, 0.54, 0.50 }
local WHITE = "Interface\\Buttons\\WHITE8X8"
local TEMPLATE

local frame, info, updateButton
local pages = {}

------------------------------------------------------------------------
-- Small building blocks
------------------------------------------------------------------------

local function ClassColor(c, class)
    class = (c and c.class) or class
    local col = class and RAID_CLASS_COLORS and RAID_CLASS_COLORS[class]
    if col then return col.r, col.g, col.b end
    return BODY[1], BODY[2], BODY[3]
end

local function Colored(c, name, class)
    local r, g, b = ClassColor(c, class)
    return string.format("|cff%02x%02x%02x%s|r", math.floor(r * 255 + 0.5), math.floor(g * 255 + 0.5),
        math.floor(b * 255 + 0.5), name or (c and (c.short or c.name)) or "?")
end

local function FS(parent, font, justify, color)
    local fs = parent:CreateFontString(nil, "OVERLAY", font)
    fs:SetJustifyH(justify or "LEFT")
    if color then fs:SetTextColor(color[1], color[2], color[3]) end
    return fs
end

local function Tex(parent, layer, r, g, b, a)
    local t = parent:CreateTexture(nil, layer or "ARTWORK")
    t:SetColorTexture(r or 1, g or 1, b or 1, a or 1)
    return t
end

local function Backdrop(f, r, g, b, a, edge)
    if not f.SetBackdrop then return end
    f:SetBackdrop({ bgFile = WHITE, edgeFile = WHITE, edgeSize = edge or 1 })
    f:SetBackdropColor(r, g, b, a)
    f:SetBackdropBorderColor(0.54, 0.42, 0.18, 1)
end

local function HideTooltip()
    if GameTooltip then GameTooltip:Hide() end
end

local function Page(key)
    local page = CreateFrame("Frame", nil, frame)
    page:SetPoint("TOPLEFT", 0, 0)
    page:SetPoint("TOPRIGHT", 0, 0)
    page:SetHeight(100)
    page:Hide()
    pages[key] = page
    return page
end

local function Header(page, text, justify, anchor, x)
    local fs = FS(page, "GameFontNormalSmall", justify, GOLD)
    fs:SetPoint(anchor, page, "TOPLEFT", 8 + x, -(TOP + 2))
    fs:SetText(text)
    return fs
end

-- A list of every pair, one row each.
local function PairList(page, opts)
    local L = { rows = {} }
    function L:Refresh(top)
        local n = #ns.db.pairs
        local partner = ns.PartnerLabel()
        local y = top
        for i = 1, math.max(n, #self.rows) do
            local row = self.rows[i]
            if not row then
                row = CreateFrame("Frame", nil, page)
                row:SetSize(INNER, ROW_H)
                row.bg = Tex(row, "BACKGROUND", 0, 0, 0, 0)
                row.bg:SetAllPoints()
                opts.make(row)
                self.rows[i] = row
            end
            if i > n then
                row:Hide()
            else
                row:Show()
                row:ClearAllPoints()
                row:SetPoint("TOPLEFT", page, "TOPLEFT", 8, -y)
                y = y + ROW_H
                if i % 2 == 1 then
                    row.bg:SetColorTexture(0.165, 0.13, 0.098, 1)
                else
                    row.bg:SetColorTexture(0, 0, 0, 0)
                end
                opts.fill(row, ns.Compare(i), i, partner)
            end
        end
        return y
    end
    return L
end

local function LevelText(c, name)
    if name == "" then return "Click to choose" end
    return c and c.level and ("Level " .. c.level) or "Not seen yet"
end

------------------------------------------------------------------------
-- Choosing a character for one side of a pair
------------------------------------------------------------------------

local PICK_W, PICK_ROW, PICK_ROWS = 330, 20, 16
local picker

local function PickerEntries(index, column, mine)
    local e = {}
    local partner = ns.PartnerLabel()
    for _, cand in ipairs(ns.Candidates(mine)) do
        local c = cand.c
        local note
        if cand.pair == index then
            note = "here now"
        elseif cand.pair then
            local r = ns.Compare(cand.pair)
            local other = mine and r.themName or r.youName
            note = "with " .. (other ~= "" and ((mine and r.themLabel or r.youLabel)) or "nobody")
        else
            note = "not paired"
        end
        e[#e + 1] = {
            text = Colored(c, c.name) .. "  |cffb5a68cLevel " .. (c.level or "?") .. "|r",
            note = note,
            checked = mine and not ns.Private(c),
            toggle = mine and function(on) ns.SetShared(cand.key, on) end or nil,
            pick = function() ns.AssignSlot(index, column, c.name) end,
        }
    end
    if #e == 0 then
        e[1] = { text = mine and "No characters seen yet. Log in on each one once." or
            ("No characters from " .. partner .. " yet. They show up after a sync."), muted = true }
    end
    e[#e + 1] = { text = "Leave this side empty", muted = true, pick = function() ns.AssignSlot(index, column, "") end }
    e[#e + 1] = { text = "Remove this pair", red = true, pick = function() ns.RemovePair(index) end }
    return e
end

local function RenderPicker()
    local p = picker
    local e = PickerEntries(p.index, p.column, p.mine)
    p.offset = math.max(0, math.min(p.offset, #e - PICK_ROWS))
    local shown = math.min(#e, PICK_ROWS)
    for i = 1, PICK_ROWS do
        local row, entry = p.rows[i], e[p.offset + i]
        if entry and i <= shown then
            row:Show()
            row.name:SetText(entry.text)
            local color = entry.red and RED or entry.muted and MUTED or BODY
            row.name:SetTextColor(color[1], color[2], color[3])
            row.note:SetText(entry.note or "")
            row.pick, row.toggle = entry.pick, entry.toggle
            if entry.toggle then
                row.check:Show()
                row.check:SetChecked(entry.checked)
            else
                row.check:Hide()
            end
        else
            row:Hide()
        end
    end
    p.more:SetText(#e > PICK_ROWS and "Scroll for more" or "")
    p:SetHeight(48 + shown * PICK_ROW + (#e > PICK_ROWS and 14 or 0))
end

local function BuildPicker()
    picker = CreateFrame("Frame", "DuoTrackerPicker", frame, TEMPLATE)
    picker:SetWidth(PICK_W)
    picker:SetFrameStrata("DIALOG")
    picker:SetClampedToScreen(true)
    picker:EnableMouse(true)
    Backdrop(picker, 0.09, 0.07, 0.05, 0.98)
    picker.offset = 0
    picker.title = FS(picker, "GameFontNormal", "LEFT", GOLD)
    picker.title:SetPoint("TOPLEFT", 10, -9)
    picker.help = FS(picker, "GameFontDisableSmall", "LEFT", MUTED)
    picker.help:SetPoint("TOPLEFT", 10, -26)
    picker.rows = {}
    for i = 1, PICK_ROWS do
        local row = CreateFrame("Button", nil, picker)
        row:SetSize(PICK_W - 16, PICK_ROW)
        row:SetPoint("TOPLEFT", 8, -(42 + (i - 1) * PICK_ROW))
        local hl = Tex(row, "HIGHLIGHT", 1, 1, 1, 0.08)
        hl:SetAllPoints()
        row.check = CreateFrame("CheckButton", nil, row, "UICheckButtonTemplate")
        row.check:SetSize(20, 20)
        row.check:SetPoint("LEFT")
        row.check:SetScript("OnClick", function(self)
            if row.toggle then row.toggle(self:GetChecked() and true or false) end
        end)
        row.name = FS(row, "GameFontHighlightSmall", "LEFT")
        row.name:SetPoint("LEFT", 24, 0)
        row.note = FS(row, "GameFontDisableSmall", "RIGHT", MUTED)
        row.note:SetPoint("RIGHT", -4, 0)
        row:SetScript("OnClick", function()
            if row.pick then
                local pick = row.pick
                picker:Hide()
                pick()
            end
        end)
        picker.rows[i] = row
    end
    picker.more = FS(picker, "GameFontDisableSmall", "RIGHT", MUTED)
    picker.more:SetPoint("BOTTOMRIGHT", -8, 4)
    picker:EnableMouseWheel(true)
    picker:SetScript("OnMouseWheel", function(self, delta)
        self.offset = math.max(0, self.offset - delta * 2)
        RenderPicker()
    end)
    if UISpecialFrames then table.insert(UISpecialFrames, "DuoTrackerPicker") end
    picker:Hide()
end

-- Opens the character list for one side of pair `index`; `column` is that side's slot in the pair.
function ns.OpenPicker(anchor, index, column, mine)
    if not picker then BuildPicker() end
    if picker:IsShown() and picker.index == index and picker.mine == mine then
        picker:Hide()
        return
    end
    picker.index, picker.column, picker.mine, picker.offset = index, column, mine, 0
    picker.title:SetText(mine and "Your character for this pair" or (ns.PartnerLabel() .. "'s character for this pair"))
    picker.help:SetText(mine and ("Tick to share with " .. ns.PartnerLabel() .. ". Unticked ones stay on this PC.")
        or "Click one to put it in this pair.")
    picker:ClearAllPoints()
    if anchor then picker:SetPoint("TOPLEFT", anchor, "BOTTOMLEFT", 0, -2) else picker:SetPoint("CENTER") end
    picker:Show()
    RenderPicker()
end

-- An invisible button over a name in a row; click opens the picker for that side.
local function PickButton(row, theirs)
    local b = CreateFrame("Button", nil, row)
    b:SetSize(theirs and 250 or 230, 24)
    local hl = Tex(b, "HIGHLIGHT", 1, 1, 1, 0.06)
    hl:SetAllPoints()
    b:SetScript("OnClick", function(self)
        if self.index then ns.OpenPicker(self, self.index, self.column, not theirs) end
    end)
    b:SetScript("OnEnter", function(self)
        if not GameTooltip then return end
        GameTooltip:SetOwner(self, "ANCHOR_TOP")
        GameTooltip:AddLine(theirs and "Click to choose which of your partner's characters goes here." or
            "Click to choose which of your characters goes here, and which ones you share.", 1, 1, 1, true)
        GameTooltip:Show()
    end)
    b:SetScript("OnLeave", HideTooltip)
    return b
end

------------------------------------------------------------------------
-- Overview: head to head
------------------------------------------------------------------------

local function XPBar(row)
    local track = Tex(row, "ARTWORK", 0.23, 0.18, 0.14, 1)
    track:SetSize(BAR_W, 5)
    local fill = row:CreateTexture(nil, "OVERLAY")
    fill:SetHeight(5)
    local rested = row:CreateTexture(nil, "OVERLAY")
    rested:SetHeight(5)
    rested:SetColorTexture(0.44, 0.66, 1, 0.55)
    local label = FS(row, "GameFontHighlightSmall", "CENTER")
    fill.track, fill.rested, fill.label = track, rested, label
    return track, fill
end

-- Rested XP label colour by how full it is, as Altoholic does: red under half a level,
-- yellow under a full level, green from a full level up to the cap of one and a half.
function ns.RestedColor(pct)
    if pct >= 100 then return 0.25, 1, 0.25 end
    if pct >= 50 then return 1, 0.82, 0 end
    return 1, 0.3, 0.3
end

-- fromRight: the bar fills right to left (your side of the overview).
local function SetXPBar(fill, c, fromRight)
    local pct = ns.XPPercent(c)
    if pct <= 0 then
        fill:Hide()
    else
        fill:Show()
        fill:SetWidth(math.max(1, BAR_W * pct / 100))
        local r, g, b = ClassColor(c)
        fill:SetColorTexture(r, g, b, 1)
    end
    -- Rested XP shows as a pale blue stretch after the XP, as in the game's own bar.
    local full, counted = ns.RestedPercent(c)
    local label = fill.label
    label:ClearAllPoints()
    if fromRight then
        label:SetPoint("RIGHT", fill.track, "LEFT", -6, 0)
    else
        label:SetPoint("LEFT", fill.track, "RIGHT", 6, 0)
    end
    -- "~" marks a figure counted forward while the character is logged out.
    label:SetText((full and full > 0) and ((counted and "~" or "") .. full .. "% rested") or "")
    if full then label:SetTextColor(ns.RestedColor(full)) end
    local restedPct = math.min(full or 0, 100 - pct)
    local rested = fill.rested
    if restedPct <= 0 then
        rested:Hide()
    else
        rested:Show()
        rested:ClearAllPoints()
        local side = fromRight and "RIGHT" or "LEFT"
        rested:SetPoint(side, fill.track, side, (fromRight and -1 or 1) * BAR_W * pct / 100, 0)
        rested:SetWidth(math.max(1, BAR_W * restedPct / 100))
    end
end

local function BuildOverview()
    local page = Page("overview")
    Header(page, "Yours", "RIGHT", "TOPRIGHT", LEFT_EDGE)
    page.themHeader = Header(page, "", "LEFT", "TOPLEFT", RIGHT_EDGE)
    Header(page, "Synced", "RIGHT", "TOPRIGHT", FAR_EDGE)
    local list = PairList(page, {
        make = function(row)
            row.youName = FS(row, "GameFontNormal", "RIGHT")
            row.youName:SetPoint("TOPRIGHT", row, "TOPLEFT", LEFT_EDGE, -7)
            row.youLevel = FS(row, "GameFontHighlightSmall", "RIGHT", MUTED)
            row.youLevel:SetPoint("RIGHT", row.youName, "LEFT", -8, 0)
            row.youTrack, row.youFill = XPBar(row)
            row.youTrack:SetPoint("TOPRIGHT", row, "TOPLEFT", LEFT_EDGE, -30)
            row.youFill:SetPoint("RIGHT", row.youTrack, "RIGHT")
            row.youExtra = FS(row, "GameFontHighlightSmall", "RIGHT", MUTED)
            row.youExtra:SetPoint("TOPRIGHT", row, "TOPLEFT", LEFT_EDGE, -40)
            row.themName = FS(row, "GameFontNormal", "LEFT")
            row.themName:SetPoint("TOPLEFT", row, "TOPLEFT", RIGHT_EDGE, -7)
            row.themLevel = FS(row, "GameFontHighlightSmall", "LEFT", MUTED)
            row.themLevel:SetPoint("LEFT", row.themName, "RIGHT", 8, 0)
            row.themTrack, row.themFill = XPBar(row)
            row.themTrack:SetPoint("TOPLEFT", row, "TOPLEFT", RIGHT_EDGE, -30)
            row.themFill:SetPoint("LEFT", row.themTrack, "LEFT")
            row.themExtra = FS(row, "GameFontHighlightSmall", "LEFT", MUTED)
            row.themExtra:SetPoint("TOPLEFT", row, "TOPLEFT", RIGHT_EDGE, -40)
            row.far = FS(row, "GameFontHighlightSmall", "RIGHT", BODY)
            row.far:SetPoint("RIGHT", row, "LEFT", FAR_EDGE, 0)
            row.youPick = PickButton(row, false)
            row.youPick:SetPoint("TOPRIGHT", row, "TOPLEFT", LEFT_EDGE + 6, -2)
            row.themPick = PickButton(row, true)
            row.themPick:SetPoint("TOPLEFT", row, "TOPLEFT", RIGHT_EDGE - 6, -2)
        end,
        fill = function(row, r, i)
            row.youPick.index, row.youPick.column = i, r.youColumn
            row.themPick.index, row.themPick.column = i, r.themColumn
            row.youName:SetText(r.youName ~= "" and r.youLabel or "Not set")
            row.youName:SetTextColor(ClassColor(r.you, r.youClass))
            row.youLevel:SetText(LevelText(r.you, r.youName))
            SetXPBar(row.youFill, r.you, true)
            row.themName:SetText(r.themName ~= "" and r.themLabel or "Not set")
            row.themName:SetTextColor(ClassColor(r.them, r.themClass))
            row.themLevel:SetText(LevelText(r.them, r.themName))
            SetXPBar(row.themFill, r.them)
            row.youExtra:SetText(ns.ExtraLine(r.you))
            row.themExtra:SetText(ns.ExtraLine(r.them))
            row.far:SetText(r.them and r.them.synced and ns.Ago(r.them.synced) or "") -- when its data last arrived
        end,
    })
    local add = CreateFrame("Button", nil, page, TEMPLATE)
    add:SetSize(130, 22)
    Backdrop(add, 0.165, 0.13, 0.098, 1)
    add.text = FS(add, "GameFontHighlightSmall", "CENTER", GOLD)
    add.text:SetPoint("CENTER")
    add.text:SetText("+ Add a pair")
    add:SetScript("OnClick", function() ns.AddPair() end)
    local hint = FS(page, "GameFontDisableSmall", "LEFT", MUTED)
    hint:SetText("Click a character to change who's in the pair.")
    function page:Refresh()
        self.themHeader:SetText(ns.PartnerLabel() .. "'s")
        local y = list:Refresh(TOP + 20) + 8
        add:ClearAllPoints()
        add:SetPoint("TOPLEFT", page, "TOPLEFT", 16, -y)
        hint:ClearAllPoints()
        hint:SetPoint("LEFT", add, "RIGHT", 12, 0)
        return y + 32
    end
end

------------------------------------------------------------------------
-- The window
------------------------------------------------------------------------

local function Build()
    TEMPLATE = BackdropTemplateMixin and "BackdropTemplate" or nil
    frame = CreateFrame("Frame", "DuoTrackerFrame", UIParent, TEMPLATE)
    frame:SetSize(W, 400)
    frame:SetPoint("TOP", UIParent, "TOP", 0, -120)
    frame:SetFrameStrata("HIGH")
    frame:SetMovable(true)
    frame:EnableMouse(true)
    frame:SetClampedToScreen(true)
    frame:RegisterForDrag("LeftButton")
    frame:SetScript("OnDragStart", frame.StartMoving)
    frame:SetScript("OnDragStop", frame.StopMovingOrSizing)
    Backdrop(frame, 0.118, 0.094, 0.07, 0.97, 2)
    if UISpecialFrames then table.insert(UISpecialFrames, "DuoTrackerFrame") end

    local title = FS(frame, "GameFontNormalLarge", "CENTER", GOLD)
    title:SetPoint("TOP", 0, -10)
    pcall(title.SetFont, title, "Fonts\\MORPHEUS.TTF", 22, "")
    if title.GetFont and not title:GetFont() and GameFontNormalLarge then title:SetFontObject(GameFontNormalLarge) end
    title:SetText("Duo Tracker")
    info = FS(frame, "GameFontHighlightSmall", "CENTER", MUTED)
    info:SetPoint("TOP", 0, -36)

    local close = CreateFrame("Button", nil, frame, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT", 0, 0)

    updateButton = CreateFrame("Button", nil, frame, TEMPLATE)
    updateButton:SetSize(210, 22)
    updateButton:SetPoint("TOPLEFT", 10, -10)
    Backdrop(updateButton, 0.95, 0.63, 0.33, 1)
    updateButton.text = FS(updateButton, "GameFontHighlightSmall", "CENTER", { 0.12, 0.10, 0.07 })
    updateButton.text:SetPoint("CENTER")
    updateButton:SetScript("OnClick", function()
        -- The background updater downloads new versions; a reload makes the game load them.
        ns.db.reloadedFor = ns.updateAvailable
        if ReloadUI then
            ReloadUI()
        else
            ns.Print("Type /reload to load version " .. tostring(ns.updateAvailable) .. ".")
        end
    end)
    updateButton:Hide()

    local rule = Tex(frame, "ARTWORK", 0.54, 0.42, 0.18, 1)
    rule:SetPoint("TOPLEFT", 2, -62)
    rule:SetPoint("TOPRIGHT", -2, -62)
    rule:SetHeight(1)

    BuildOverview()
    frame:Hide()
end

function ns.RefreshUI()
    if not (frame and frame:IsShown()) then return end
    if picker and picker:IsShown() then
        if picker.index > #ns.db.pairs then picker:Hide() else RenderPicker() end
    end
    local partner = ns.PartnerLabel()
    local st = ns.db.sync
    local text = (ns.PartnerOnline() and (partner .. " is online") or (partner .. " is offline")) ..
        ", last heard from " .. (st.lastIn and ns.Ago(st.lastIn.at):lower() or "never") ..
        (st.partnerVersion and (" (version " .. st.partnerVersion .. ")") or "") .. "."
    local drop = st.lastDrop and st.drops[st.lastDrop]
    -- Only a problem while nothing has come in since: a hello on a channel the partner can't
    -- see you on is dropped there and answered on the other one.
    if drop and time() - drop.at < 3600 and drop.at > (st.lastIn and st.lastIn.at or 0) then
        text = text .. "\n|cfff2a154Sync problem " .. ns.Ago(drop.at):lower() .. ": " .. (ns.DropText(st.lastDrop) or st.lastDrop) ..
            ". Type /duo sync for details.|r"
    end
    info:SetText(text)
    if ns.updateAvailable then
        updateButton.text:SetText("Update " .. ns.updateAvailable .. ": click to reload")
        updateButton:Show()
    else
        updateButton:Hide()
    end
    local page = pages.overview
    page:Show()
    local height = page:Refresh()
    page:SetHeight(height)
    frame:SetHeight(height)
end

function ns.ToggleUI()
    if not frame then Build() end
    if frame:IsShown() then
        frame:Hide()
    else
        frame:Show()
        ns.RefreshUI()
    end
end
