using Godot;
using Godot.Collections;
using System.Collections.Generic;
using System.Threading.Tasks;

public partial class Corridor : Node2D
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
	public delegate void DoorR104StateChangedEventHandler(string stateName);

	private const float CORRIDOR_W = 2000.0f;
	private const float CORRIDOR_H = 667.0f;
	private const float VIEWPORT_W = 1114.0f;
	private const float VIEWPORT_H = 835.0f;
	private const float DEFAULT_ZOOM = 1.30f;
	private const float CLOSEUP_ZOOM = 1.58f;

	public bool DoorR104Locked { get; private set; } = false;
	public DoorState DoorR104State { get; private set; } = DoorState.CLOSED_IDLE;
	public bool DoorR104Open { get; private set; } = false;
	public bool CloseupCameraActive { get; private set; } = false;
	private bool _enteringRoom = false;

	private readonly System.Collections.Generic.Dictionary<string, OfficeInteractable> _interactablesById = new();
	private OfficeInteractable _hoveredInteractable = null;
	private bool _promptVisibleState = false;
	private Tween _promptTween = null;
	private Tween _camTween = null;
	private Tween _doorLightTween = null;

	private string _capturePath = "";
	private string _demoPose = "";
	private bool _fullCorridorMode = false;
	private bool _demoPoseReady = true;
	private int _quitAfterFrames = -1;
	private int _renderedFrames = 0;

	private Node2D _doorHinge;
	private AnimatedSprite2D _doorAnim;
	private AnimatedSprite2D _doorR101Anim;
	private AnimatedSprite2D _doorR201Anim;
	private AnimatedSprite2D _doorR301Anim;
	private AnimatedSprite2D _doorR302Anim;
	private AnimatedSprite2D _doorLobbyAnim;
	private CollisionShape2D _doorR104Blocker;
	private Marker2D _spawnFromDirector;
	private Marker2D _spawnFromEvidence;
	private Marker2D _spawnFromBriefing;
	private Marker2D _spawnFromInterrogation;
	private Marker2D _spawnFromObservation;
	private Marker2D _spawnLobbyCenter;
	private PointLight2D _keypadLight;
	private PointLight2D _r101SpillLight;
	private PointLight2D _r201SpillLight;
	private PointLight2D _r104SpillLight;
	private PointLight2D _r301SpillLight;
	private PointLight2D _r302SpillLight;
	private ArnavController _arnav;
	private Camera2D _sceneCamera;
	private DynamicRoomCamera _dynamicCam;
	private PanelContainer _promptPill;
	private Label _promptLabel;

	public override void _Ready()
	{
		_doorHinge = GetNodeOrNull<Node2D>("WallFixtures/DoorR104Hinge");
		_doorAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR104Hinge/DoorR104Anim");
		_doorR101Anim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR101Hinge/DoorR101Anim");
		_doorR201Anim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR201Hinge/DoorR201Anim");
		_doorR301Anim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR301Hinge/DoorR301Anim");
		_doorR302Anim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR302Hinge/DoorR302Anim");
		_doorLobbyAnim = GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorLobbyGlassAnim");
		_doorR104Blocker = GetNodeOrNull<CollisionShape2D>("Collisions/DoorR104Blocker/Shape");
		_spawnFromDirector = GetNodeOrNull<Marker2D>("SpawnFromDirector");
		_spawnFromEvidence = GetNodeOrNull<Marker2D>("SpawnFromEvidence");
		_spawnFromBriefing = GetNodeOrNull<Marker2D>("SpawnFromBriefing");
		_spawnFromInterrogation = GetNodeOrNull<Marker2D>("SpawnFromInterrogation");
		_spawnFromObservation = GetNodeOrNull<Marker2D>("SpawnFromObservation");
		_spawnLobbyCenter = GetNodeOrNull<Marker2D>("SpawnLobbyCenter");
		_keypadLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightKeypadR104");
		_r101SpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightR101Spill");
		_r201SpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightR201Spill");
		_r104SpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightR104Spill");
		_r301SpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightR301Spill");
		_r302SpillLight = GetNodeOrNull<PointLight2D>("Lighting/Lights/LightR302Spill");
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
		_doorR101Anim?.Play("closed");
		_doorR201Anim?.Play("closed");
		_doorR301Anim?.Play("closed");
		_doorR302Anim?.Play("closed");
		_doorLobbyAnim?.Play("closed");
		GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR102Hinge2/DoorR102Anim")?.Play("closed");
		GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR103Hinge/DoorR103Anim")?.Play("closed");

		if (_r101SpillLight != null) { _r101SpillLight.Enabled = false; _r101SpillLight.Energy = 0.0f; }
		if (_r201SpillLight != null) { _r201SpillLight.Enabled = false; _r201SpillLight.Energy = 0.0f; }
		if (_r104SpillLight != null) { _r104SpillLight.Enabled = false; _r104SpillLight.Energy = 0.0f; }
		if (_r301SpillLight != null) { _r301SpillLight.Enabled = false; _r301SpillLight.Energy = 0.0f; }
		if (_r302SpillLight != null) { _r302SpillLight.Enabled = false; _r302SpillLight.Energy = 0.0f; }

		if (_arnav != null)
		{
			_arnav.ActionTriggered += OnArnavActionTriggered;
			RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
			string incomingSpawn = rt != null ? rt.ConsumeSpawnId() : "";
			if (incomingSpawn == "from_evidence" && _spawnFromEvidence != null)
			{
				_arnav.GlobalPosition = _spawnFromEvidence.GlobalPosition;
				_arnav.FacingDir = "down";
			}
			else if (incomingSpawn == "from_briefing" && _spawnFromBriefing != null)
			{
				_arnav.GlobalPosition = _spawnFromBriefing.GlobalPosition;
				_arnav.FacingDir = "up";
			}
			else if (incomingSpawn == "from_interrogation" && _spawnFromInterrogation != null)
			{
				_arnav.GlobalPosition = _spawnFromInterrogation.GlobalPosition;
				_arnav.FacingDir = "up";
			}
			else if (incomingSpawn == "from_observation" && _spawnFromObservation != null)
			{
				_arnav.GlobalPosition = _spawnFromObservation.GlobalPosition;
				_arnav.FacingDir = "up";
			}
			else if (incomingSpawn == "lobby_center" && _spawnLobbyCenter != null)
			{
				_arnav.GlobalPosition = _spawnLobbyCenter.GlobalPosition;
				_arnav.FacingDir = "up";
			}
			else if (incomingSpawn == "from_forensics")
			{
			 _arnav.GlobalPosition = new Vector2(693, 290);
			 _arnav.FacingDir = "down";
			var door = GetNodeOrNull<AnimatedSprite2D>(
			"WallFixtures/DoorR102Hinge2/DoorR102Anim");
			Callable.From(() => { _ = PlayDoorReturn(door, 693); })
			.CallDeferred();
			} 
			else if (incomingSpawn == "from_detectives")
		   {
			_arnav.GlobalPosition = new Vector2(1306, 290);
		   _arnav.FacingDir = "down";

		   var door = GetNodeOrNull<AnimatedSprite2D>(
		  "WallFixtures/DoorR103Hinge/DoorR103Anim");
		  Callable.From(() => {
		_ = PlayDoorReturn(door, 1306);
		}).CallDeferred();
		}
			else if (_spawnFromDirector != null)
			{
				_arnav.GlobalPosition = _spawnFromDirector.GlobalPosition;
				_arnav.FacingDir = "down";
			}
			if (rt != null)
				_arnav.HoldingDossier = rt.ConsumeCarriedDossier(_arnav.HoldingDossier);
			_arnav.PlayCurrentIdle();
		}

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

		DoorR104Locked = GetNodeOrNull<WorkstationState>("/root/WorkstationState")?.GetRoomFlag("door_r104_locked", DoorR104Locked) ?? DoorR104Locked;
		UpdateKeypadVisual();
		_dynamicCam = new DynamicRoomCamera
		{
			Camera = _sceneCamera,
			Target = _arnav,
			RoomRect = new Rect2(0, 0, CORRIDOR_W, CORRIDOR_H),
			BaseZoom = DEFAULT_ZOOM,
			SitZoom = 1.42f,
			CloseupZoom = CLOSEUP_ZOOM,
			LookAheadWalkDist = 64.0f,
			LookAheadIdleDist = 20.0f,
			LookAheadSitDist = 36.0f,
			VerticalBias = -14.0f,
		};
		SnapCameraToPlayer();
		ParseCliArgs();
		if (_fullCorridorMode || _demoPose == "full_room_no_player")
			_dynamicCam.Paused = true;
		if (_fullCorridorMode || !string.IsNullOrEmpty(_demoPose))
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
		else if (arg == "--full-corridor")
			_fullCorridorMode = true;
	}

	private async void ApplyDemoPoseDeferred()
	{
		if (_fullCorridorMode || _demoPose == "full_room_no_player")
		{
			if (_arnav != null)
				_arnav.Visible = false;
			if (_sceneCamera != null)
			{
				_sceneCamera.LimitLeft = -1000;
				_sceneCamera.LimitRight = 3000;
				_sceneCamera.LimitTop = -1000;
				_sceneCamera.LimitBottom = 2000;
				float zx = VIEWPORT_W / CORRIDOR_W;
				_sceneCamera.Zoom = new Vector2(zx, zx);
				_sceneCamera.GlobalPosition = new Vector2(CORRIDOR_W * 0.5f, CORRIDOR_H * 0.5f);
			}
		}
		else if (_arnav != null)
		{
			switch (_demoPose)
			{
				case "r104_spawn":
					_arnav.GlobalPosition = _spawnFromDirector.GlobalPosition;
					_arnav.FacingDir = "down";
					_arnav.PlayCurrentIdle();
					SnapCameraToPlayer();
					break;
				case "r104_door_open":
					SetR104DoorOpen(true, true);
					_arnav.GlobalPosition = _spawnFromDirector.GlobalPosition + new Vector2(0, -14);
					_arnav.FacingDir = "up";
					_arnav.PlayCurrentIdle();
					SetCloseupCamera(true, true);
					break;
				case "r301_door_open":
					_doorR301Anim?.Play("open");
					if (_r301SpillLight != null) { _r301SpillLight.Enabled = true; _r301SpillLight.Energy = 0.28f; }
					_arnav.GlobalPosition = _spawnFromInterrogation != null ? _spawnFromInterrogation.GlobalPosition + new Vector2(0, 12) : new Vector2(1329, 404);
					_arnav.FacingDir = "down";
					_arnav.PlayCurrentIdle();
					SetCloseupCamera(true, true);
					break;
				case "r302_door_open":
					_doorR302Anim?.Play("open");
					if (_r302SpillLight != null) { _r302SpillLight.Enabled = true; _r302SpillLight.Energy = 0.28f; }
					_arnav.GlobalPosition = _spawnFromObservation != null ? _spawnFromObservation.GlobalPosition + new Vector2(0, 12) : new Vector2(1720, 404);
					_arnav.FacingDir = "down";
					_arnav.PlayCurrentIdle();
					SetCloseupCamera(true, true);
					break;
				case "lobby_glass_open":
					_doorLobbyAnim?.Play("open");
					_arnav.GlobalPosition = _spawnLobbyCenter.GlobalPosition + new Vector2(20, 8);
					_arnav.FacingDir = "down";
					_arnav.PlayCurrentIdle();
					SetCloseupCamera(true, true);
					break;
				case "center_walk":
					_arnav.GlobalPosition = new Vector2(1010.0f, 296.0f);
					_arnav.FacingDir = "right";
					_arnav.PlayWalk("right");
					SnapCameraToPlayer();
					break;
				case "west_wing":
					_arnav.GlobalPosition = new Vector2(470.0f, 354.0f);
					_arnav.FacingDir = "left";
					_arnav.PlayCurrentIdle();
					SnapCameraToPlayer();
					break;
			}
		}
		await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
		await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
		_demoPoseReady = true;
	}

	public override async void _Process(double delta)
	{
		if (!_fullCorridorMode && _demoPose != "full_room_no_player")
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

	private Vector2 ClampedCameraTarget(Vector2 pos, float z)
	{
		float halfW = (VIEWPORT_W * 0.5f) / z;
		float halfH = (VIEWPORT_H * 0.5f) / z;
		float tx = CORRIDOR_W > halfW * 2.0f ? Mathf.Clamp(pos.X, halfW, CORRIDOR_W - halfW) : CORRIDOR_W * 0.5f;
		float ty = CORRIDOR_H > halfH * 2.0f ? Mathf.Clamp(pos.Y, halfH, CORRIDOR_H - halfH) : CORRIDOR_H * 0.5f;
		return new Vector2(tx, ty);
	}

	private void SnapCameraToPlayer()
	{
		if (_dynamicCam != null)
		{
			_dynamicCam.Snap(new Vector2(VIEWPORT_W, VIEWPORT_H));
			return;
		}
		if (_sceneCamera == null || _arnav == null)
			return;
		float z = CloseupCameraActive ? CLOSEUP_ZOOM : DEFAULT_ZOOM;
		_sceneCamera.Zoom = new Vector2(z, z);
		_sceneCamera.GlobalPosition = ClampedCameraTarget(_arnav.GlobalPosition + new Vector2(0, -10), z);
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
		float z = _sceneCamera.Zoom.X;
		Vector2 target = ClampedCameraTarget(_arnav.GlobalPosition + new Vector2(0, -10), z);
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
		if (@event is InputEventMouseButton mb && mb.ButtonIndex == MouseButton.Left && mb.Pressed && _arnav != null && !_enteringRoom)
		{
			_arnav.WalkToPoint(GetGlobalMousePosition());
		}
	}

	private void OnInteractableClicked(OfficeInteractable ia)
	{
		if (_enteringRoom)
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

	private void UpdateSoftPrompt()
	{
		if (_promptPill == null || _promptLabel == null || _arnav == null)
			return;
		string txt = "";
		if (!_enteringRoom && !_arnav.IsBusyTransition())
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
		"door_evidence_r101" => "Enter Evidence Room (R-101)",
		"door_briefing_r201" => "Enter Briefing Room (R-105)",
		"door_director_office" => DoorR104Locked ? "Door Locked (R-104)" : "Enter Director's Office (R-104)",
		"door_interrogation_r301" => "Enter Interrogation Room (R-106)",
		"door_observation_r302" => "Enter Observation Room (R-107)",
		"door_forensics_r102" => "Enter Forensics Lab (R-102)",
		"door_detectives_r103" => "Enter Detectives Department (R-103)",
		"door_lobby_glass" => "Enter Main Lobby",
		"keypad_director" => DoorR104Locked ? "Unlock R-104" : "Lock R-104",
		_ => !string.IsNullOrEmpty(ia.prompt_verb) ? ia.prompt_verb : "Check " + ia.display_name,
	};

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
			case "keypad_director":
				if (DoorR104Open && !DoorR104Locked)
					SetR104DoorOpen(false);
				DoorR104Locked = !DoorR104Locked;
				GetNodeOrNull<WorkstationState>("/root/WorkstationState")?.SetRoomFlag("door_r104_locked", DoorR104Locked);
				UpdateKeypadVisual();
				result["door_r104_locked"] = DoorR104Locked;
				result["door_r104_open"] = DoorR104Open;
				break;

			case "door_director_office":
				if (DoorR104Locked)
				{
					PlayR104LockedRattle();
					result["blocked_by_lock"] = true;
					result["door_r104_open"] = false;
				}
				else
				{
					result["blocked_by_lock"] = false;
					result["entering_director_office"] = true;
					if (DisplayServer.GetName() == "headless")
						SetR104DoorOpen(true, true);
					else
						_ = EnterDirectorOfficeSequence();
					result["door_r104_open"] = true;
				}
				break;

			case "door_interrogation_r301":
				result["entering_interrogation"] = true;
				if (DisplayServer.GetName() == "headless")
					_doorR301Anim?.Play("open");
				else
					_ = EnterSouthRoomSequence(_doorR301Anim, _r301SpillLight, _spawnFromInterrogation, "res://scenes/interrogation_room.tscn");
				break;

			case "door_observation_r302":
				result["entering_observation"] = true;
				if (DisplayServer.GetName() == "headless")
					_doorR302Anim?.Play("open");
				else
					_ = EnterSouthRoomSequence(_doorR302Anim, _r302SpillLight, _spawnFromObservation, "res://scenes/observation_room.tscn");
				break;

			case "door_lobby_glass":
				result["entering_lobby"] = true;
				if (DisplayServer.GetName() == "headless")
					_doorLobbyAnim?.Play("open");
				else
					_ = EnterSouthRoomSequence(_doorLobbyAnim, null, _spawnLobbyCenter, "res://scenes/lobby.tscn");
				break;

			case "door_evidence_r101":
				result["entering_evidence"] = true;
				if (DisplayServer.GetName() == "headless")
					_doorR101Anim?.Play("open");
				else
					_ = EnterNorthRoomSequence(_doorR101Anim, _r101SpillLight, _spawnFromEvidence, "res://scenes/evidence_room.tscn");
				break;
			case "door_forensics_r102":
				result["entering_forensics"] = true;
				if (DisplayServer.GetName() == "headless")
					GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR102Hinge2/DoorR102Anim")?.Play("open");
				else
					_ = EnterNorthRoom(
						"WallFixtures/DoorR102Hinge2/DoorR102Anim",
						693,
						"res://scenes/forensics_lab.tscn"
					);
				break;

			case "door_detectives_r103":
				result["entering_detectives"] = true;
				if (DisplayServer.GetName() == "headless")
					GetNodeOrNull<AnimatedSprite2D>("WallFixtures/DoorR103Hinge/DoorR103Anim")?.Play("open");
				else
					_ = EnterNorthRoom(
						"WallFixtures/DoorR103Hinge/DoorR103Anim",
						1306,
						"res://scenes/detective_department.tscn"
					);
				break;

			case "door_briefing_r201":
				result["entering_briefing"] = true;
				if (DisplayServer.GetName() == "headless")
					_doorR201Anim?.Play("open");
				else
					_ = EnterSouthRoomSequence(_doorR201Anim, _r201SpillLight, _spawnFromBriefing, "res://scenes/briefing_room.tscn");
				break;
		}

		EmitSignal(SignalName.InteractionPerformed, ia.object_id, result);
		return result;
	}

	private async Task EnterNorthRoomSequence(AnimatedSprite2D anim, PointLight2D spill, Marker2D spawnM, string scenePath)
	{
		if (_enteringRoom)
			return;
		_enteringRoom = true;
		anim?.Play("opening");
		if (spill != null)
		{
			spill.Enabled = true;
			Tween twl = CreateTween();
			twl.TweenProperty(spill, "energy", 0.30f, 0.32);
		}
		await ToSignal(GetTree().CreateTimer(0.38), SceneTreeTimer.SignalName.Timeout);
		if (_arnav != null && spawnM != null)
		{
			_arnav.SetPhysicsProcess(false);
			_arnav.SetProcessUnhandledInput(false);
			_arnav.Velocity = Vector2.Zero;
			Tween tw = CreateTween();
			tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
			tw.TweenProperty(_arnav, "global_position", spawnM.GlobalPosition + new Vector2(0, -18), 0.24);
			_arnav.FacingDir = "up";
			_arnav.PlayWalk("up");
			await ToSignal(tw, Tween.SignalName.Finished);
		}
		RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
		rt?.TransitionTo(scenePath, "from_corridor", _arnav != null && _arnav.HoldingDossier);
	}

	private async Task EnterSouthRoomSequence(AnimatedSprite2D anim, PointLight2D spill, Marker2D spawnM, string scenePath)
	{
		if (_enteringRoom)
			return;
		_enteringRoom = true;
		anim?.Play("opening");
		if (spill != null)
		{
			spill.Enabled = true;
			Tween twl = CreateTween();
			twl.TweenProperty(spill, "energy", 0.30f, 0.32);
		}
		await ToSignal(GetTree().CreateTimer(0.38), SceneTreeTimer.SignalName.Timeout);
		if (_arnav != null && spawnM != null)
		{
			_arnav.SetPhysicsProcess(false);
			_arnav.SetProcessUnhandledInput(false);
			_arnav.Velocity = Vector2.Zero;
			Tween tw = CreateTween();
			tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
			tw.TweenProperty(_arnav, "global_position", spawnM.GlobalPosition + new Vector2(0, 16), 0.24);
			_arnav.FacingDir = "down";
			_arnav.PlayWalk("down");
			await ToSignal(tw, Tween.SignalName.Finished);
		}
		RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
		rt?.TransitionTo(scenePath, "from_corridor", _arnav != null && _arnav.HoldingDossier);
	}
	private async Task PlayDoorReturn(AnimatedSprite2D door, float x)
{
	if (door == null || _arnav == null) return;

	_enteringRoom = true;
	_arnav.SetPhysicsProcess(false);
	_arnav.SetProcessUnhandledInput(false);

	door.Play("open");

	_arnav.GlobalPosition = new Vector2(x, 250);
	_arnav.FacingDir = "down";
	_arnav.PlayWalk("down");

	Tween tw = CreateTween();
	tw.TweenProperty(_arnav, "global_position",
		new Vector2(x, 290), 0.45);

	await ToSignal(tw, Tween.SignalName.Finished);

	_arnav.PlayCurrentIdle();
	door.Play("closing");

	await ToSignal(GetTree().CreateTimer(0.38),
		SceneTreeTimer.SignalName.Timeout);

	door.Play("closed");

	_arnav.SetPhysicsProcess(true);
	_arnav.SetProcessUnhandledInput(true);
	_enteringRoom = false;
}
	private async Task EnterNorthRoom(
	string doorPath, float x, string scenePath)
{
	if (_enteringRoom) return;

	var doorAnim = GetNodeOrNull<AnimatedSprite2D>(doorPath);

	RoomTransition rt =
		GetNodeOrNull<RoomTransition>("/root/RoomTransition");

	if (rt == null || rt.IsTransitioning)
		return;

	if (doorAnim == null)
	{
		GD.PushError("DoorR102Anim not found!");
		return;
	}

	_enteringRoom = true;

	// Open the gate
	doorAnim.Play("opening");

	await ToSignal(
		GetTree().CreateTimer(0.38),
		SceneTreeTimer.SignalName.Timeout
	);

	if (doorAnim.SpriteFrames.HasAnimation("open"))
		doorAnim.Play("open");

	// Arnav walks towards the gate
	if (_arnav != null)
	{
		_arnav.SetPhysicsProcess(false);
		_arnav.SetProcessUnhandledInput(false);
		_arnav.Velocity = Vector2.Zero;

		_arnav.FacingDir = "up";
		_arnav.PlayWalk("up");

		Tween tw = CreateTween();

		tw.SetTrans(Tween.TransitionType.Sine);
		tw.SetEase(Tween.EaseType.InOut);

		tw.TweenProperty(
			_arnav,
			"global_position",
			new Vector2(x, 250),
			0.35
		);

		await ToSignal(tw, Tween.SignalName.Finished);
	}

	// Enter Forensics Lab
	rt.TransitionTo(
		scenePath,
		"from_corridor",
		_arnav != null && _arnav.HoldingDossier
	);
}

	private async Task EnterDirectorOfficeSequence()
	{
		if (_enteringRoom)
			return;
		_enteringRoom = true;
		if (!DoorR104Open)
		{
			SetR104DoorOpen(true);
			await ToSignal(GetTree().CreateTimer(0.38), SceneTreeTimer.SignalName.Timeout);
		}
		if (_arnav != null && _spawnFromDirector != null)
		{
			Tween tw = CreateTween();
			tw.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
			tw.TweenProperty(_arnav, "global_position", _spawnFromDirector.GlobalPosition + new Vector2(0, -18), 0.24);
			_arnav.FacingDir = "up";
			_arnav.PlayWalk("up");
			await ToSignal(tw, Tween.SignalName.Finished);
		}
		RoomTransition rt = GetNodeOrNull<RoomTransition>("/root/RoomTransition");
		rt?.TransitionTo("res://scenes/director_office.tscn", "from_corridor", _arnav != null && _arnav.HoldingDossier);
	}

	public void SetR104DoorOpen(bool openState, bool instant = false)
	{
		DoorR104Open = openState;
		if (instant)
		{
			DoorR104State = openState ? DoorState.OPEN_IDLE : DoorState.CLOSED_IDLE;
			if (_doorR104Blocker != null)
				_doorR104Blocker.Disabled = openState;
			_doorAnim?.Play(openState ? "open" : "closed");
			if (_r104SpillLight != null)
			{
				_r104SpillLight.Enabled = openState;
				_r104SpillLight.Energy = openState ? 0.34f : 0.0f;
			}
			EmitSignal(SignalName.DoorR104StateChanged, openState ? "open" : "closed");
			return;
		}
		if (openState)
		{
			DoorR104State = DoorState.OPENING;
			_doorAnim?.Play("opening");
			TweenR104Light(true);
			EmitSignal(SignalName.DoorR104StateChanged, "opening");
		}
		else
		{
			DoorR104State = DoorState.CLOSING;
			if (_doorR104Blocker != null)
				_doorR104Blocker.Disabled = false;
			_doorAnim?.Play("closing");
			TweenR104Light(false);
			EmitSignal(SignalName.DoorR104StateChanged, "closing");
		}
	}

	private void OnDoorAnimationFinished()
	{
		if (_doorAnim == null)
			return;
		if (_doorAnim.Animation == "opening")
		{
			DoorR104State = DoorState.OPEN_IDLE;
			_doorAnim.Play("open");
			if (_doorR104Blocker != null)
				_doorR104Blocker.Disabled = true;
			EmitSignal(SignalName.DoorR104StateChanged, "open");
		}
		else if (_doorAnim.Animation == "closing")
		{
			DoorR104State = DoorState.CLOSED_IDLE;
			_doorAnim.Play("closed");
			if (_doorR104Blocker != null)
				_doorR104Blocker.Disabled = false;
			EmitSignal(SignalName.DoorR104StateChanged, "closed");
		}
	}

	private void TweenR104Light(bool turnOn)
	{
		if (_r104SpillLight == null)
			return;
		if (_doorLightTween != null && _doorLightTween.IsRunning())
			_doorLightTween.Kill();
		_doorLightTween = CreateTween();
		_doorLightTween.SetTrans(Tween.TransitionType.Cubic).SetEase(Tween.EaseType.Out);
		if (turnOn)
		{
			_r104SpillLight.Enabled = true;
			_doorLightTween.TweenProperty(_r104SpillLight, "energy", 0.34f, 0.34);
		}
		else
		{
			_doorLightTween.TweenProperty(_r104SpillLight, "energy", 0.0f, 0.28);
			_doorLightTween.TweenCallback(Callable.From(() =>
			{
				if (!DoorR104Open)
					_r104SpillLight.Enabled = false;
			}));
		}
	}

	private void PlayR104LockedRattle()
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
			twk.TweenProperty(_keypadLight, "energy", 0.55f, 0.06);
			twk.TweenProperty(_keypadLight, "energy", 0.22f, 0.14);
		}
	}

	private void PlaySubtlePulse()
	{
		if (_promptPill == null)
			return;
		Tween tw = CreateTween();
		tw.TweenProperty(_promptPill, "scale", new Vector2(1.03f, 1.03f), 0.06);
		tw.TweenProperty(_promptPill, "scale", Vector2.One, 0.08);
	}

	private void UpdateKeypadVisual()
	{
		if (_keypadLight != null)
		{
			_keypadLight.Color = DoorR104Locked
				? new Color(1.0f, 0.26f, 0.22f, 1.0f)
				: new Color(0.32f, 1.0f, 0.46f, 1.0f);
		}
	}
}
