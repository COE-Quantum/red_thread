using Godot;

namespace CibOffice.UI;

/// <summary>
/// Subtle blueprint grid-paper background matching the slate-teal detective dossier theme.
/// </summary>
public partial class BlueprintGridBg : Control
{
    public Color BaseColor { get; set; } = new(0.085f, 0.138f, 0.148f, 0.985f);
    public Color GridColor { get; set; } = new(0.18f, 0.30f, 0.31f, 0.24f);
    public Color MajorGridColor { get; set; } = new(0.24f, 0.40f, 0.41f, 0.32f);
    public float Step { get; set; } = 28.0f;

    public BlueprintGridBg()
    {
        MouseFilter = MouseFilterEnum.Ignore;
        ClipContents = true;
    }

    public override void _Draw()
    {
        Vector2 s = Size;
        DrawRect(new Rect2(Vector2.Zero, s), BaseColor, true);

        int idx = 0;
        for (float x = 0; x <= s.X; x += Step, idx++)
        {
            DrawLine(new Vector2(x, 0), new Vector2(x, s.Y), (idx % 4 == 0) ? MajorGridColor : GridColor, 1.0f);
        }
        idx = 0;
        for (float y = 0; y <= s.Y; y += Step, idx++)
        {
            DrawLine(new Vector2(0, y), new Vector2(s.X, y), (idx % 4 == 0) ? MajorGridColor : GridColor, 1.0f);
        }
    }
}

/// <summary>
/// Crisp vector-drawn emblem card for evidence categories (zero missing unicode glyphs).
/// </summary>
public partial class EvidenceIconTile : Control
{
    public string ClueType { get; set; } = "physical_evidence";
    public Color Accent { get; set; } = new(0.82f, 0.72f, 0.48f);
    public bool Large { get; set; } = false;

    public EvidenceIconTile()
    {
        MouseFilter = MouseFilterEnum.Ignore;
    }

    public override void _Draw()
    {
        float w = Size.X;
        float h = Size.Y;
        Vector2 c = new(w * 0.5f, h * 0.5f);
        float r = Mathf.Min(w, h) * 0.5f;

        // Soft tinted recessed plate
        Color plate = new(Accent.R * 0.22f + 0.05f, Accent.G * 0.22f + 0.07f, Accent.B * 0.22f + 0.08f, 1.0f);
        DrawRect(new Rect2(Vector2.Zero, Size), plate, true);
        DrawRect(new Rect2(1, 1, w - 2, h - 2), new Color(Accent.R, Accent.G, Accent.B, 0.55f), false, Large ? 2.0f : 1.0f);

        // Subtle inner radial ring on large showcase tile
        if (Large)
        {
            DrawArc(c, r * 0.68f, 0, Mathf.Tau, 40, new Color(Accent.R, Accent.G, Accent.B, 0.16f), 1.5f, true);
            DrawArc(c, r * 0.54f, 0, Mathf.Tau, 32, new Color(Accent.R, Accent.G, Accent.B, 0.10f), 1.0f, true);
        }

        Color ink = Accent.Lightened(0.28f);
        float lw = Large ? 2.4f : 1.7f;
        float s = r * (Large ? 0.46f : 0.54f);

        switch (ClueType)
        {
            case "physical_evidence":
                // Evidence tag / sealed cube
                DrawRect(new Rect2(c.X - s * 0.85f, c.Y - s * 0.60f, s * 1.70f, s * 1.30f), new Color(ink.R, ink.G, ink.B, 0.16f), true);
                DrawRect(new Rect2(c.X - s * 0.85f, c.Y - s * 0.60f, s * 1.70f, s * 1.30f), ink, false, lw);
                DrawLine(new Vector2(c.X - s * 0.85f, c.Y - s * 0.18f), new Vector2(c.X + s * 0.85f, c.Y - s * 0.18f), ink, lw * 0.85f);
                DrawCircle(new Vector2(c.X, c.Y + s * 0.25f), s * 0.22f, ink);
                break;

            case "forensic_evidence":
                // Magnifying lens + print rings
                DrawArc(c + new Vector2(-s * 0.12f, -s * 0.12f), s * 0.56f, 0, Mathf.Tau, 24, ink, lw, true);
                DrawArc(c + new Vector2(-s * 0.12f, -s * 0.12f), s * 0.30f, -0.4f, 2.8f, 16, new Color(ink.R, ink.G, ink.B, 0.72f), lw * 0.75f, true);
                DrawLine(c + new Vector2(s * 0.28f, s * 0.28f), c + new Vector2(s * 0.78f, s * 0.78f), ink, lw * 1.35f, true);
                break;

            case "digital_evidence":
                // Monitor frame + audio/signal waveform
                DrawRect(new Rect2(c.X - s * 0.88f, c.Y - s * 0.62f, s * 1.76f, s * 1.12f), new Color(ink.R, ink.G, ink.B, 0.12f), true);
                DrawRect(new Rect2(c.X - s * 0.88f, c.Y - s * 0.62f, s * 1.76f, s * 1.12f), ink, false, lw);
                Vector2[] wave = {
                    new(c.X - s * 0.64f, c.Y - s * 0.05f),
                    new(c.X - s * 0.34f, c.Y - s * 0.05f),
                    new(c.X - s * 0.16f, c.Y - s * 0.42f),
                    new(c.X + s * 0.08f, c.Y + s * 0.28f),
                    new(c.X + s * 0.28f, c.Y - s * 0.22f),
                    new(c.X + s * 0.46f, c.Y - s * 0.05f),
                    new(c.X + s * 0.64f, c.Y - s * 0.05f),
                };
                for (int i = 0; i < wave.Length - 1; i++)
                    DrawLine(wave[i], wave[i + 1], ink, lw * 0.9f, true);
                DrawLine(new Vector2(c.X - s * 0.36f, c.Y + s * 0.72f), new Vector2(c.X + s * 0.36f, c.Y + s * 0.72f), ink, lw, true);
                break;

            case "document":
                // Dossier page + ruled lines + wax seal dot
                DrawRect(new Rect2(c.X - s * 0.68f, c.Y - s * 0.82f, s * 1.36f, s * 1.64f), new Color(ink.R, ink.G, ink.B, 0.12f), true);
                DrawRect(new Rect2(c.X - s * 0.68f, c.Y - s * 0.82f, s * 1.36f, s * 1.64f), ink, false, lw);
                DrawLine(new Vector2(c.X - s * 0.40f, c.Y - s * 0.38f), new Vector2(c.X + s * 0.40f, c.Y - s * 0.38f), ink, lw * 0.75f);
                DrawLine(new Vector2(c.X - s * 0.40f, c.Y - s * 0.04f), new Vector2(c.X + s * 0.40f, c.Y - s * 0.04f), ink, lw * 0.75f);
                DrawLine(new Vector2(c.X - s * 0.40f, c.Y + s * 0.30f), new Vector2(c.X + s * 0.12f, c.Y + s * 0.30f), ink, lw * 0.75f);
                DrawCircle(new Vector2(c.X + s * 0.32f, c.Y + s * 0.46f), s * 0.18f, new Color(0.86f, 0.36f, 0.30f, 0.95f));
                break;

            case "witness_statement":
                // Person silhouette + speech quote dot
                DrawCircle(new Vector2(c.X, c.Y - s * 0.30f), s * 0.32f, ink);
                DrawArc(new Vector2(c.X, c.Y + s * 0.64f), s * 0.62f, Mathf.Pi, Mathf.Tau, 24, ink, lw * 1.15f, true);
                break;

            case "financial_record":
                // Ascending ledger bars
                float bx = c.X - s * 0.66f;
                DrawRect(new Rect2(bx, c.Y + s * 0.10f, s * 0.32f, s * 0.64f), new Color(ink.R, ink.G, ink.B, 0.75f), true);
                DrawRect(new Rect2(bx + s * 0.50f, c.Y - s * 0.24f, s * 0.32f, s * 0.98f), new Color(ink.R, ink.G, ink.B, 0.88f), true);
                DrawRect(new Rect2(bx + s * 1.00f, c.Y - s * 0.62f, s * 0.32f, s * 1.36f), ink, true);
                DrawLine(new Vector2(c.X - s * 0.82f, c.Y + s * 0.76f), new Vector2(c.X + s * 0.82f, c.Y + s * 0.76f), ink, lw);
                break;

            default:
                // Circumstantial / pushpin + red-thread link
                DrawCircle(new Vector2(c.X - s * 0.40f, c.Y - s * 0.36f), s * 0.24f, ink);
                DrawCircle(new Vector2(c.X + s * 0.44f, c.Y + s * 0.34f), s * 0.24f, ink);
                DrawLine(new Vector2(c.X - s * 0.26f, c.Y - s * 0.20f), new Vector2(c.X + s * 0.30f, c.Y + s * 0.18f), new Color(0.88f, 0.34f, 0.30f, 0.95f), lw * 1.2f, true);
                break;
        }
    }
}
