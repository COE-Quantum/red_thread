using Godot;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace CibOffice.UI;

/// <summary>
/// Read-only view model loader reading from bundled project case data
/// (res://data/case_001) — zero validation rules, zero API wiring.
/// Only clues present in discovered_clue_ids (or collected in WorkstationState) are exposed.
/// </summary>
public sealed class CaseArchiveData
{
    public const string DefaultResourceDir = "res://data/case_001";

    public string SourceDirectory { get; private set; } = "";
    public CaseRecord CaseInfo { get; private set; } = new();
    public List<ClueEntry> Clues { get; private set; } = new();
    public List<TimelineEntry> Events { get; private set; } = new();
    public Dictionary<string, string> EntityNames { get; private set; } = new();

    public static CaseArchiveData LoadFromSuppliedData(
        IEnumerable<string> discoveredClueIds = null,
        WorkstationState fallbackState = null,
        string resourceDir = DefaultResourceDir)
    {
        var data = new CaseArchiveData();
        var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };

        string suppliedDir = string.IsNullOrWhiteSpace(resourceDir)
            ? DefaultResourceDir
            : resourceDir.TrimEnd('/');
        data.SourceDirectory = suppliedDir;

        var discoveredSet = ResolveDiscoveredClueIds(discoveredClueIds, fallbackState);

        string caseJson = ReadText($"{suppliedDir}/case.json");
        if (!string.IsNullOrEmpty(caseJson))
            data.CaseInfo = JsonSerializer.Deserialize<CaseRecord>(caseJson, options) ?? new CaseRecord();

        // Friendly display names for known case entities
        data.EntityNames["victim_001"] = "Dr. Rishabh Malhotra";
        data.EntityNames["player_detective"] = "Detective Aarav Mehra";
        data.EntityNames["entity_puppeteer"] = "The Puppeteer";
        data.EntityNames["entity_lavanya_mehra"] = "Lavanya Mehra";
        data.EntityNames["entity_tara_mehra"] = "Tara Mehra";
        data.EntityNames["entity_ira_sen"] = "Ira Sen";
        data.EntityNames["entity_meera"] = "Meera";
        data.EntityNames["entity_neel_bhasin"] = "Neel Bhasin";
        data.EntityNames["entity_sutra_trust"] = "Sutra Trust";
        data.EntityNames["entity_umbrella_man"] = "Umbrella Man";

        string suspectsJson = ReadText($"{suppliedDir}/suspects.json");
        if (!string.IsNullOrEmpty(suspectsJson))
        {
            var suspects = JsonSerializer.Deserialize<List<SuspectRecord>>(suspectsJson, options) ?? new();
            foreach (var s in suspects)
            {
                if (!string.IsNullOrEmpty(s.SuspectId) && !string.IsNullOrEmpty(s.Name))
                    data.EntityNames[s.SuspectId] = s.Name;
            }
        }

        string timelineJson = ReadText($"{suppliedDir}/timeline.json");
        if (!string.IsNullOrEmpty(timelineJson))
        {
            var rawEvents = JsonSerializer.Deserialize<List<TimelineRecord>>(timelineJson, options) ?? new();
            for (int i = 0; i < rawEvents.Count; i++)
            {
                var ev = rawEvents[i];
                string desc = ev.EventDescription ?? "";
                var (headline, bullets) = SplitEventSentences(desc);
                data.Events.Add(new TimelineEntry
                {
                    OrderIndex = i,
                    DisplayNumber = i + 1,
                    EventId = ev.TimelineEventId ?? $"event_{i + 1:000}",
                    Timestamp = ev.Timestamp ?? "",
                    DisplayTime = StripQualifier(ev.Timestamp ?? ""),
                    Qualifier = ExtractQualifier(ev.Timestamp ?? ""),
                    Era = ClassifyEra(ev.Timestamp ?? ""),
                    Headline = headline,
                    DetailBullets = bullets,
                    Description = desc,
                    InvolvedEntityIds = ev.InvolvedEntityIds ?? new(),
                    RelatedFactIds = ev.RelatedFactIds ?? new(),
                });
            }
        }

        string cluesJson = ReadText($"{suppliedDir}/clues.json");
        if (!string.IsNullOrEmpty(cluesJson))
        {
            var rawClues = JsonSerializer.Deserialize<List<ClueRecord>>(cluesJson, options) ?? new();
            for (int i = 0; i < rawClues.Count; i++)
            {
                var c = rawClues[i];
                string clueId = c.ClueId ?? $"clue_{i + 1:000}";
                if (!discoveredSet.Contains(clueId))
                    continue;

                var facts = new HashSet<string>(c.RelatedFactIds ?? new());
                var linkedEvents = data.Events
                    .Where(e => e.RelatedFactIds.Any(facts.Contains))
                    .OrderBy(e => e.OrderIndex)
                    .ToList();

                int chronoOrder = linkedEvents.Count > 0 ? linkedEvents[0].OrderIndex : (1000 + i);
                string chronoLabel = linkedEvents.Count > 0
                    ? linkedEvents[0].DisplayTime
                    : "Case File · Unplaced";

                var entry = new ClueEntry
                {
                    OriginalIndex = i,
                    ChronoOrder = chronoOrder,
                    ChronoLabel = chronoLabel,
                    ClueId = clueId,
                    Title = c.Title ?? "Untitled Evidence",
                    Description = c.Description ?? "",
                    ClueType = c.ClueType ?? "unknown",
                    CategoryLabel = FormatCategory(c.ClueType ?? "unknown"),
                    Source = c.Source ?? "Unknown source",
                    SourceEntityId = c.SourceEntityId,
                    Reliability = c.Reliability,
                    RelatedFactIds = c.RelatedFactIds ?? new(),
                    LinkedEventIds = linkedEvents.Select(e => e.EventId).ToList(),
                };
                data.Clues.Add(entry);

                foreach (var ev in linkedEvents)
                {
                    if (!ev.LinkedClueIds.Contains(entry.ClueId))
                        ev.LinkedClueIds.Add(entry.ClueId);
                }
            }
        }

        return data;
    }

    public string ResolveEntityName(string entityId)
    {
        if (string.IsNullOrEmpty(entityId))
            return "Unassigned";
        return EntityNames.TryGetValue(entityId, out string name) ? name : entityId;
    }

    private static HashSet<string> ResolveDiscoveredClueIds(
        IEnumerable<string> backendDiscoveredClueIds,
        WorkstationState fallbackState)
    {
        if (backendDiscoveredClueIds != null)
        {
            return new HashSet<string>(
                backendDiscoveredClueIds.Where(id => !string.IsNullOrWhiteSpace(id)),
                StringComparer.OrdinalIgnoreCase);
        }

        if (fallbackState != null)
        {
            return new HashSet<string>(
                fallbackState.Clues
                    .Where(c => c.Collected && !string.IsNullOrWhiteSpace(c.ClueId))
                    .Select(c => c.ClueId),
                StringComparer.OrdinalIgnoreCase);
        }

        return new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    }

    private static string ReadText(string resPath)
    {
        if (!FileAccess.FileExists(resPath))
        {
            GD.PushWarning($"CaseArchiveData: Missing bundled data file '{resPath}'");
            return "";
        }
        using var file = FileAccess.Open(resPath, FileAccess.ModeFlags.Read);
        if (file == null)
        {
            GD.PushWarning($"CaseArchiveData: Failed to open '{resPath}' ({FileAccess.GetOpenError()})");
            return "";
        }
        return file.GetAsText();
    }

    private static (string Headline, List<string> Bullets) SplitEventSentences(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
            return ("Investigation event", new List<string>());
        var parts = Regex.Split(text.Trim(), @"(?<=(?<!\bDr|\bMr|\bMs|\bMrs|\bSt)[.!?])\s+(?=[A-Z""])")
            .Select(p => p.Trim())
            .Where(p => p.Length > 0)
            .ToList();
        if (parts.Count == 0)
            return (text.Trim(), new List<string>());
        string headline = parts[0].TrimEnd('.');
        var bullets = parts.Skip(1).ToList();
        return (headline, bullets);
    }

    private static string ExtractQualifier(string ts)
    {
        int start = ts.IndexOf('[');
        int end = ts.IndexOf(']');
        if (start >= 0 && end > start)
            return ts.Substring(start + 1, end - start - 1).Trim().ToUpperInvariant();
        return "LOGGED";
    }

    private static string StripQualifier(string ts)
    {
        int idx = ts.IndexOf('[');
        return (idx >= 0 ? ts.Substring(0, idx) : ts).Trim();
    }

    private static string ClassifyEra(string ts)
    {
        string lower = ts.ToLowerInvariant();
        if (lower.Contains("before day 1") || lower.Contains("before rishabh"))
            return "Before Day 1";
        if (lower.Contains("day 2") || lower.Contains("day 3") || lower.Contains("day 4") || lower.Contains("day 5") || lower.Contains("to day 4"))
            return "Day 2–5";
        if (lower.Contains("day 1"))
            return "Day 1";
        return "Other";
    }

    public static string FormatCategory(string clueType) => clueType switch
    {
        "physical_evidence" => "Physical",
        "digital_evidence" => "Digital",
        "forensic_evidence" => "Forensic",
        "witness_statement" => "Witness",
        "document" => "Document",
        "financial_record" => "Financial",
        "circumstantial_evidence" => "Circumstantial",
        _ => "Evidence",
    };

    public sealed class CaseRecord
    {
        [JsonPropertyName("case_id")] public string CaseId { get; set; } = "case_001";
        [JsonPropertyName("title")] public string Title { get; set; } = "The Silent Witness";
        [JsonPropertyName("description")] public string Description { get; set; } = "";
    }

    private sealed class SuspectRecord
    {
        [JsonPropertyName("suspect_id")] public string SuspectId { get; set; } = "";
        [JsonPropertyName("name")] public string Name { get; set; } = "";
    }

    private sealed class ClueRecord
    {
        [JsonPropertyName("clue_id")] public string ClueId { get; set; } = "";
        [JsonPropertyName("title")] public string Title { get; set; } = "";
        [JsonPropertyName("description")] public string Description { get; set; } = "";
        [JsonPropertyName("clue_type")] public string ClueType { get; set; } = "";
        [JsonPropertyName("source")] public string Source { get; set; } = "";
        [JsonPropertyName("related_fact_ids")] public List<string> RelatedFactIds { get; set; } = new();
        [JsonPropertyName("source_entity_id")] public string SourceEntityId { get; set; }
        [JsonPropertyName("reliability")] public float Reliability { get; set; }
    }

    private sealed class TimelineRecord
    {
        [JsonPropertyName("timeline_event_id")] public string TimelineEventId { get; set; } = "";
        [JsonPropertyName("timestamp")] public string Timestamp { get; set; } = "";
        [JsonPropertyName("event_description")] public string EventDescription { get; set; } = "";
        [JsonPropertyName("involved_entity_ids")] public List<string> InvolvedEntityIds { get; set; } = new();
        [JsonPropertyName("related_fact_ids")] public List<string> RelatedFactIds { get; set; } = new();
    }
}

public sealed class ClueEntry
{
    public int OriginalIndex { get; set; }
    public int ChronoOrder { get; set; }
    public string ChronoLabel { get; set; } = "";
    public string ClueId { get; set; } = "";
    public string Title { get; set; } = "";
    public string Description { get; set; } = "";
    public string ClueType { get; set; } = "";
    public string CategoryLabel { get; set; } = "";
    public string Source { get; set; } = "";
    public string SourceEntityId { get; set; }
    public float Reliability { get; set; }
    public List<string> RelatedFactIds { get; set; } = new();
    public List<string> LinkedEventIds { get; set; } = new();
}

public sealed class TimelineEntry
{
    public int OrderIndex { get; set; }
    public int DisplayNumber { get; set; }
    public string EventId { get; set; } = "";
    public string Timestamp { get; set; } = "";
    public string DisplayTime { get; set; } = "";
    public string Qualifier { get; set; } = "";
    public string Era { get; set; } = "";
    public string Headline { get; set; } = "";
    public List<string> DetailBullets { get; set; } = new();
    public string Description { get; set; } = "";
    public List<string> InvolvedEntityIds { get; set; } = new();
    public List<string> RelatedFactIds { get; set; } = new();
    public List<string> LinkedClueIds { get; set; } = new();
}
