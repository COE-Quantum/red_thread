using Godot;
using Godot.Collections;
using System.Collections.Generic;
using System.Threading.Tasks;

public partial class DirectorOffice : Node2D
{
    public enum DoorState
    {
        CLOSED_IDLE,
        OPENING,
        OPEN_IDLE,
        CLOSING,
    }

    [Signal]
    public delegate void InteractionPerformedEventHandler(string objectId, Dictionary result);

    [Signal]
    public delegate void DoorStateChangedEventHandler(string stateName);

    private static readonly Color OFF_LAMP_MODULATE = new Color(0.62f, 0.64f, 0.72f, 1.0f);
    private static readonly Color ON_LAMP_MODULATE = new Color(1.0f, 1.0f, 1.0f, 1.0f);

    public bool DoorLocked { get; private set; } = false;
    public DoorState CurrentDoorState { get; private set; } = DoorState.CLOSED_IDLE;
    public bool DoorOpen { get; private set; } = false;
    public bool CloseupCameraActive { get; private set; } = false;

    private readonly System.Collections.Generic.Dictionary<string, OfficeInteractable> _interactablesById = new();
    private readonly System.Collections.Generic.Dictionary<string, bool> _lampStates = new();
    private readonly System.Collections.Generic.Dictionary<string, float> _lampBaseEnergies = new();
    private OfficeInteractable _hoveredInteractable = null;
    private bool _promptVisibleState = false;
    private Tween _promptTween = null;
    private Tween _camTween = null;
    private Tween _doorLightTween = null;

    private string _capturePath = "";
    private string _demoPose = "";
    private bool _demoPoseReady = true;
    private int _quitAfterFrames = -1;
    private int _renderedFrames = 0;

    private Node2D _doorHinge;
    private AnimatedSprite2D _doorAnim;
    private Area2D _doorSwingSensor;
    private CollisionShape2D _doorBlockerShape;
    private Area2D _corridorExitTrigger;
    private Marker2D _entranceSpawn;
    private PointLight2D _keypadLight;
    private PointLight2D _doorwayLight;
    private ArnavController _arnav;
    private Camera2D _sceneCamera;
    private DynamicRoomCamera _dynamicCam;
    private PanelContainer _promptPill;
    private Label _promptLabel;

    public override void _Ready()
    {
        _doorHinge = GetNodeOrNull<Node2D>("WallFixtures/DoorHinge");
        _doorAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorHinge/DoorLeafAnim");
        _doorSwingSensor = GetNodeOrNull<Area2D>("WallFixtures/DoorHinge/DoorSwingSensor");
        _doorBlockerShape = GetNodeOrNull<CollisionShape2D>("Collisions/DoorBlocker/DoorShape");
        _corridorExitTrigger = GetNodeOrNull<Area2D>("WallFixtures/DoorHinge/CorridorExitTrigger");
        _entranceSpawn = GetNodeOrNull<Marker2D>("EntranceSpawnMarker");
        _keypadLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightKeypadStatus");
        _doorwayLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightDoorwayCorridor");
        _arnav = GetNodeOrNull<ArnavController>("Furniture/Arnav");
        _sceneCamera = GetNodeOrNull<Camera2D>("SceneCamera");
        _promptPill = GetNodeOrNull<PanelContainer>("HudLayer/PromptPill");
        _promptLabel = GetNodeOrNull<Label>("HudLayer/PromptPill/PromptMargin/PromptLabel");

        if (_promptPill != null)
        {
            _promptPill.Visible = false;
            _promptPill.Modulate = new Color(1, 1, 1, 0);
        }

        if (_entranceSpawn != null && _arnav != null)
        {
            _arnav.GlobalPosition = _entranceSpawn.GlobalPosition;
            RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
            string incomingSpawn = rt != null ? rt.ConsumeSpawnId() : "";
            if (incomingSpawn == "from_corridor")
            {
                _arnav.FacingDir = "up";
                _arnav.HoldingDossier = rt.ConsumeCarriedDossier(_arnav.HoldingDossier);
                _arnav.PlayCurrentIdle();
            }
        }

        if (_corridorExitTrigger != null)
            _corridorExitTrigger.BodyEntered += OnCorridorExitEntered;

        if (_doorAnim != null)
        {
            _doorAnim.Play("closed");
            _doorAnim.AnimationFinished += OnDoorAnimationFinished;
        }

        if (_doorwayLight != null)
        {
            _doorwayLight.Enabled = false;
            _doorwayLight.Energy = 0.0f;
        }

        if (_arnav != null)
            _arnav.ActionTriggered += OnArnavActionTriggered;

        var wsState = GetNodeOrNull<WorkstationState>("/root/WorkstationState");
        Node interactables = GetNodeOrNull("Interactables");
        if (interactables != null)
        {
            foreach (Node child in interactables.GetChildren())
            {
                if (child is OfficeInteractable ia)
                {
                    _interactablesById[ia.object_id] = ia;
                    ia.Interacted += OnInteractableClicked;
                    ia.HoveredChanged += OnInteractableHovered;
                    if (ia.interaction_kind == OfficeInteractable.InteractionKind.Lamp)
                    {
                        var lnode = ia.GetNodeOrNull<PointLight2D>(ia.target_light_path);
                        bool defaultOn = lnode != null ? lnode.Enabled : true;
                        float baseE = lnode != null ? lnode.Energy : 0.22f;
                        _lampBaseEnergies[ia.object_id] = baseE;
                        bool savedOn = wsState != null
                            ? wsState.GetRoomFlag("dir_lamp_" + ia.object_id, defaultOn)
                            : defaultOn;
                        _lampStates[ia.object_id] = savedOn;
                        if (lnode != null)
                        {
                            lnode.Enabled = savedOn;
                            lnode.Energy = savedOn ? baseE : 0.0f;
                        }
                        if (!ia.target_sprite_path.IsEmpty)
                        {
                            var snode = ia.GetNodeOrNull<CanvasItem>(ia.target_sprite_path);
                            if (snode != null)
                                snode.Modulate = savedOn ? ON_LAMP_MODULATE : OFF_LAMP_MODULATE;
                        }
                    }
                }
            }
        }

        if (wsState != null)
            DoorLocked = wsState.GetRoomFlag("door_r104_locked", DoorLocked);

        UpdateKeypadVisual();
        ParseCliArgs();
        _dynamicCam = new DynamicRoomCamera
        {
            Camera = _sceneCamera,
            Target = _arnav,
            RoomRect = new Rect2(0, 0, 1114.0f, 835.0f),
            BaseZoom = 1.15f,
            SitZoom = 1.32f,
            CloseupZoom = 1.50f,
            LookAheadWalkDist = 52.0f,
            LookAheadIdleDist = 18.0f,
            LookAheadSitDist = 36.0f,
            VerticalBias = -20.0f,
        };
        if (_demoPose == "full_room_no_player")
        {
            _dynamicCam.Paused = true;
            if (_sceneCamera != null)
            {
                _sceneCamera.Zoom = Vector2.One;
                _sceneCamera.GlobalPosition = new Vector2(557.0f, 417.5f);
            }
        }
        else
        {
            _dynamicCam.Snap(GetViewportRect().Size);
        }
        if (!string.IsNullOrEmpty(_demoPose))
        {
            _demoPoseReady = false;
            CallDeferred(nameof(ApplyDemoPoseDeferred));
        }
    }

    private void ParseCliArgs()
    {
        foreach (string arg in OS.GetCmdlineArgs())
            ProcessArg(arg);
        foreach (string arg in OS.GetCmdlineUserArgs())
            ProcessArg(arg);
    }

    private void ProcessArg(string arg)
    {
        if (arg.StartsWith("--capture-screenshot="))
            _capturePath = arg.Substring("--capture-screenshot=".Length).Trim().Trim('"');
        else if (arg.StartsWith("--quit-after=") && int.TryParse(arg.Substring("--quit-after=".Length), out int q))
            _quitAfterFrames = q;
        else if (arg.StartsWith("--demo-pose="))
            _demoPose = arg.Substring("--demo-pose=".Length).Trim();
    }

    private async void ApplyDemoPoseDeferred()
    {
        await ApplyDemoPose(_demoPose);
    }

    private async Task ApplyDemoPose(string poseName)
    {
        if (_arnav == null)
            return;

        switch (poseName)
        {
            case "entrance_spawn":
                _arnav.GlobalPosition = _entranceSpawn.GlobalPosition;
                _arnav.FacingDir = "up";
                _arnav.PlayCurrentIdle();
                break;
            case "reading_chair":
                await DemoSit("seat_reading_armchair", true);
                break;
            case "lounge_top":
                await DemoSit("seat_lounge_top", false);
                break;
            case "lounge_bottom":
                await DemoSit("seat_lounge_bottom", true);
                break;
            case "sofa_top":
                await DemoSit("seat_sofa_top", false);
                break;
            case "sofa_mid":
                await DemoSit("seat_sofa_mid", true);
                break;
            case "sofa_bot":
                await DemoSit("seat_sofa_bot", false);
                break;
            case "boss_chair":
                await DemoSit("seat_boss_chair", false);
                break;
            case "guest_left":
                await DemoSit("seat_guest_left", false);
                break;
            case "guest_right":
                await DemoSit("seat_guest_right", false);
                break;
            case "door_closed":
                _arnav.GlobalPosition = _entranceSpawn.GlobalPosition;
                _arnav.FacingDir = "down";
                _arnav.PlayCurrentIdle();
                SetDoorOpen(false, true);
                SetCloseupCamera(true, true);
                break;
            case "door_opening":
                _arnav.GlobalPosition = _entranceSpawn.GlobalPosition;
                _arnav.FacingDir = "down";
                _arnav.PlayCurrentIdle();
                _doorAnim.Animation = "opening";
                _doorAnim.Frame = 2;
                _doorAnim.Pause();
                if (_doorwayLight != null)
                {
                    _doorwayLight.Enabled = true;
                    _doorwayLight.Energy = 0.18f;
                }
                SetCloseupCamera(true, true);
                break;
            case "door_open":
            case "door_beside":
                _arnav.GlobalPosition = _entranceSpawn.GlobalPosition;
                _arnav.FacingDir = "down";
                _arnav.PlayCurrentIdle();
                SetDoorOpen(true, true);
                SetCloseupCamera(true, true);
                break;
            case "door_closing":
                _arnav.GlobalPosition = _entranceSpawn.GlobalPosition;
                _arnav.FacingDir = "down";
                _arnav.PlayCurrentIdle();
                _doorAnim.Animation = "closing";
                _doorAnim.Frame = 2;
                _doorAnim.Pause();
                if (_doorwayLight != null)
                {
                    _doorwayLight.Enabled = true;
                    _doorwayLight.Energy = 0.14f;
                }
                SetCloseupCamera(true, true);
                break;
            case "sit_mid":
                OfficeInteractable sm = GetInteractable("seat_lounge_top");
                if (sm != null)
                {
                    _arnav.GlobalPosition = sm.seat_anchor;
                    _arnav.FacingDir = "right";
                    var aspr = _arnav.GetNodeOrNull<AnimatedSprite2D>("AnimatedSprite2D");
                    if (aspr != null)
                    {
                        aspr.Animation = "sit_down_right";
                        aspr.Frame = 2;
                        aspr.Pause();
                    }
                    SetCloseupCamera(true, true);
                }
                break;
            case "stand_mid":
                OfficeInteractable st = GetInteractable("seat_lounge_top");
                if (st != null)
                {
                    _arnav.GlobalPosition = st.seat_anchor;
                    _arnav.FacingDir = "right";
                    var aspr2 = _arnav.GetNodeOrNull<AnimatedSprite2D>("AnimatedSprite2D");
                    if (aspr2 != null)
                    {
                        aspr2.Animation = "stand_up_right";
                        aspr2.Frame = 2;
                        aspr2.Pause();
                    }
                    SetCloseupCamera(true, true);
                }
                break;
            case "door_walkthrough":
                SetDoorOpen(true, true);
                _arnav.GlobalPosition = new Vector2(554.0f, 738.0f);
                _arnav.FacingDir = "down";
                _arnav.PlayWalk("down");
                SetCloseupCamera(true, true);
                break;
        }
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        _demoPoseReady = true;
    }

    private async Task DemoSit(string seatId, bool readDossier)
    {
        OfficeInteractable s = GetInteractable(seatId);
        if (s == null)
            return;
        _arnav.GlobalPosition = s.GetEntryPosition();
        _arnav.HoldingDossier = readDossier;
        await _arnav.SitInSeat(s);
        _arnav.SeatedReading = readDossier;
        _arnav.PlaySeatedLoop();
        SetCloseupCamera(true, true);
    }

    public override async void _Process(double delta)
    {
        UpdateCameraFollow((float)delta);
        UpdateSoftPrompt();

        if ((!string.IsNullOrEmpty(_capturePath) || _quitAfterFrames > 0) && _demoPoseReady)
        {
            _renderedFrames++;
            const int captureFrame = 6;
            if (!string.IsNullOrEmpty(_capturePath) && _renderedFrames == captureFrame)
            {
                string savePath = _capturePath;
                _capturePath = "";
                if (_promptPill != null)
                    _promptPill.Visible = false;
                await ToSignal(RenderingServer.Singleton, RenderingServer.SignalName.FramePostDraw);
                Image img = GetViewport().GetTexture().GetImage();
                img?.SavePng(savePath);
            }
            if (_quitAfterFrames > 0 && _renderedFrames >= Mathf.Max(_quitAfterFrames, captureFrame + 2))
            {
                GetTree().Quit(0);
            }
        }
    }

    private void UpdateCameraFollow(float delta)
    {
        if (_dynamicCam == null || _demoPose == "full_room_no_player")
            return;
        _dynamicCam.Update(delta, GetViewportRect().Size);
    }

    public void SetCloseupCamera(bool active, bool instant = false)
    {
        CloseupCameraActive = active;
        if (_dynamicCam != null)
        {
            _dynamicCam.SetCloseup(active, instant, GetViewportRect().Size);
            return;
        }
        if (_sceneCamera == null)
            return;
        Vector2 targetZoom = active ? new Vector2(1.50f, 1.50f) : new Vector2(1.15f, 1.15f);
        _sceneCamera.Zoom = targetZoom;
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (_dynamicCam != null && _dynamicCam.HandleZoomInput(@event, GetViewportRect().Size))
        {
            GetViewport().SetInputAsHandled();
            return;
        }
        if (@event.IsActionPressed("toggle_camera"))
        {
            SetCloseupCamera(!(_dynamicCam?.CloseupActive ?? CloseupCameraActive));
            GetViewport().SetInputAsHandled();
            return;
        }
        if (@event is InputEventMouseButton mb && mb.ButtonIndex == MouseButton.Left && mb.Pressed && _arnav != null && _hoveredInteractable == null)
        {
            _arnav.WalkToPoint(GetGlobalMousePosition());
        }
    }

    private void OnInteractableClicked(OfficeInteractable ia)
    {
        if (_arnav != null)
            _ = _arnav.RequestInteractWith(ia);
        else
            HandleInteraction(ia);
    }

    private void OnInteractableHovered(OfficeInteractable ia, bool hovered)
    {
        if (hovered)
            _hoveredInteractable = ia;
        else if (_hoveredInteractable == ia)
            _hoveredInteractable = null;
    }

    private void OnArnavActionTriggered(OfficeInteractable ia)
    {
        HandleInteraction(ia);
    }

    private void OnCorridorExitEntered(Node2D body)
    {
        if (body != _arnav || !DoorOpen || !string.IsNullOrEmpty(_demoPose))
            return;
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        if (rt != null && !rt.IsTransitioning)
            rt.TransitionTo("res://scenes/corridor.tscn", "from_director_office", _arnav.HoldingDossier);
    }

    private void UpdateSoftPrompt()
    {
        if (_promptPill == null || _promptLabel == null || _arnav == null)
            return;
        string txt = "";
        if (_arnav.IsSeated() && _arnav.ActiveSeat != null)
        {
            string stanceHint = (_arnav.ActiveSeat.use_desk_work_pose && _arnav.SeatedReading)
                ? "Work at Desk"
                : (_arnav.SeatedReading ? "Hands Free" : "Hold Dossier");
            txt = $"Press E to Stand   •   [Q] {stanceHint}";
        }
        else if (!_arnav.IsBusyTransition())
        {
            if (_arnav.NearestTarget != null)
                txt = $"Press E to {ContextualVerb(_arnav.NearestTarget)}";
            else if (_hoveredInteractable != null)
                txt = $"Click to {ContextualVerb(_hoveredInteractable)}";
        }

        bool wantShow = !string.IsNullOrEmpty(txt);
        if (wantShow)
            _promptLabel.Text = txt;
        if (wantShow != _promptVisibleState)
        {
            _promptVisibleState = wantShow;
            if (_promptTween != null && _promptTween.IsRunning())
                _promptTween.Kill();
            _promptTween = CreateTween();
            _promptTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
            if (wantShow)
            {
                _promptPill.Visible = true;
                _promptTween.TweenProperty(_promptPill, "modulate:a", 1.0f, 0.14);
            }
            else
            {
                _promptTween.TweenProperty(_promptPill, "modulate:a", 0.0f, 0.12);
                _promptTween.TweenCallback(Callable.From(() => _promptPill.Visible = false));
            }
        }
    }

    private string ContextualVerb(OfficeInteractable ia)
    {
        switch (ia.interaction_kind)
        {
            case OfficeInteractable.InteractionKind.Door:
                if (DoorLocked) return "Unlock Door";
                if (CurrentDoorState == DoorState.OPEN_IDLE && IsDoorSwingOccupied())
                    return "Step Clear to Close";
                return DoorOpen ? "Close Door" : "Open Door";
            case OfficeInteractable.InteractionKind.Keypad:
                return DoorLocked ? "Unlock Door" : "Lock Door";
            case OfficeInteractable.InteractionKind.Lamp:
                return IsLampEnabled(ia.object_id) ? "Turn Off Light" : "Turn On Light";
            case OfficeInteractable.InteractionKind.Seat:
                return "Sit";
        }
        return !string.IsNullOrEmpty(ia.prompt_verb) ? ia.prompt_verb : "Inspect";
    }

    public OfficeInteractable GetInteractable(string objectId)
    {
        return _interactablesById.TryGetValue(objectId, out OfficeInteractable ia) ? ia : null;
    }

    public List<string> GetInteractableIds()
    {
        var list = new List<string>(_interactablesById.Keys);
        list.Sort(System.StringComparer.Ordinal);
        return list;
    }

    public bool IsDoorOpen() => DoorOpen;
    public bool IsDoorLocked() => DoorLocked;

    public bool IsDoorSwingOccupied()
    {
        if (_doorSwingSensor != null)
        {
            foreach (Node2D b in _doorSwingSensor.GetOverlappingBodies())
            {
                if (b == _arnav)
                    return true;
            }
        }
        if (_arnav != null)
        {
            Vector2 p = _arnav.GlobalPosition;
            if (p.X >= 505.0f && p.X <= 592.0f && p.Y >= 674.0f && p.Y <= 812.0f)
                return true;
        }
        return false;
    }

    public bool IsLampEnabled(string lampId)
    {
        return _lampStates.TryGetValue(lampId, out bool enabled) && enabled;
    }

    public Dictionary TriggerInteractable(string objectId)
    {
        OfficeInteractable ia = GetInteractable(objectId);
        if (ia == null)
        {
            return new Dictionary { { "ok", false }, { "error", "Unknown interactable: " + objectId } };
        }
        return HandleInteraction(ia);
    }

    private Dictionary HandleInteraction(OfficeInteractable ia)
    {
        var result = new Dictionary
        {
            { "ok", true },
            { "object_id", ia.object_id },
            { "kind", (int)ia.interaction_kind },
        };

        switch (ia.interaction_kind)
        {
            case OfficeInteractable.InteractionKind.Keypad:
                if (DoorOpen && !DoorLocked)
                {
                    if (IsDoorSwingOccupied())
                    {
                        result["blocked_by_occupant"] = true;
                        return result;
                    }
                    SetDoorOpen(false);
                }
                DoorLocked = !DoorLocked;
                GetNodeOrNull<WorkstationState>("/root/WorkstationState")?.SetRoomFlag("door_r104_locked", DoorLocked);
                UpdateKeypadVisual();
                result["door_locked"] = DoorLocked;
                result["door_open"] = DoorOpen;
                break;

            case OfficeInteractable.InteractionKind.Door:
                if (DoorLocked)
                {
                    PlayLockedDoorRattle();
                    result["blocked_by_lock"] = true;
                    result["door_open"] = DoorOpen;
                }
                else if (DoorOpen && IsDoorSwingOccupied())
                {
                    result["blocked_by_occupant"] = true;
                    result["door_open"] = DoorOpen;
                }
                else
                {
                    SetDoorOpen(!DoorOpen);
                    result["blocked_by_lock"] = false;
                    result["door_open"] = DoorOpen;
                }
                break;

            case OfficeInteractable.InteractionKind.Lamp:
                var lnode = ia.GetNodeOrNull<PointLight2D>(ia.target_light_path);
                bool curOn = !_lampStates.TryGetValue(ia.object_id, out bool st) || st;
                bool newEnabled = !curOn;
                _lampStates[ia.object_id] = newEnabled;
                GetNodeOrNull<WorkstationState>("/root/WorkstationState")?.SetRoomFlag("dir_lamp_" + ia.object_id, newEnabled);
                float baseE = _lampBaseEnergies.TryGetValue(ia.object_id, out float be) ? be : 0.22f;
                if (lnode != null)
                {
                    Tween twL = CreateTween();
                    twL.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
                    if (newEnabled)
                    {
                        lnode.Enabled = true;
                        lnode.Energy = 0.0f;
                        twL.TweenProperty(lnode, "energy", baseE, 0.26);
                    }
                    else
                    {
                        twL.TweenProperty(lnode, "energy", 0.0f, 0.22);
                        string idCopy = ia.object_id;
                        twL.TweenCallback(Callable.From(() =>
                        {
                            if (!_lampStates.TryGetValue(idCopy, out bool nowOn) || !nowOn)
                                lnode.Enabled = false;
                        }));
                    }
                }
                if (!ia.target_sprite_path.IsEmpty)
                {
                    var snode = ia.GetNodeOrNull<CanvasItem>(ia.target_sprite_path);
                    if (snode != null)
                    {
                        Tween twS = CreateTween();
                        twS.TweenProperty(snode, "modulate", newEnabled ? ON_LAMP_MODULATE : OFF_LAMP_MODULATE, 0.24);
                    }
                }
                result["lamp_enabled"] = newEnabled;
                break;

            case OfficeInteractable.InteractionKind.Seat:
                result["seated"] = true;
                break;

            case OfficeInteractable.InteractionKind.Inspect:
                result["inspected"] = true;
                break;
        }

        EmitSignal(SignalName.InteractionPerformed, ia.object_id, result);
        return result;
    }

    public void SetDoorOpen(bool openState, bool instant = false)
    {
        DoorOpen = openState;
        if (instant)
        {
            CurrentDoorState = openState ? DoorState.OPEN_IDLE : DoorState.CLOSED_IDLE;
            if (_doorBlockerShape != null)
                _doorBlockerShape.Disabled = openState;
            _doorAnim?.Play(openState ? "open" : "closed");
            if (_doorwayLight != null)
            {
                _doorwayLight.Enabled = openState;
                _doorwayLight.Energy = openState ? 0.30f : 0.0f;
            }
            EmitSignal(SignalName.DoorStateChanged, openState ? "open" : "closed");
            return;
        }

        if (openState)
        {
            CurrentDoorState = DoorState.OPENING;
            _doorAnim?.Play("opening");
            TweenDoorwayLight(true);
            EmitSignal(SignalName.DoorStateChanged, "opening");
        }
        else
        {
            CurrentDoorState = DoorState.CLOSING;
            if (_doorBlockerShape != null)
                _doorBlockerShape.Disabled = false;
            _doorAnim?.Play("closing");
            TweenDoorwayLight(false);
            EmitSignal(SignalName.DoorStateChanged, "closing");
        }
    }

    private void OnDoorAnimationFinished()
    {
        if (_doorAnim == null)
            return;
        if (_doorAnim.Animation == "opening")
        {
            CurrentDoorState = DoorState.OPEN_IDLE;
            _doorAnim.Play("open");
            if (_doorBlockerShape != null)
                _doorBlockerShape.Disabled = true;
            EmitSignal(SignalName.DoorStateChanged, "open");
        }
        else if (_doorAnim.Animation == "closing")
        {
            CurrentDoorState = DoorState.CLOSED_IDLE;
            _doorAnim.Play("closed");
            if (_doorBlockerShape != null)
                _doorBlockerShape.Disabled = false;
            EmitSignal(SignalName.DoorStateChanged, "closed");
        }
    }

    private void TweenDoorwayLight(bool turnOn)
    {
        if (_doorwayLight == null)
            return;
        if (_doorLightTween != null && _doorLightTween.IsRunning())
            _doorLightTween.Kill();
        _doorLightTween = CreateTween();
        _doorLightTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
        if (turnOn)
        {
            _doorwayLight.Enabled = true;
            _doorLightTween.TweenProperty(_doorwayLight, "energy", 0.30f, 0.34);
        }
        else
        {
            _doorLightTween.TweenProperty(_doorwayLight, "energy", 0.0f, 0.30);
            _doorLightTween.TweenCallback(Callable.From(() =>
            {
                if (!DoorOpen)
                    _doorwayLight.Enabled = false;
            }));
        }
    }

    private void PlayLockedDoorRattle()
    {
        if (_doorHinge == null)
            return;
        Vector2 basePos = _doorHinge.Position;
        Tween tw = CreateTween();
        tw.TweenProperty(_doorHinge, "position", basePos + new Vector2(1.5f, 0.0f), 0.04);
        tw.TweenProperty(_doorHinge, "position", basePos + new Vector2(-1.5f, 0.0f), 0.04);
        tw.TweenProperty(_doorHinge, "position", basePos, 0.04);
        if (_keypadLight != null)
        {
            Tween twk = CreateTween();
            twk.TweenProperty(_keypadLight, "energy", 0.55f, 0.06);
            twk.TweenProperty(_keypadLight, "energy", 0.22f, 0.14);
        }
    }

    private void UpdateKeypadVisual()
    {
        if (_keypadLight != null)
        {
            _keypadLight.Color = DoorLocked
                ? new Color(1.0f, 0.26f, 0.22f, 1.0f)
                : new Color(0.32f, 1.0f, 0.46f, 1.0f);
        }
    }
}
