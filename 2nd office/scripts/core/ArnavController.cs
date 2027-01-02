using Godot;
using System;
using System.Collections.Generic;
using System.Threading.Tasks;

[GlobalClass]
public partial class ArnavController : CharacterBody2D
{
    public enum State
    {
        IDLE,
        WALKING,
        INTERACTING,
        SITTING_DOWN,
        SEATED_IDLE,
        STANDING_UP,
    }

    [Signal]
    public delegate void ActionTriggeredEventHandler(OfficeInteractable interactable);

    [Signal]
    public delegate void SeatedChangedEventHandler(bool isSeated, string seatId);

    [Signal]
    public delegate void StanceChangedEventHandler(bool holdingDossier);

    [Signal]
    public delegate void StateChangedEventHandler(int oldState, int newState);

    private const float GRID_STEP = 14.0f;

    [Export] public float move_speed { get; set; } = 142.0f;
    [Export] public float acceleration { get; set; } = 880.0f;
    [Export] public float deceleration { get; set; } = 1050.0f;
    [Export] public Vector2 room_size { get; set; } = new Vector2(1114.0f, 835.0f);
    [Export] public Rect2 nav_bounds { get; set; } = new Rect2(62.0f, 198.0f, 990.0f, 600.0f);

    public State CurrentState { get; private set; } = State.IDLE;
    public string FacingDir { get; set; } = "up";
    public bool HoldingDossier { get; set; } = false;
    public bool SeatedReading { get; set; } = false;
    public OfficeInteractable ActiveSeat { get; private set; } = null;
    public OfficeInteractable NearestTarget { get; private set; } = null;

    private readonly List<Vector2> _autoPath = new List<Vector2>();
    private OfficeInteractable _pendingInteractable = null;
    private AStarGrid2D _astar = null;
    private int _gridCols = 0;
    private int _gridRows = 0;
    private float _stepPhase = 0.0f;
    private Tween _activeTween = null;

    private AnimatedSprite2D _animSprite;
    private Sprite2D _shadowSprite;
    private CollisionShape2D _footCollider;
    private Area2D _interactionSensor;
    private PointLight2D _selfLight;
    private ShaderMaterial _atmosphereMat;

    public override void _Ready()
    {
        _animSprite = GetNodeOrNull<AnimatedSprite2D>("AnimatedSprite2D");
        _shadowSprite = GetNodeOrNull<Sprite2D>("Shadow");
        _footCollider = GetNodeOrNull<CollisionShape2D>("CollisionShape2D");
        _interactionSensor = GetNodeOrNull<Area2D>("InteractionSensor");

        EnsureInputActions();
        MotionMode = MotionModeEnum.Floating;
        PlayCurrentIdle();
        CallDeferred(nameof(BuildNavigationGrid));
        CallDeferred(nameof(SetupCharacterAtmosphere));
    }

    private CanvasModulate FindRoomAmbientModulate()
    {
        Node cur = this;
        while (cur != null && cur.GetParent() != null && cur.GetParent() != GetTree().Root)
        {
            cur = cur.GetParent();
        }
        if (cur == null)
            return null;
        CanvasModulate direct = cur.GetNodeOrNull<CanvasModulate>("Lighting/AmbientModulate");
        if (direct != null)
            return direct;
        foreach (Node ch in cur.FindChildren("*", "CanvasModulate", true, false))
        {
            if (ch is CanvasModulate cm)
                return cm;
        }
        return null;
    }

    private void SetupCharacterAtmosphere()
    {
        CanvasModulate cm = FindRoomAmbientModulate();
        Color amb = cm != null ? cm.Color : new Color(0.80f, 0.78f, 0.76f, 1.0f);
        bool coolRoom = amb.B > amb.R + 0.02f;

        if (_animSprite != null)
        {
            Shader shader = ResourceLoader.Load<Shader>("res://shaders/arnav_atmosphere.gdshader");
            if (shader != null)
            {
                _atmosphereMat = new ShaderMaterial { Shader = shader };
                _atmosphereMat.SetShaderParameter("ambient_tint", new Vector3(
                    Mathf.Lerp(1.0f, amb.R, 0.85f),
                    Mathf.Lerp(1.0f, amb.G, 0.85f),
                    Mathf.Lerp(1.0f, amb.B, 0.85f)
                ));
                _atmosphereMat.SetShaderParameter("rim_color", coolRoom
                    ? new Vector3(0.76f, 0.88f, 1.0f)
                    : new Vector3(1.0f, 0.88f, 0.70f)
                );
                _animSprite.Material = _atmosphereMat;
            }
        }

        _selfLight = GetNodeOrNull<PointLight2D>("CharacterSelfLight");
        if (_selfLight == null)
        {
            var grad = new Gradient();
            grad.SetOffset(0, 0.0f);
            grad.SetColor(0, new Color(1.0f, 1.0f, 1.0f, 0.72f));
            grad.SetOffset(1, 1.0f);
            grad.SetColor(1, new Color(1.0f, 1.0f, 1.0f, 0.0f));
            grad.AddPoint(0.45f, new Color(1.0f, 1.0f, 1.0f, 0.22f));

            var tex = new GradientTexture2D
            {
                Gradient = grad,
                Width = 192,
                Height = 192,
                Fill = GradientTexture2D.FillEnum.Radial,
                FillFrom = new Vector2(0.5f, 0.5f),
                FillTo = new Vector2(0.5f, 0.0f),
            };

            _selfLight = new PointLight2D
            {
                Name = "CharacterSelfLight",
                Position = new Vector2(0.0f, -34.0f),
                Color = coolRoom
                    ? new Color(0.80f, 0.90f, 1.0f, 1.0f)
                    : new Color(1.0f, 0.89f, 0.74f, 1.0f),
                Energy = 0.16f,
                Texture = tex,
                TextureScale = 0.82f,
                BlendMode = Light2D.BlendModeEnum.Add,
            };
            AddChild(_selfLight);
        }

        if (_shadowSprite != null)
        {
            Color sm = _shadowSprite.Modulate;
            sm.A = 0.85f;
            _shadowSprite.Modulate = sm;
        }
    }

    private void SetState(State newState)
    {
        if (CurrentState == newState)
            return;
        State prev = CurrentState;
        CurrentState = newState;
        EmitSignal(SignalName.StateChanged, (int)prev, (int)newState);
    }

    public string GetStateName()
    {
        return CurrentState.ToString();
    }

    private void BuildNavigationGrid()
    {
        _gridCols = (int)(room_size.X / GRID_STEP);
        _gridRows = (int)(room_size.Y / GRID_STEP);
        _astar = new AStarGrid2D
        {
            Region = new Rect2I(0, 0, _gridCols, _gridRows),
            CellSize = new Vector2(GRID_STEP, GRID_STEP),
            DiagonalMode = AStarGrid2D.DiagonalModeEnum.OnlyIfNoObstacles,
            DefaultComputeHeuristic = AStarGrid2D.Heuristic.Octile,
            DefaultEstimateHeuristic = AStarGrid2D.Heuristic.Octile,
        };
        _astar.Update();

        PhysicsDirectSpaceState2D space = GetWorld2D().DirectSpaceState;
        var probeShape = new CircleShape2D { Radius = 9.5f };
        var query = new PhysicsShapeQueryParameters2D
        {
            Shape = probeShape,
            CollisionMask = 5,
        };

        for (int gy = 0; gy < _gridRows; gy++)
        {
            for (int gx = 0; gx < _gridCols; gx++)
            {
                var pt = new Vector2((gx + 0.5f) * GRID_STEP, (gy + 0.5f) * GRID_STEP);
                if (!nav_bounds.HasPoint(pt))
                {
                    _astar.SetPointSolid(new Vector2I(gx, gy), true);
                }
                else
                {
                    query.Transform = new Transform2D(0.0f, pt + new Vector2(0.0f, -4.0f));
                    if (space.IntersectShape(query, 1).Count > 0)
                    {
                        _astar.SetPointSolid(new Vector2I(gx, gy), true);
                    }
                }
            }
        }
    }

    public bool IsBusyTransition()
    {
        return CurrentState == State.SITTING_DOWN || CurrentState == State.STANDING_UP || CurrentState == State.INTERACTING;
    }

    public bool IsSeated()
    {
        return CurrentState == State.SEATED_IDLE;
    }

    public void ToggleDossierStance()
    {
        if (IsSeated())
        {
            SeatedReading = !SeatedReading;
            PlaySeatedLoop();
            EmitSignal(SignalName.StanceChanged, SeatedReading);
            return;
        }
        if (IsBusyTransition())
            return;
        HoldingDossier = !HoldingDossier;
        if (CurrentState == State.IDLE)
            PlayCurrentIdle();
        EmitSignal(SignalName.StanceChanged, HoldingDossier);
    }

    public override void _PhysicsProcess(double delta)
    {
        float dt = (float)delta;
        UpdateNearestInteractable();

        if (IsBusyTransition())
        {
            Velocity = Vector2.Zero;
            return;
        }

        Vector2 manualDir = Input.GetVector("move_left", "move_right", "move_up", "move_down");

        // Normal movement is disabled while seated; directional input smoothly initiates StandUp()
        if (IsSeated())
        {
            Velocity = Vector2.Zero;
            if (manualDir.LengthSquared() > 0.15f)
                _ = StandUp();
            return;
        }

        if (manualDir.LengthSquared() > 0.001f)
        {
            CancelAutoWalk();
            Vector2 norm = manualDir.Normalized();
            FacingDir = VectorToCardinalOrDiag(norm);
            Velocity = Velocity.MoveToward(norm * move_speed, acceleration * dt);
            SetState(State.WALKING);
            PlayWalk(FacingDir);
            MoveAndSlide();
            AnimateFootstepShadow(dt, true);
            return;
        }

        if (_autoPath.Count > 0)
        {
            Vector2 wp = _autoPath[0];
            Vector2 toWp = wp - GlobalPosition;
            if (toWp.Length() <= 6.0f)
            {
                _autoPath.RemoveAt(0);
                if (_autoPath.Count == 0)
                {
                    Velocity = Vector2.Zero;
                    SetState(State.IDLE);
                    PlayCurrentIdle();
                    AnimateFootstepShadow(dt, false);
                    if (_pendingInteractable != null)
                    {
                        OfficeInteractable targetIa = _pendingInteractable;
                        _pendingInteractable = null;
                        _ = ExecuteInteraction(targetIa);
                    }
                    return;
                }
                wp = _autoPath[0];
                toWp = wp - GlobalPosition;
            }

            Vector2 dirWp = toWp.Normalized();
            FacingDir = VectorToCardinalOrDiag(dirWp);
            Velocity = Velocity.MoveToward(dirWp * move_speed, acceleration * dt);
            SetState(State.WALKING);
            PlayWalk(FacingDir);
            Vector2 beforePos = GlobalPosition;
            MoveAndSlide();
            AnimateFootstepShadow(dt, true);
            if (GlobalPosition.DistanceSquaredTo(beforePos) < 0.04f && Velocity.Length() > 20.0f)
            {
                _autoPath.RemoveAt(0);
            }
            return;
        }

        Velocity = Velocity.MoveToward(Vector2.Zero, deceleration * dt);
        if (Velocity.LengthSquared() > 2.0f)
        {
            MoveAndSlide();
            AnimateFootstepShadow(dt, true);
        }
        else
        {
            Velocity = Vector2.Zero;
            SetState(State.IDLE);
            PlayCurrentIdle();
            AnimateFootstepShadow(dt, false);
        }
    }

    private void AnimateFootstepShadow(float delta, bool moving)
    {
        if (_shadowSprite == null)
            return;
        if (moving)
        {
            _stepPhase += delta * 13.5f;
            float pulse = 1.0f + 0.055f * Mathf.Sin(_stepPhase);
            _shadowSprite.Scale = new Vector2(pulse, pulse);
        }
        else
        {
            _shadowSprite.Scale = _shadowSprite.Scale.Lerp(Vector2.One, Mathf.Min(1.0f, delta * 10.0f));
        }
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        if (@event.IsActionPressed("interact"))
        {
            if (IsSeated())
            {
                _ = StandUp();
                GetViewport().SetInputAsHandled();
            }
            else if (!IsBusyTransition() && NearestTarget != null)
            {
                _ = RequestInteractWith(NearestTarget);
                GetViewport().SetInputAsHandled();
            }
        }
        else if (@event.IsActionPressed("toggle_dossier"))
        {
            ToggleDossierStance();
            GetViewport().SetInputAsHandled();
        }
    }

    public async void WalkToPoint(Vector2 targetPt, OfficeInteractable afterInteractable = null)
    {
        if (IsBusyTransition())
            return;
        if (IsSeated())
            await StandUp();
        _pendingInteractable = afterInteractable;
        var clamped = new Vector2(
            Mathf.Clamp(targetPt.X, nav_bounds.Position.X + 4.0f, nav_bounds.End.X - 4.0f),
            Mathf.Clamp(targetPt.Y, nav_bounds.Position.Y + 4.0f, nav_bounds.End.Y - 4.0f)
        );
        if (GlobalPosition.DistanceTo(clamped) <= 10.0f)
        {
            _autoPath.Clear();
            SetState(State.IDLE);
            PlayCurrentIdle();
            if (_pendingInteractable != null)
            {
                OfficeInteractable ia = _pendingInteractable;
                _pendingInteractable = null;
                await ExecuteInteraction(ia);
            }
            return;
        }

        _autoPath.Clear();
        _autoPath.AddRange(ComputeSmoothPath(GlobalPosition, clamped));
        SetState(State.WALKING);
    }

    public async Task RequestInteractWith(OfficeInteractable ia)
    {
        if (ia == null || IsBusyTransition())
            return;
        if (IsSeated())
        {
            if (ActiveSeat == ia)
            {
                await StandUp();
                return;
            }
            if (ActiveSeat != null && ActiveSeat.object_id == "seat_boss_chair" &&
                (ia.object_id == "desk_director" || ia.object_id == "banker_lamp"))
            {
                EmitSignal(SignalName.ActionTriggered, ia);
                PlaySeatedLoop();
                return;
            }
            await StandUp();
        }

        Vector2 entry = ia.GetEntryPosition();
        float dist = GlobalPosition.DistanceTo(entry);
        float directDist = GlobalPosition.DistanceTo(ia.GlobalPosition);
        if (dist <= 34.0f || (ia.interaction_kind != OfficeInteractable.InteractionKind.Seat && directDist <= 64.0f))
        {
            CancelAutoWalk();
            await ExecuteInteraction(ia);
        }
        else
        {
            WalkToPoint(entry, ia);
        }
    }

    public async Task ExecuteInteraction(OfficeInteractable ia)
    {
        if (ia == null || IsBusyTransition())
            return;
        if (ia.interaction_kind == OfficeInteractable.InteractionKind.Seat)
        {
            await SitInSeat(ia);
            return;
        }

        string cdir = ia.face_dir;
        if (string.IsNullOrEmpty(cdir))
        {
            Vector2 dv = ia.GlobalPosition - GlobalPosition;
            cdir = VectorToCardinal(dv);
        }
        FacingDir = cdir;

        SetState(State.INTERACTING);
        Velocity = Vector2.Zero;
        string animPrefix = ia.anim_style == "touch" ? "interact_touch_" : "interact_dossier_";
        string animName = animPrefix + VectorToCardinalName(cdir);
        if (ia.anim_style == "dossier")
            HoldingDossier = true;

        EmitSignal(SignalName.ActionTriggered, ia);

        if (_animSprite != null && _animSprite.SpriteFrames != null && _animSprite.SpriteFrames.HasAnimation(animName))
        {
            _animSprite.Play(animName);
            await ToSignal(_animSprite, AnimatedSprite2D.SignalName.AnimationFinished);
        }
        else
        {
            await ToSignal(GetTree().CreateTimer(0.42), SceneTreeTimer.SignalName.Timeout);
        }

        if (CurrentState == State.INTERACTING)
        {
            SetState(State.IDLE);
            PlayCurrentIdle();
        }
    }

    public async Task SitInSeat(OfficeInteractable seatIa)
    {
        if (seatIa == null || IsBusyTransition() || !seatIa.IsSeatAvailable())
            return;
        seatIa.ClaimSeat(this);
        SetState(State.SITTING_DOWN);
        Velocity = Vector2.Zero;
        ActiveSeat = seatIa;
        if (_footCollider != null)
            _footCollider.Disabled = true;

        Vector2 anchor = seatIa.seat_anchor != Vector2.Zero ? seatIa.seat_anchor : seatIa.GlobalPosition;
        string orient = NormalizeSeatOrient(seatIa.seat_orientation);
        SeatedReading = seatIa.seat_default_reading || HoldingDossier;

        Vector2 toAnchor = anchor - GlobalPosition;
        if (toAnchor.Length() > 2.0f)
            PlayWalk(VectorToCardinalOrDiag(toAnchor.Normalized()));

        if (_activeTween != null && _activeTween.IsRunning())
            _activeTween.Kill();
        _activeTween = CreateTween().SetParallel(true);
        _activeTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.InOut);
        _activeTween.TweenProperty(this, "global_position", anchor, 0.22);
        if (_shadowSprite != null)
        {
            _activeTween.TweenProperty(_shadowSprite, "scale", new Vector2(0.76f, 0.68f), 0.22);
            _activeTween.TweenProperty(_shadowSprite, "modulate:a", 0.48f, 0.22);
        }
        await ToSignal(_activeTween, Tween.SignalName.Finished);

        string sitAnim = "sit_down_" + orient;
        if (_animSprite != null && _animSprite.SpriteFrames != null && _animSprite.SpriteFrames.HasAnimation(sitAnim))
        {
            _animSprite.Play(sitAnim);
            await ToSignal(_animSprite, AnimatedSprite2D.SignalName.AnimationFinished);
        }

        FacingDir = orient;
        SetState(State.SEATED_IDLE);
        PlaySeatedLoop();
        EmitSignal(SignalName.ActionTriggered, seatIa);
        EmitSignal(SignalName.SeatedChanged, true, seatIa.object_id);
    }

    public async Task StandUp()
    {
        if (!IsSeated() || ActiveSeat == null)
            return;
        SetState(State.STANDING_UP);
        OfficeInteractable seatIa = ActiveSeat;
        string orient = NormalizeSeatOrient(seatIa.seat_orientation);
        Vector2 exitPt = seatIa.GetExitPosition();
        string sid = seatIa.object_id;

        string standAnim = "stand_up_" + orient;
        if (_animSprite != null && _animSprite.SpriteFrames != null && _animSprite.SpriteFrames.HasAnimation(standAnim))
        {
            _animSprite.Play(standAnim);
            await ToSignal(_animSprite, AnimatedSprite2D.SignalName.AnimationFinished);
        }

        if (_activeTween != null && _activeTween.IsRunning())
            _activeTween.Kill();
        _activeTween = CreateTween().SetParallel(true);
        _activeTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
        _activeTween.TweenProperty(this, "global_position", exitPt, 0.22);
        if (_shadowSprite != null)
        {
            _activeTween.TweenProperty(_shadowSprite, "scale", Vector2.One, 0.22);
            _activeTween.TweenProperty(_shadowSprite, "modulate:a", 1.0f, 0.22);
        }
        await ToSignal(_activeTween, Tween.SignalName.Finished);

        if (_footCollider != null)
            _footCollider.Disabled = false;
        seatIa.ReleaseSeat(this);
        ActiveSeat = null;
        FacingDir = VectorToCardinal(exitPt - seatIa.GlobalPosition);
        SetState(State.IDLE);
        PlayCurrentIdle();
        EmitSignal(SignalName.SeatedChanged, false, sid);
    }

    private void CancelAutoWalk()
    {
        _autoPath.Clear();
        _pendingInteractable = null;
    }

    public List<Vector2> ComputeSmoothPath(Vector2 fromPt, Vector2 toPt)
    {
        var output = new List<Vector2>();
        if (_astar == null)
        {
            output.Add(toPt);
            return output;
        }

        Vector2I startCell = NearestWalkableCell(WorldToCell(fromPt));
        Vector2I endCell = NearestWalkableCell(WorldToCell(toPt));
        Vector2[] rawPts = _astar.GetPointPath(startCell, endCell);
        if (rawPts.Length == 0)
        {
            output.Add(toPt);
            return output;
        }

        var worldPts = new List<Vector2>(rawPts.Length);
        foreach (Vector2 p in rawPts)
            worldPts.Add(p + new Vector2(GRID_STEP * 0.5f, GRID_STEP * 0.5f));
        worldPts[worldPts.Count - 1] = toPt;

        var smoothed = new List<Vector2>();
        Vector2 anchor = fromPt;
        int idx = 0;
        while (idx < worldPts.Count)
        {
            int furthest = idx;
            for (int j = worldPts.Count - 1; j > idx; j--)
            {
                if (HasClearLine(anchor, worldPts[j]))
                {
                    furthest = j;
                    break;
                }
            }
            smoothed.Add(worldPts[furthest]);
            anchor = worldPts[furthest];
            idx = furthest + 1;
        }
        return smoothed;
    }

    private bool HasClearLine(Vector2 a, Vector2 b)
    {
        float dist = a.DistanceTo(b);
        if (dist < 4.0f)
            return true;
        int steps = Mathf.Max(2, (int)Mathf.Ceil(dist / 10.0f));
        Vector2 stepV = (b - a) / steps;
        for (int i = 0; i < steps; i++)
        {
            Vector2 cur = a + stepV * i;
            if (TestMove(new Transform2D(0.0f, cur), stepV))
                return false;
        }
        return true;
    }

    private Vector2I WorldToCell(Vector2 pt)
    {
        return new Vector2I(
            Mathf.Clamp((int)(pt.X / GRID_STEP), 0, _gridCols - 1),
            Mathf.Clamp((int)(pt.Y / GRID_STEP), 0, _gridRows - 1)
        );
    }

    private Vector2I NearestWalkableCell(Vector2I cell)
    {
        if (!_astar.IsPointSolid(cell))
            return cell;
        for (int rad = 1; rad < 10; rad++)
        {
            Vector2I best = cell;
            float bestD = float.PositiveInfinity;
            for (int dy = -rad; dy <= rad; dy++)
            {
                for (int dx = -rad; dx <= rad; dx++)
                {
                    var c = new Vector2I(
                        Mathf.Clamp(cell.X + dx, 0, _gridCols - 1),
                        Mathf.Clamp(cell.Y + dy, 0, _gridRows - 1)
                    );
                    if (!_astar.IsPointSolid(c))
                    {
                        float d = dx * dx + dy * dy;
                        if (d < bestD)
                        {
                            bestD = d;
                            best = c;
                        }
                    }
                }
            }
            if (bestD < float.PositiveInfinity)
                return best;
        }
        return cell;
    }

    private void UpdateNearestInteractable()
    {
        if (_interactionSensor == null)
        {
            NearestTarget = null;
            return;
        }
        OfficeInteractable best = null;
        float bestScore = float.PositiveInfinity;
        Vector2 fvec = DirNameToVec(FacingDir);
        foreach (Area2D area in _interactionSensor.GetOverlappingAreas())
        {
            if (area is OfficeInteractable ia)
            {
                Vector2 toIa = ia.GlobalPosition - GlobalPosition;
                float dist = toIa.Length();
                float align = dist > 1.0f ? toIa.Normalized().Dot(fvec) : 1.0f;
                float score = dist - align * 14.0f;
                if (score < bestScore)
                {
                    bestScore = score;
                    best = ia;
                }
            }
        }
        NearestTarget = best;
    }

    public void PlayCurrentIdle()
    {
        string card = VectorToCardinalName(FacingDir);
        string prefix = HoldingDossier ? "idle_dossier_" : "idle_";
        string aname = prefix + card;
        if (_animSprite != null && _animSprite.SpriteFrames != null)
        {
            if (!_animSprite.SpriteFrames.HasAnimation(aname))
                aname = "idle_" + card;
            if (_animSprite.Animation != aname || !_animSprite.IsPlaying())
                _animSprite.Play(aname);
        }
    }

    public void PlayWalk(string dirName)
    {
        string aname = "walk_" + dirName;
        if (_animSprite != null && _animSprite.SpriteFrames != null)
        {
            if (!_animSprite.SpriteFrames.HasAnimation(aname))
                aname = "walk_" + VectorToCardinalName(dirName);
            if (_animSprite.Animation != aname || !_animSprite.IsPlaying())
                _animSprite.Play(aname);
        }
    }

    public void PlaySeatedLoop()
    {
        if (ActiveSeat == null || _animSprite == null || _animSprite.SpriteFrames == null)
            return;
        string orient = NormalizeSeatOrient(ActiveSeat.seat_orientation);
        string aname = (ActiveSeat.use_desk_work_pose && !SeatedReading)
            ? "seated_work_down"
            : (SeatedReading ? "seated_read_" : "seated_idle_") + orient;
        if (!_animSprite.SpriteFrames.HasAnimation(aname))
            aname = "seated_idle_" + orient;
        if (!_animSprite.SpriteFrames.HasAnimation(aname))
            aname = "idle_" + orient;
        if (_animSprite.SpriteFrames.HasAnimation(aname))
            _animSprite.Play(aname);
    }

    private static string NormalizeSeatOrient(string o) => o switch
    {
        "front" => "down",
        "back" => "up",
        "up" or "down" or "left" or "right" => o,
        _ => "down",
    };

    private static Vector2 DirNameToVec(string d) => d switch
    {
        "up" => Vector2.Up,
        "down" => Vector2.Down,
        "left" => Vector2.Left,
        "right" => Vector2.Right,
        "up_left" => new Vector2(-1, -1).Normalized(),
        "up_right" => new Vector2(1, -1).Normalized(),
        "down_left" => new Vector2(-1, 1).Normalized(),
        "down_right" => new Vector2(1, 1).Normalized(),
        _ => Vector2.Down,
    };

    public static string VectorToCardinalName(string d)
    {
        if (d == "up" || d == "down" || d == "left" || d == "right")
            return d;
        if (d.EndsWith("left"))
            return "left";
        if (d.EndsWith("right"))
            return "right";
        return "down";
    }

    public static string VectorToCardinal(Vector2 v)
    {
        if (Mathf.Abs(v.X) > Mathf.Abs(v.Y))
            return v.X >= 0.0f ? "right" : "left";
        return v.Y >= 0.0f ? "down" : "up";
    }

    public static string VectorToCardinalOrDiag(Vector2 dir)
    {
        if (dir.LengthSquared() < 0.001f)
            return "down";
        float angle = Mathf.RadToDeg(dir.Angle());
        if (angle >= -22.5f && angle < 22.5f) return "right";
        if (angle >= 22.5f && angle < 67.5f) return "down_right";
        if (angle >= 67.5f && angle < 112.5f) return "down";
        if (angle >= 112.5f && angle < 157.5f) return "down_left";
        if (angle >= 157.5f || angle < -157.5f) return "left";
        if (angle >= -157.5f && angle < -112.5f) return "up_left";
        if (angle >= -112.5f && angle < -67.5f) return "up";
        return "up_right";
    }

    private static void EnsureInputActions()
    {
        AddKeyAction("move_up", Key.W, Key.Up);
        AddKeyAction("move_down", Key.S, Key.Down);
        AddKeyAction("move_left", Key.A, Key.Left);
        AddKeyAction("move_right", Key.D, Key.Right);
        AddKeyAction("interact", Key.E, Key.Space, Key.Enter);
        AddKeyAction("toggle_dossier", Key.Q, Key.R);
        AddKeyAction("toggle_camera", Key.C, Key.Tab);
    }

    private static void AddKeyAction(string actionName, params Key[] keys)
    {
        if (!InputMap.HasAction(actionName))
            InputMap.AddAction(actionName);
        foreach (Key k in keys)
        {
            bool exists = false;
            foreach (InputEvent ev in InputMap.ActionGetEvents(actionName))
            {
                if (ev is InputEventKey ek && ek.PhysicalKeycode == k)
                {
                    exists = true;
                    break;
                }
            }
            if (!exists)
            {
                InputMap.ActionAddEvent(actionName, new InputEventKey
                {
                    PhysicalKeycode = k,
                    Keycode = k,
                });
            }
        }
    }
}
