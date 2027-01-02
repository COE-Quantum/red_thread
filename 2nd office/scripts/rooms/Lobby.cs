using Godot;
using Godot.Collections;
using System.Threading.Tasks;

public partial class Lobby : Node2D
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

    private const float LOBBY_W = 1536.0f;
    private const float LOBBY_H = 1024.0f;
    private const float VIEWPORT_W = 1114.0f;
    private const float VIEWPORT_H = 835.0f;
    private const float DEFAULT_ZOOM = 1.04f;
    private const float CLOSEUP_ZOOM = 1.38f;

    public DoorState CurrentDoorState { get; private set; } = DoorState.CLOSED_IDLE;
    public bool DoorOpen { get; private set; } = false;
    public bool CloseupCameraActive { get; private set; } = false;
    private bool _exitArmed = false;
    private bool _leaving = false;

    private readonly System.Collections.Generic.Dictionary<string, OfficeInteractable> _interactablesById = new();
    private OfficeInteractable _hoveredInteractable = null;
    private bool _promptVisibleState = false;
    private Tween _promptTween = null;
    private Tween _camTween = null;
    private Tween _doorLightTween = null;

    private string _capturePath = "";
    private string _demoPose = "";
    private bool _fullRoomMode = false;
    private bool _demoPoseReady = true;
    private int _quitAfterFrames = -1;
    private int _renderedFrames = 0;

    private AnimatedSprite2D _doorAnim;
    private CollisionShape2D _doorBlocker;
    private Area2D _corridorExitTrigger;
    private Marker2D _spawnFromCorridor;
    private Marker2D _spawnMainEntrance;
    private PointLight2D _doorSpillLight;
    private ArnavController _arnav;
    private Camera2D _sceneCamera;
    private DynamicRoomCamera _dynamicCam;
    private PanelContainer _promptPill;
    private Label _promptLabel;

    public override void _Ready()
    {
        _doorAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorGlassAnim");
        _doorBlocker = GetNodeOrNull<CollisionShape2D>("Collisions/DoorCorridorBlocker/Shape");
        _corridorExitTrigger = GetNodeOrNull<Area2D>("WallFixtures/CorridorExitTrigger");
        _spawnFromCorridor = GetNodeOrNull<Marker2D>("SpawnFromCorridor");
        _spawnMainEntrance = GetNodeOrNull<Marker2D>("SpawnMainEntrance");
        _doorSpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightCorridorSpill");
        _arnav = GetNodeOrNull<ArnavController>("Furniture/Arnav");
        _sceneCamera = GetNodeOrNull<Camera2D>("SceneCamera");
        _promptPill = GetNodeOrNull<PanelContainer>("HudLayer/PromptPill");
        _promptLabel = GetNodeOrNull<Label>("HudLayer/PromptPill/PromptMargin/PromptLabel");

        if (_promptPill != null)
        {
            _promptPill.Visible = false;
            _promptPill.Modulate = new Color(1, 1, 1, 0);
        }

        if (_doorAnim != null)
        {
            _doorAnim.Play("closed");
            _doorAnim.AnimationFinished += OnDoorAnimationFinished;
        }

        if (_doorSpillLight != null)
        {
            _doorSpillLight.Enabled = false;
            _doorSpillLight.Energy = 0.0f;
        }

        if (_arnav != null)
        {
            _arnav.ActionTriggered += OnArnavActionTriggered;
            RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
            string incomingSpawn = rt != null ? rt.ConsumeSpawnId() : "";
            if (incomingSpawn == "main_entrance" && _spawnMainEntrance != null)
            {
                _arnav.GlobalPosition = _spawnMainEntrance.GlobalPosition;
                _arnav.FacingDir = "up";
            }
            else if (_spawnFromCorridor != null)
            {
                _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition;
                _arnav.FacingDir = "down";
            }
            if (rt != null)
                _arnav.HoldingDossier = rt.ConsumeCarriedDossier(_arnav.HoldingDossier);
            _arnav.PlayCurrentIdle();
        }

        if (_corridorExitTrigger != null)
            _corridorExitTrigger.BodyEntered += OnExitTriggerEntered;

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
                }
            }
        }

        _dynamicCam = new DynamicRoomCamera
        {
            Camera = _sceneCamera,
            Target = _arnav,
            RoomRect = new Rect2(0, 0, LOBBY_W, LOBBY_H),
            BaseZoom = DEFAULT_ZOOM,
            SitZoom = 1.24f,
            CloseupZoom = CLOSEUP_ZOOM,
            LookAheadWalkDist = 60.0f,
            LookAheadIdleDist = 18.0f,
            LookAheadSitDist = 38.0f,
            VerticalBias = -16.0f,
        };
        SnapCamera();
        ParseCliArgs();
        if (_fullRoomMode || _demoPose == "full_room_no_player")
            _dynamicCam.Paused = true;
        if (_fullRoomMode || !string.IsNullOrEmpty(_demoPose))
        {
            _demoPoseReady = false;
            CallDeferred(nameof(ApplyDemoPoseDeferred));
        }
        else
        {
            GetTree().CreateTimer(0.55).Timeout += () => _exitArmed = true;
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
        else if (arg == "--full-room")
            _fullRoomMode = true;
    }

    private async void ApplyDemoPoseDeferred()
    {
        if (_fullRoomMode || _demoPose == "full_room_no_player")
        {
            if (_arnav != null)
                _arnav.Visible = false;
            if (_sceneCamera != null)
            {
                _sceneCamera.LimitLeft = -1000;
                _sceneCamera.LimitRight = 2500;
                _sceneCamera.LimitTop = -1000;
                _sceneCamera.LimitBottom = 2000;
                float z = VIEWPORT_W / LOBBY_W;
                _sceneCamera.Zoom = new Vector2(z, z);
                _sceneCamera.GlobalPosition = new Vector2(LOBBY_W * 0.5f, LOBBY_H * 0.5f);
            }
        }
        else if (_arnav != null)
        {
            switch (_demoPose)
            {
                case "from_corridor":
                    _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition;
                    _arnav.FacingDir = "down";
                    _arnav.PlayCurrentIdle();
                    SnapCamera();
                    break;
                case "center_cib":
                    _arnav.GlobalPosition = new Vector2(768.0f, 560.0f);
                    _arnav.FacingDir = "down";
                    _arnav.PlayCurrentIdle();
                    SnapCamera();
                    break;
                case "security_walk":
                    _arnav.GlobalPosition = new Vector2(692.0f, 742.0f);
                    _arnav.FacingDir = "down";
                    _arnav.PlayWalk("down");
                    SnapCamera();
                    break;
                case "corridor_open":
                    SetDoorOpen(true, true);
                    _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition + new Vector2(0, -14);
                    _arnav.FacingDir = "up";
                    _arnav.PlayCurrentIdle();
                    SetCloseupCamera(true, true);
                    break;
                case "seat_lobby_1_west_top":
                case "seat_lobby_1_west_bot":
                case "seat_lobby_1_east_top":
                case "seat_lobby_1_east_bot":
                case "seat_lobby_2_west_top":
                case "seat_lobby_2_west_bot":
                case "seat_lobby_2_east_top":
                case "seat_lobby_2_east_bot":
                    await DemoSit(_demoPose);
                    break;
            }
        }
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        _demoPoseReady = true;
    }

    private async Task DemoSit(string seatId)
    {
        OfficeInteractable s = GetInteractable(seatId);
        if (s == null || _arnav == null)
            return;
        _arnav.GlobalPosition = s.GetEntryPosition();
        await _arnav.SitInSeat(s);
        _arnav.PlaySeatedLoop();
        SetCloseupCamera(true, true);
    }

    public override async void _Process(double delta)
    {
        if (!_fullRoomMode && _demoPose != "full_room_no_player")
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

    private Vector2 ClampedCam(Vector2 pos, float z)
    {
        float hw = (VIEWPORT_W * 0.5f) / z;
        float hh = (VIEWPORT_H * 0.5f) / z;
        float tx = LOBBY_W <= hw * 2.0f ? LOBBY_W * 0.5f : Mathf.Clamp(pos.X, hw, LOBBY_W - hw);
        float ty = LOBBY_H <= hh * 2.0f ? LOBBY_H * 0.5f : Mathf.Clamp(pos.Y, hh, LOBBY_H - hh);
        return new Vector2(tx, ty);
    }

    private void SnapCamera()
    {
        if (_dynamicCam != null)
        {
            _dynamicCam.Snap(new Vector2(VIEWPORT_W, VIEWPORT_H));
            return;
        }
        if (_sceneCamera == null)
            return;
        float z = CloseupCameraActive ? CLOSEUP_ZOOM : DEFAULT_ZOOM;
        _sceneCamera.Zoom = new Vector2(z, z);
        _sceneCamera.GlobalPosition = ClampedCam(_arnav != null ? _arnav.GlobalPosition : new Vector2(LOBBY_W * 0.5f, LOBBY_H * 0.5f), z);
    }

    private void UpdateCameraFollow(float delta)
    {
        if (_dynamicCam != null)
        {
            _dynamicCam.Update(delta, GetViewportRect().Size);
            return;
        }
        if (_sceneCamera == null || _arnav == null)
            return;
        Vector2 target = ClampedCam(_arnav.GlobalPosition + new Vector2(0, -10), _sceneCamera.Zoom.X);
        _sceneCamera.GlobalPosition = _sceneCamera.GlobalPosition.Lerp(target, Mathf.Min(1.0f, delta * 7.5f));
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
        float z = active ? CLOSEUP_ZOOM : DEFAULT_ZOOM;
        _sceneCamera.Zoom = new Vector2(z, z);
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
        if (@event is InputEventMouseButton mb && mb.ButtonIndex == MouseButton.Left && mb.Pressed && _arnav != null && !_leaving && _hoveredInteractable == null)
        {
            _arnav.WalkToPoint(GetGlobalMousePosition());
        }
    }

    private void OnInteractableClicked(OfficeInteractable ia)
    {
        if (_leaving)
            return;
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

    private void OnExitTriggerEntered(Node2D body)
    {
        if (body != _arnav || !_exitArmed || _leaving || !string.IsNullOrEmpty(_demoPose) || !DoorOpen)
            return;
        _leaving = true;
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        if (rt != null && !rt.IsTransitioning)
            rt.TransitionTo("res://scenes/corridor.tscn", "lobby_center", _arnav.HoldingDossier);
    }

    private void UpdateSoftPrompt()
    {
        if (_promptPill == null || _promptLabel == null || _arnav == null)
            return;
        string txt = "";
        if (_arnav.IsSeated() && _arnav.ActiveSeat != null)
        {
            string stanceHint = _arnav.SeatedReading ? "Hands Free" : "Hold Dossier";
            txt = $"Press E to Stand   •   [Q] {stanceHint}";
        }
        else if (!_leaving && !_arnav.IsBusyTransition())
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
        if (ia.object_id == "door_corridor")
            return "Enter Main Corridor";
        if (ia.interaction_kind == OfficeInteractable.InteractionKind.Seat)
            return "Sit";
        return !string.IsNullOrEmpty(ia.prompt_verb) ? ia.prompt_verb : "Check " + ia.display_name;
    }

    public OfficeInteractable GetInteractable(string objectId)
    {
        return _interactablesById.TryGetValue(objectId, out OfficeInteractable ia) ? ia : null;
    }

    public Dictionary TriggerInteractable(string objectId)
    {
        OfficeInteractable ia = GetInteractable(objectId);
        if (ia == null)
            return new Dictionary { { "ok", false }, { "error", "Unknown interactable: " + objectId } };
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
        if (ia.object_id == "door_corridor")
        {
            result["entering_corridor"] = true;
            if (DisplayServer.GetName() == "headless")
                SetDoorOpen(true, true);
            else
                _ = EnterCorridorSequence();
        }
        else if (ia.interaction_kind == OfficeInteractable.InteractionKind.Seat)
        {
            result["seated"] = true;
        }
        EmitSignal(SignalName.InteractionPerformed, ia.object_id, result);
        return result;
    }

    private async Task EnterCorridorSequence()
    {
        if (_leaving)
            return;
        _leaving = true;
        if (!DoorOpen)
        {
            SetDoorOpen(true);
            await ToSignal(GetTree().CreateTimer(0.38), SceneTreeTimer.SignalName.Timeout);
        }
        if (_arnav != null && _spawnFromCorridor != null)
        {
            Tween tw = CreateTween();
            tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
            tw.TweenProperty(_arnav, "global_position", _spawnFromCorridor.GlobalPosition + new Vector2(0, -18), 0.24);
            _arnav.FacingDir = "up";
            _arnav.PlayWalk("up");
            await ToSignal(tw, Tween.SignalName.Finished);
        }
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        rt?.TransitionTo("res://scenes/corridor.tscn", "lobby_center", _arnav != null && _arnav.HoldingDossier);
    }

    public void SetDoorOpen(bool openState, bool instant = false)
    {
        DoorOpen = openState;
        if (instant)
        {
            CurrentDoorState = openState ? DoorState.OPEN_IDLE : DoorState.CLOSED_IDLE;
            if (_doorBlocker != null)
                _doorBlocker.Disabled = openState;
            _doorAnim?.Play(openState ? "open" : "closed");
            if (_doorSpillLight != null)
            {
                _doorSpillLight.Enabled = openState;
                _doorSpillLight.Energy = openState ? 0.28f : 0.0f;
            }
            return;
        }
        if (openState)
        {
            CurrentDoorState = DoorState.OPENING;
            _doorAnim?.Play("opening");
            TweenDoorLight(true);
        }
        else
        {
            CurrentDoorState = DoorState.CLOSING;
            if (_doorBlocker != null)
                _doorBlocker.Disabled = false;
            _doorAnim?.Play("closing");
            TweenDoorLight(false);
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
            if (_doorBlocker != null)
                _doorBlocker.Disabled = true;
        }
        else if (_doorAnim.Animation == "closing")
        {
            CurrentDoorState = DoorState.CLOSED_IDLE;
            _doorAnim.Play("closed");
            if (_doorBlocker != null)
                _doorBlocker.Disabled = false;
        }
    }

    private void TweenDoorLight(bool turnOn)
    {
        if (_doorSpillLight == null)
            return;
        if (_doorLightTween != null && _doorLightTween.IsRunning())
            _doorLightTween.Kill();
        _doorLightTween = CreateTween();
        _doorLightTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
        if (turnOn)
        {
            _doorSpillLight.Enabled = true;
            _doorLightTween.TweenProperty(_doorSpillLight, "energy", 0.28f, 0.30);
        }
        else
        {
            _doorLightTween.TweenProperty(_doorSpillLight, "energy", 0.0f, 0.26);
            _doorLightTween.TweenCallback(Callable.From(() =>
            {
                if (!DoorOpen)
                    _doorSpillLight.Enabled = false;
            }));
        }
    }
}
