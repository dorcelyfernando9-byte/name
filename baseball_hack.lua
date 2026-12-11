-- ============================================================
--   BASEBALL HELPER - SCRIPT (BaseballEvents / ReplicatedStorage.Modules)
--   Auto-Reemplazo al re-ejecutar · Botón X para quitar
--   Auto Swing (Power / Barrel 32°) · Solo Strikes · Pitch Predictor
-- ============================================================

local ENV = (type(getgenv) == "function" and getgenv()) or _G
if type(ENV._BB_UNLOAD) == "function" then
    pcall(ENV._BB_UNLOAD)
    ENV._BB_UNLOAD = nil
end

local Players      = game:GetService("Players")
local RunService   = game:GetService("RunService")
local UIS          = game:GetService("UserInputService")
local CoreGui      = game:GetService("CoreGui")
local RS           = game:GetService("ReplicatedStorage")

local LP = Players.LocalPlayer

-- ── Módulos y Remotes del juego ──────────────────────────
local BaseballEvents = RS:WaitForChild("BaseballEvents", 15)
if not BaseballEvents then
    warn("[BB] BaseballEvents no encontrado")
    return
end

local SwingAim        = BaseballEvents:WaitForChild("SwingAim", 10)
local SwingContactAim = BaseballEvents:WaitForChild("SwingContactAim", 10)
if not SwingAim or not SwingContactAim then
    warn("[BB] Remotes SwingAim/SwingContactAim no encontrados")
    return
end

local Modules = RS:WaitForChild("Modules", 10)
if not Modules then
    warn("[BB] ReplicatedStorage.Modules no encontrado")
    return
end

local mCBS = Modules:WaitForChild("ClientBallState", 10)
local mPP  = Modules:WaitForChild("PitchPath", 10)
local mSw  = Modules:WaitForChild("Swing", 10)
if not mCBS or not mPP or not mSw then
    warn("[BB] Módulos ClientBallState/PitchPath/Swing no encontrados")
    return
end

local gameRequire = (type(getrenv) == "function" and type(getrenv().require) == "function" and getrenv().require) or require
local function safeRequire(mod)
    local ok, res = pcall(gameRequire, mod)
    if ok and res ~= nil then return res end
    return require(mod)
end

local ClientBallState = safeRequire(mCBS)
local PitchPath       = safeRequire(mPP)
local Swing           = safeRequire(mSw)
local mTC             = Modules:FindFirstChild("TimingConfig")
local TimingConfig    = mTC and safeRequire(mTC) or nil

local SwingCfg = Swing.Config

-- ── Limpieza / Unload global ─────────────────────────────
local Alive       = true
local Connections = {}
local CleanupObjs = {}

local function trackConn(c)
    table.insert(Connections, c)
    return c
end

local function trackObj(o)
    table.insert(CleanupObjs, o)
    return o
end

local function unload()
    if not Alive then return end
    Alive = false
    for _, c in ipairs(Connections) do
        pcall(function() c:Disconnect() end)
    end
    table.clear(Connections)
    for _, o in ipairs(CleanupObjs) do
        pcall(function() o:Destroy() end)
    end
    table.clear(CleanupObjs)
    if ENV._BB_UNLOAD == unload then
        ENV._BB_UNLOAD = nil
    end
end
ENV._BB_UNLOAD = unload

-- ── Estado ───────────────────────────────────────────────
local State = {
    autoSwing    = true,
    onlyStrikes  = true,
    powerMode    = true,   -- true = "Power" (Barrel/HR), false = "Contact"
    pitchPredict = true,
}

local lastFiredPathId = nil
local lastPathId      = nil

local function getServerNow()
    if ClientBallState.pitchClock then
        return ClientBallState.pitchClock()
    end
    return workspace:GetServerTimeNow()
end

local function isStrike(posPlate)
    if not posPlate then return false end
    local d = Swing.Contact.zoneDistance(posPlate, 0)
    return d ~= nil and d == 0
end

-- ── Marcador 3D de Pitch Predictor ───────────────────────
local predDot = Instance.new("Part")
predDot.Name = "BB_PitchPredictor"
predDot.Shape = Enum.PartType.Ball
predDot.Size = Vector3.new(0.45, 0.45, 0.45)
predDot.Anchored = true
predDot.CanCollide = false
predDot.CanQuery = false
predDot.CanTouch = false
predDot.Material = Enum.Material.Neon
predDot.Transparency = 1
predDot.Parent = workspace
trackObj(predDot)

-- ── Colores UI ───────────────────────────────────────────
local C = {
    bg      = Color3.fromRGB(12, 15, 24),
    dark    = Color3.fromRGB(18, 22, 36),
    border  = Color3.fromRGB(55, 70, 110),
    accent  = Color3.fromRGB(80, 160, 255),
    green   = Color3.fromRGB(50, 220, 130),
    yellow  = Color3.fromRGB(244, 196, 72),
    red     = Color3.fromRGB(235, 65, 65),
    white   = Color3.fromRGB(235, 240, 252),
    muted   = Color3.fromRGB(130, 145, 175),
}

local function corner(r, p)
    local u = Instance.new("UICorner")
    u.CornerRadius = UDim.new(0, r)
    u.Parent = p
end

local function stroke(col, th, p)
    local s = Instance.new("UIStroke")
    s.Color = col
    s.Thickness = th
    s.Parent = p
    return s
end

-- ── GUI Principal ────────────────────────────────────────
local hui = type(gethui) == "function" and gethui() or nil
local guiParent = hui or (pcall(function() return CoreGui.Name end) and CoreGui) or LP:WaitForChild("PlayerGui")
local oldGui = guiParent:FindFirstChild("BB_HelperGui")
if oldGui then oldGui:Destroy() end

local sg = Instance.new("ScreenGui")
sg.Name = "BB_HelperGui"
sg.ResetOnSpawn = false
sg.ZIndexBehavior = Enum.ZIndexBehavior.Sibling
if not pcall(function() sg.Parent = guiParent end) then
    sg.Parent = LP:WaitForChild("PlayerGui")
end
trackObj(sg)

-- Botón circular flotante (arrastrable)
local fab = Instance.new("TextButton")
fab.Name = "Fab"
fab.Size = UDim2.fromOffset(48, 48)
fab.Position = UDim2.new(0, 20, 0.5, -24)
fab.BackgroundColor3 = C.bg
fab.Text = "⚾"
fab.TextSize = 22
fab.TextColor3 = C.white
fab.AutoButtonColor = false
fab.Parent = sg
corner(24, fab)
local fabStroke = stroke(C.accent, 2, fab)

-- Panel principal
local panel = Instance.new("Frame")
panel.Name = "Panel"
panel.Size = UDim2.fromOffset(230, 238)
panel.Position = UDim2.new(0, 78, 0.5, -119)
panel.BackgroundColor3 = C.bg
panel.Visible = true
panel.Parent = sg
corner(12, panel)
stroke(C.border, 1.5, panel)

-- Barra título + botón X (quitar)
local titleBar = Instance.new("Frame")
titleBar.Size = UDim2.new(1, 0, 0, 34)
titleBar.BackgroundColor3 = C.dark
titleBar.BorderSizePixel = 0
titleBar.Parent = panel
corner(12, titleBar)

local titleLbl = Instance.new("TextLabel")
titleLbl.Size = UDim2.new(1, -42, 1, 0)
titleLbl.Position = UDim2.fromOffset(12, 0)
titleLbl.BackgroundTransparency = 1
titleLbl.Font = Enum.Font.GothamBold
titleLbl.TextSize = 13
titleLbl.TextXAlignment = Enum.TextXAlignment.Left
titleLbl.TextColor3 = C.white
titleLbl.Text = "⚾ BATEO / JONRÓN"
titleLbl.Parent = titleBar

local closeBtn = Instance.new("TextButton")
closeBtn.Size = UDim2.fromOffset(24, 24)
closeBtn.Position = UDim2.new(1, -30, 0, 5)
closeBtn.BackgroundColor3 = C.red
closeBtn.Font = Enum.Font.GothamBold
closeBtn.TextSize = 13
closeBtn.TextColor3 = C.white
closeBtn.Text = "X"
closeBtn.Parent = titleBar
corner(6, closeBtn)

trackConn(closeBtn.MouseButton1Click:Connect(unload))

-- Status label
local statusLbl = Instance.new("TextLabel")
statusLbl.Size = UDim2.new(1, -20, 0, 20)
statusLbl.Position = UDim2.fromOffset(10, 40)
statusLbl.BackgroundTransparency = 1
statusLbl.Font = Enum.Font.GothamMedium
statusLbl.TextSize = 11
statusLbl.TextXAlignment = Enum.TextXAlignment.Left
statusLbl.TextColor3 = C.muted
statusLbl.Text = "Esperando lanzamiento..."
statusLbl.Parent = panel

-- Helper para botones toggle
local function makeToggle(y, label, getVal, onToggle)
    local btn = Instance.new("TextButton")
    btn.Size = UDim2.new(1, -20, 0, 32)
    btn.Position = UDim2.fromOffset(10, y)
    btn.BackgroundColor3 = C.dark
    btn.Font = Enum.Font.GothamSemibold
    btn.TextSize = 12
    btn.TextXAlignment = Enum.TextXAlignment.Left
    btn.TextColor3 = C.white
    btn.AutoButtonColor = false
    btn.Parent = panel
    corner(8, btn)
    local st = stroke(C.border, 1, btn)

    local pad = Instance.new("UIPadding", btn)
    pad.PaddingLeft = UDim.new(0, 10)
    pad.PaddingRight = UDim.new(0, 10)

    local pill = Instance.new("TextLabel")
    pill.Size = UDim2.fromOffset(48, 20)
    pill.Position = UDim2.new(1, -48, 0.5, -10)
    pill.Font = Enum.Font.GothamBold
    pill.TextSize = 10
    pill.TextColor3 = C.bg
    pill.Parent = btn
    corner(6, pill)

    local function refresh()
        local on, txt, col = onToggle(getVal(), false)
        btn.Text = label
        pill.Text = txt or (on and "ON" or "OFF")
        pill.BackgroundColor3 = col or (on and C.green or C.muted)
        st.Color = on and (col or C.green) or C.border
    end

    trackConn(btn.MouseButton1Click:Connect(function()
        onToggle(getVal(), true)
        refresh()
    end))

    refresh()
    return refresh
end

makeToggle(66, "Auto Swing (Barrel)", function() return State.autoSwing end, function(v, click)
    if click then State.autoSwing = not v end
    local on = State.autoSwing
    fabStroke.Color = on and C.green or C.accent
    return on
end)

makeToggle(104, "Solo Strikes", function() return State.onlyStrikes end, function(v, click)
    if click then State.onlyStrikes = not v end
    return State.onlyStrikes
end)

makeToggle(142, "Tipo de Swing", function() return State.powerMode end, function(v, click)
    if click then State.powerMode = not v end
    return true, State.powerMode and "POWER" or "CONT", State.powerMode and C.yellow or C.accent
end)

makeToggle(180, "Pitch Predictor 3D", function() return State.pitchPredict end, function(v, click)
    if click then State.pitchPredict = not v end
    if not State.pitchPredict then predDot.Transparency = 1 end
    return State.pitchPredict
end)

local hintLbl = Instance.new("TextLabel")
hintLbl.Size = UDim2.new(1, -20, 0, 16)
hintLbl.Position = UDim2.fromOffset(10, 217)
hintLbl.BackgroundTransparency = 1
hintLbl.Font = Enum.Font.Gotham
hintLbl.TextSize = 10
hintLbl.TextColor3 = C.muted
hintLbl.Text = "Re-ejecutar reemplaza · X quita todo"
hintLbl.Parent = panel

-- Minimizar / abrir con el círculo + arrastre
local dragging, dragStart, startPos, moved = false, nil, nil, false
trackConn(fab.InputBegan:Connect(function(inp)
    if inp.UserInputType == Enum.UserInputType.MouseButton1 or inp.UserInputType == Enum.UserInputType.Touch then
        dragging = true
        moved = false
        dragStart = inp.Position
        startPos = fab.Position
    end
end))
trackConn(UIS.InputChanged:Connect(function(inp)
    if dragging and (inp.UserInputType == Enum.UserInputType.MouseMovement or inp.UserInputType == Enum.UserInputType.Touch) then
        local delta = inp.Position - dragStart
        if delta.Magnitude > 5 then moved = true end
        fab.Position = UDim2.new(startPos.X.Scale, startPos.X.Offset + delta.X, startPos.Y.Scale, startPos.Y.Offset + delta.Y)
        panel.Position = UDim2.new(fab.Position.X.Scale, fab.Position.X.Offset + 58, fab.Position.Y.Scale, fab.Position.Y.Offset - 95)
    end
end))
trackConn(UIS.InputEnded:Connect(function(inp)
    if dragging and (inp.UserInputType == Enum.UserInputType.MouseButton1 or inp.UserInputType == Enum.UserInputType.Touch) then
        dragging = false
        if not moved then
            panel.Visible = not panel.Visible
        end
    end
end))

-- ── Loop principal (Predictor + Auto Swing Barrel) ───────
trackConn(RunService.RenderStepped:Connect(function(dt)
    if not Alive then return end
    local path = ClientBallState.pitchPath
    if not path or not PitchPath.valid(path) then
        predDot.Transparency = 1
        if lastPathId ~= nil then
            lastPathId = nil
            statusLbl.Text = "Esperando lanzamiento..."
            statusLbl.TextColor3 = C.muted
        end
        return
    end

    local now = getServerNow()
    local endT = PitchPath.endTime(path)
    if now < path.releaseTime or (endT and now > endT) then
        if lastPathId == path.id then
            predDot.Transparency = 1
            lastPathId = nil
            statusLbl.Text = "Esperando lanzamiento..."
            statusLbl.TextColor3 = C.muted
        end
        return
    end

    lastPathId = path.id
    local tPlate, posPlate = PitchPath.crossing(path, SwingCfg.Timing.PlateZ)
    local strike = isStrike(posPlate)

    if State.pitchPredict and posPlate then
        predDot.Position = posPlate
        predDot.Color = strike and C.green or C.red
        predDot.Transparency = 0.25
    else
        predDot.Transparency = 1
    end

    if tPlate and posPlate then
        statusLbl.Text = string.format("%s · Z0=(%.2f, %.2f)", strike and "STRIKE" or "BALL", posPlate.X, posPlate.Y)
        statusLbl.TextColor3 = strike and C.green or C.red
    end

    if not State.autoSwing or lastFiredPathId == path.id then
        return
    end
    if State.onlyStrikes and not strike then
        return
    end

    local tContact = PitchPath.timeAtZ(path, SwingCfg.Timing.ContactPlaneZ)
    if not tContact then return end

    local tSwing = tContact - SwingCfg.Timing.SwingToContact
    if now < tSwing or now > tContact then return end

    lastFiredPathId = path.id

    local judged = Swing.Timing.judge(path, tSwing)
    local okSight, projected = false, nil
    if judged then
        okSight, projected = pcall(Swing.sight, LP, judged)
    end
    local sightPos = (okSight and projected) or (judged and judged.crossing) or posPlate
    if not sightPos then return end

    local aimPos = Vector3.new(sightPos.X, sightPos.Y, sightPos.Z)
    local swingType = State.powerMode and "Power" or "Contact"
    local fps = math.floor(1 / math.max(dt, 1 / 240) + 0.5)
    local diag = {
        dk = (TimingConfig and TimingConfig.deviceKind and TimingConfig.deviceKind()) or "Touch",
        sh = ClientBallState.pitchShift or 0,
        rt = tSwing - path.releaseTime,
    }

    SwingAim:FireServer(path.id, aimPos, tSwing, swingType, fps, diag)
    statusLbl.Text = "SWING! · " .. swingType
    statusLbl.TextColor3 = C.yellow

    local delaySec = math.max(0, tContact - getServerNow())
    task.delay(delaySec, function()
        if Alive then
            SwingContactAim:FireServer(path.id, aimPos)
        end
    end)
end))
