using Godot;

public partial class RoomTransition : Node
{
    public string NextSpawnId { get; set; } = "";
    public bool CarryDossier { get; set; } = false;
    public bool HasCarriedDossier { get; set; } = false;
    public bool IsTransitioning { get; private set; } = false;

    private CanvasLayer _canvasLayer;
    private ColorRect _fadeRect;

    public override void _Ready()
    {
        _canvasLayer = new CanvasLayer
        {
            Layer = 100
        };
        AddChild(_canvasLayer);

        _fadeRect = new ColorRect
        {
            Color = new Color(0.03f, 0.03f, 0.04f, 1.0f),
            MouseFilter = Control.MouseFilterEnum.Ignore,
        };
        _fadeRect.SetAnchorsPreset(Control.LayoutPreset.FullRect);
        _fadeRect.Modulate = new Color(1.0f, 1.0f, 1.0f, 0.0f);
        _canvasLayer.AddChild(_fadeRect);
    }

    public string ConsumeSpawnId()
    {
        string outId = NextSpawnId;
        NextSpawnId = "";
        return outId;
    }

    public bool ConsumeCarriedDossier(bool defaultVal = false)
    {
        if (!HasCarriedDossier)
            return defaultVal;
        HasCarriedDossier = false;
        return CarryDossier;
    }

    public async void TransitionTo(string scenePath, string spawnId, bool holdingDossier = false, bool instant = false)
    {
        if (IsTransitioning)
            return;
        IsTransitioning = true;
        NextSpawnId = spawnId;
        CarryDossier = holdingDossier;
        HasCarriedDossier = true;

        bool skipFade = instant || DisplayServer.GetName() == "headless";
        if (!skipFade && _fadeRect != null)
        {
            Tween twOut = CreateTween();
            twOut.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.InOut);
            twOut.TweenProperty(_fadeRect, "modulate:a", 1.0f, 0.20);
            await ToSignal(twOut, Tween.SignalName.Finished);
        }

        Error err = GetTree().ChangeSceneToFile(scenePath);
        if (err != Error.Ok)
        {
            GD.PushError($"RoomTransition failed to change scene to {scenePath} (err={(int)err})");
            if (_fadeRect != null)
                _fadeRect.Modulate = new Color(_fadeRect.Modulate.R, _fadeRect.Modulate.G, _fadeRect.Modulate.B, 0.0f);
            IsTransitioning = false;
            return;
        }

        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);
        await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);

        if (!skipFade && _fadeRect != null)
        {
            Tween twIn = CreateTween();
            twIn.SetTrans(Tween.TransitionType.Sine).SetEase(Tween.EaseType.Out);
            twIn.TweenProperty(_fadeRect, "modulate:a", 0.0f, 0.22);
            await ToSignal(twIn, Tween.SignalName.Finished);
        }
        else if (_fadeRect != null)
        {
            _fadeRect.Modulate = new Color(_fadeRect.Modulate.R, _fadeRect.Modulate.G, _fadeRect.Modulate.B, 0.0f);
        }

        IsTransitioning = false;
    }
}
