using Godot;
using Godot.Collections;
using System.Threading.Tasks;

public partial class ObservationRoom : Node2D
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

    private const float ROOM_W = 559.0f;
    private const float ROOM_H = 744.0f;
    private const float VIEWPORT_W = 1114.0f;
    private const float VIEWPORT_H = 835.0f;
    private const float DEFAULT_ZOOM = 1.24f;
    private const float CLOSEUP_ZOOM = 1.54f;

    public bool DoorLocked { get; private set; } = false;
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

    private Node2D _doorHinge;
    private AnimatedSprite2D _doorAnim;
    private CollisionShape2D _doorBlocker;
    private Area2D _corridorExitTrigger;
    private Marker2D _spawnFromCorridor;
    private PointLight2D _keypadLight;
    private PointLight2D _doorSpillLight;
    private ArnavController _arnav;
    private Camera2D _sceneCamera;
    private DynamicRoomCamera _dynamicCam;
    private PanelContainer _promptPill;
    private Label _promptLabel;

    public override void _Ready()
    {
        _doorHinge = GetNodeOrNull<Node2D>("WallFixtures/DoorObsHinge");
        _doorAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorObsHinge/DoorObsAnim");
        _doorBlocker = GetNodeOrNull<CollisionShape2D>("Collisions/DoorObsBlocker/Shape");
        _corridorExitTrigger = GetNodeOrNull<Area2D>("WallFixtures/DoorObsHinge/CorridorExitTrigger");
        _spawnFromCorridor = GetNodeOrNull<Marker2D>("SpawnFromCorridor");
        _keypadLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightKeypadObs");
        _doorSpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightDoorSpill");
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
            if (_spawnFromCorridor != null)
                _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition;
            RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
            if (rt != null)
            {
                rt.ConsumeSpawnId();
                _arnav.HoldingDossier = rt.ConsumeCarriedDossier(_arnav.HoldingDossier);
            }
            _arnav.FacingDir = "down";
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

        DoorLocked = GetNodeOrNull<WorkstationState>("/root/WorkstationState")?.GetRoomFlag("door_r302_locked", DoorLocked) ?? DoorLocked;
        UpdateKeypadVisual();
        _dynamicCam = new DynamicRoomCamera
        {
            Camera = _sceneCamera,
            Target = _arnav,
            RoomRect = new Rect2(0, 0, ROOM_W, ROOM_H),
            BaseZoom = DEFAULT_ZOOM,
            SitZoom = 1.38f,
            CloseupZoom = CLOSEUP_ZOOM,
            LookAheadWalkDist = 42.0f,
            LookAheadIdleDist = 14.0f,
            LookAheadSitDist = 30.0f,
            VerticalBias = -18.0f,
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
            GetTree().CreateTimer(0.5).Timeout += () => _exitArmed = true;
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
                float z = VIEWPORT_H / ROOM_H;
                _sceneCamera.Zoom = new Vector2(z, z);
                _sceneCamera.GlobalPosition = new Vector2(ROOM_W * 0.5f, ROOM_H * 0.5f);
            }
        }
        else if (_demoPose == "with_arnav" && _arnav != null)
        {
            _arnav.GlobalPosition = new Vector2(278.0f, 360.0f);
            _arnav.FacingDir = "left";
            _arnav.PlayCurrentIdle();
            SnapCamera();
        }
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        _demoPoseReady = true;
    }

    public override async void _Process(double delta)
    {
        if (!_fullRoomMode && _demoPose != "full_room_no_player" && _dynamicCam != null)
            _dynamicCam.Update((float)delta, GetViewportRect().Size);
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
        float tx = ROOM_W <= hw * 2.0f ? ROOM_W * 0.5f : Mathf.Clamp(pos.X, hw, ROOM_W - hw);
        float ty = ROOM_H <= hh * 2.0f ? ROOM_H * 0.5f : Mathf.Clamp(pos.Y, hh, ROOM_H - hh);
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
        _sceneCamera.GlobalPosition = ClampedCam((CloseupCameraActive && _arnav != null) ? _arnav.GlobalPosition : new Vector2(ROOM_W * 0.5f, ROOM_H * 0.5f), z);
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
            rt.TransitionTo("res://scenes/corridor.tscn", "from_observation", _arnav.HoldingDossier);
    }

    private void UpdateSoftPrompt()
    {
        if (_promptPill == null || _promptLabel == null || _arnav == null)
            return;
        string txt = "";
        if (!_leaving && !_arnav.IsBusyTransition())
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

    private string ContextualVerb(OfficeInteractable ia) => ia.object_id switch
    {
        "door_observation_exit" => DoorLocked ? "Unlock Door" : "Return to Corridor",
        "keypad_observation" => DoorLocked ? "Unlock Door" : "Lock Door",
        _ => !string.IsNullOrEmpty(ia.prompt_verb) ? ia.prompt_verb : "Check " + ia.display_name,
    };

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
        switch (ia.object_id)
        {
            case "keypad_observation":
                if (DoorOpen && !DoorLocked)
                    SetDoorOpen(false);
                DoorLocked = !DoorLocked;
                GetNodeOrNull<WorkstationState>("/root/WorkstationState")?.SetRoomFlag("door_r302_locked", DoorLocked);
                UpdateKeypadVisual();
                result["door_locked"] = DoorLocked;
                break;
            case "door_observation_exit":
                if (DoorLocked)
                {
                    PlayLockedRattle();
                    result["blocked_by_lock"] = true;
                }
                else
                {
                    result["blocked_by_lock"] = false;
                    result["returning_to_corridor"] = true;
                    if (DisplayServer.GetName() == "headless")
                        SetDoorOpen(true, true);
                    else
                        _ = ExitToCorridorSequence();
                }
                break;
        }
        EmitSignal(SignalName.InteractionPerformed, ia.object_id, result);
        return result;
    }

    private async Task ExitToCorridorSequence()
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
            tw.TweenProperty(_arnav, "global_position", _spawnFromCorridor.GlobalPosition + new Vector2(0, -18), 0.22);
            _arnav.FacingDir = "up";
            _arnav.PlayWalk("up");
            await ToSignal(tw, Tween.SignalName.Finished);
        }
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        rt?.TransitionTo("res://scenes/corridor.tscn", "from_observation", _arnav != null && _arnav.HoldingDossier);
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
                _doorSpillLight.Energy = openState ? 0.26f : 0.0f;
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
            _doorLightTween.TweenProperty(_doorSpillLight, "energy", 0.26f, 0.30);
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

    private void PlayLockedRattle()
    {
        if (_doorHinge == null)
            return;
        Vector2 bp = _doorHinge.Position;
        Tween tw = CreateTween();
        tw.TweenProperty(_doorHinge, "position", bp + new Vector2(1.5f, 0.0f), 0.04);
        tw.TweenProperty(_doorHinge, "position", bp + new Vector2(-1.5f, 0.0f), 0.04);
        tw.TweenProperty(_doorHinge, "position", bp, 0.04);
        if (_keypadLight != null)
        {
            Tween twk = CreateTween();
            twk.TweenProperty(_keypadLight, "energy", 0.50f, 0.06);
            twk.TweenProperty(_keypadLight, "energy", 0.20f, 0.14);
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
