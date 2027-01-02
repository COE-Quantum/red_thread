using Godot;

public partial class InterrogationRoom : Node2D
{
    public enum DoorState
    {
        CLOSED_IDLE,
        OPENING,
        OPEN_IDLE,
        CLOSING,
    }

    private const float ROOM_W = 543.0f;
    private const float ROOM_H = 724.0f;
    private const float VIEWPORT_W = 1114.0f;
    private const float VIEWPORT_H = 835.0f;
    private const float DEFAULT_ZOOM = 1.24f;
    private const float CLOSEUP_ZOOM = 1.54f;

    public DoorState CurrentDoorState { get; private set; } = DoorState.CLOSED_IDLE;
    public bool DoorOpen { get; private set; } = false;
    public bool CloseupCameraActive { get; private set; } = false;
    private bool _exitArmed = false;
    private bool _leaving = false;

    private string _capturePath = "";
    private string _demoPose = "";
    private bool _fullRoomMode = false;
    private bool _demoPoseReady = true;
    private int _quitAfterFrames = -1;
    private int _renderedFrames = 0;

    private Tween _camTween = null;
    private Tween _doorLightTween = null;

    private AnimatedSprite2D _doorAnim;
    private CollisionShape2D _doorBlocker;
    private Area2D _doorAutoSensor;
    private Area2D _corridorExitTrigger;
    private Marker2D _spawnFromCorridor;
    private PointLight2D _doorSpillLight;
    private ArnavController _arnav;
    private Camera2D _sceneCamera;
    private DynamicRoomCamera _dynamicCam;

    public override void _Ready()
    {
        _doorAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorIntHinge/DoorIntAnim");
        _doorBlocker = GetNodeOrNull<CollisionShape2D>("Collisions/DoorIntBlocker/Shape");
        _doorAutoSensor = GetNodeOrNull<Area2D>("WallFixtures/DoorIntHinge/DoorAutoSensor");
        _corridorExitTrigger = GetNodeOrNull<Area2D>("WallFixtures/DoorIntHinge/CorridorExitTrigger");
        _spawnFromCorridor = GetNodeOrNull<Marker2D>("SpawnFromCorridor");
        _doorSpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightDoorSpill");
        _arnav = GetNodeOrNull<ArnavController>("Furniture/Arnav");
        _sceneCamera = GetNodeOrNull<Camera2D>("SceneCamera");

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

        if (_doorAutoSensor != null)
        {
            _doorAutoSensor.BodyEntered += OnDoorSensorEntered;
            _doorAutoSensor.BodyExited += OnDoorSensorExited;
        }
        if (_corridorExitTrigger != null)
            _corridorExitTrigger.BodyEntered += OnExitTriggerEntered;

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
            GetTree().CreateTimer(0.6).Timeout += () =>
            {
                _exitArmed = true;
                if (_corridorExitTrigger != null && _arnav != null && _corridorExitTrigger.OverlapsBody(_arnav))
                    OnExitTriggerEntered(_arnav);
            };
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
            _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition + new Vector2(-42.0f, 128.0f);
            _arnav.FacingDir = "right";
            _arnav.PlayCurrentIdle();
            SnapCamera();
        }
        else if (_demoPose == "door_open" && _arnav != null)
        {
            SetDoorOpen(true, true);
            _arnav.GlobalPosition = _spawnFromCorridor.GlobalPosition;
            _arnav.FacingDir = "up";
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

        if ((!string.IsNullOrEmpty(_capturePath) || _quitAfterFrames > 0) && _demoPoseReady)
        {
            _renderedFrames++;
            const int captureFrame = 6;
            if (!string.IsNullOrEmpty(_capturePath) && _renderedFrames == captureFrame)
            {
                string savePath = _capturePath;
                _capturePath = "";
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
        if (@event is InputEventMouseButton mb && mb.ButtonIndex == MouseButton.Left && mb.Pressed && _arnav != null && !_leaving)
        {
            _arnav.WalkToPoint(GetGlobalMousePosition());
        }
    }

    private void OnDoorSensorEntered(Node2D body)
    {
        if (body == _arnav && !_leaving && string.IsNullOrEmpty(_demoPose))
            SetDoorOpen(true);
    }

    private void OnDoorSensorExited(Node2D body)
    {
        if (body == _arnav && !_leaving && string.IsNullOrEmpty(_demoPose))
        {
            _exitArmed = true;
            SetDoorOpen(false);
        }
    }

    private void OnExitTriggerEntered(Node2D body)
    {
        if (body != _arnav || !_exitArmed || _leaving || !string.IsNullOrEmpty(_demoPose) || !DoorOpen)
            return;
        _leaving = true;
        RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
        if (rt != null && !rt.IsTransitioning)
            rt.TransitionTo("res://scenes/corridor.tscn", "from_interrogation", _arnav.HoldingDossier);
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
