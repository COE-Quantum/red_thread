using Godot;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Serialization;

/// <summary>
/// Shared CIB investigation data store and workstation UI/navigation state autoload (RT-023-08 & RT-023-12).
/// Mocked from backend/case_data/case_001/*.json and aligned to backend/api/schemas/responses.py
/// so Chavi (RT-023-10), Anand (RT-023-09), and future HTTP API wiring can consume a single source.
/// </summary>
public partial class WorkstationState : Node
{
    [Signal]
    public delegate void DataChangedEventHandler();

    [Signal]
    public delegate void StatePersistedEventHandler();

    public sealed class CaseInfo
    {
        public string CaseId { get; set; } = "";
        public string BackendCaseId { get; set; } = "";
        public string Title { get; set; } = "";
        public string Subtitle { get; set; } = "";
        public string Status { get; set; } = "ACTIVE";
        public int StageIndex { get; set; } = 3;
        public int TotalStages { get; set; } = 5;
        public string StageTitle { get; set; } = "";
        public string StageDescription { get; set; } = "";
        public string Victim { get; set; } = "";
        public string CrimeScene { get; set; } = "";
        public string LeadInvestigator { get; set; } = "";
        public string TimeWindow { get; set; } = "";
        public string Description { get; set; } = "";
    }

    public sealed class SuspectEntry
    {
        public string SuspectId { get; set; } = "";
        public string Name { get; set; } = "";
        public int Age { get; set; }
        public string Occupation { get; set; } = "";
        public string RelationshipToVictim { get; set; } = "";
        public string PublicDescription { get; set; } = "";
        public bool Interviewed { get; set; }
        public string PortraitPath { get; set; } = "";
    }

    public sealed class ClueEntry
    {
        public string ClueId { get; set; } = "";
        public string Title { get; set; } = "";
        public string ClueType { get; set; } = "";
        public string Source { get; set; } = "";
        public string Description { get; set; } = "";
        public string DiscoveredAt { get; set; } = "";
        public bool Collected { get; set; }
    }

    public sealed class LeadEntry
    {
        public string LeadId { get; set; } = "";
        public string Title { get; set; } = "";
        public string Priority { get; set; } = "MEDIUM";
        public string Status { get; set; } = "PENDING";
        public string PreviousStatus { get; set; } = "PENDING";
        public string Category { get; set; } = "";
        public string Detail { get; set; } = "";
        public string RelatedTarget { get; set; } = "";
        public bool Completed { get; set; }
    }

    public sealed class TimelineEventEntry
    {
        public string EventId { get; set; } = "";
        public string TimeText { get; set; } = "";
        public string Certainty { get; set; } = "UNDETERMINED";
        public string Description { get; set; } = "";
        public string InvolvedLabels { get; set; } = "";
    }

    public sealed class LocationEntry
    {
        public string LocationId { get; set; } = "";
        public string RoomCode { get; set; } = "";
        public string Name { get; set; } = "";
        public string Category { get; set; } = "";
        public bool Unlocked { get; set; }
        public bool IsCurrent { get; set; }
        public string Description { get; set; } = "";
        public string UnlockRequirement { get; set; } = "";
        public string ScenePath { get; set; } = "";
    }

    // Active Case Data
    public CaseInfo ActiveCase { get; private set; } = new();
    public List<SuspectEntry> Suspects { get; } = new();
    public List<ClueEntry> Clues { get; } = new();
    public List<LeadEntry> Leads { get; } = new();
    public List<TimelineEventEntry> TimelineEvents { get; } = new();
    public List<LocationEntry> Locations { get; } = new();

    // UI & Navigation State Persistence (RT-023-12)
    public int ActiveTabIndex { get; set; } = 0;
    public int EvidenceSubTab { get; set; } = 0; // 0 = Archive, 1 = Timeline
    public string SelectedSuspectId { get; set; } = "suspect_001";
    public string SelectedClueId { get; set; } = "clue_001";
    public string SelectedLeadId { get; set; } = "lead_01";
    public string SelectedLocationId { get; set; } = "loc_interrogation";
    public bool WorkstationMinimized { get; set; } = false;
    public bool CibAppOpen { get; set; } = false;
    public bool CibAppMinimized { get; set; } = false;
    public bool RecycleBinOpen { get; set; } = false;
    public string LastRoomScenePath { get; set; } = "res://scenes/detective_department.tscn";
    public string LastSpawnId { get; set; } = "from_corridor";

    private readonly Dictionary<string, bool> _roomFlags = new();

    public const string DefaultLeadSavePath = "user://leads_state.json";

    private sealed class LeadSaveEntry
    {
        [JsonPropertyName("lead_id")] public string LeadId { get; set; } = "";
        [JsonPropertyName("status")] public string Status { get; set; } = "";
        [JsonPropertyName("previous_status")] public string PreviousStatus { get; set; }
        [JsonPropertyName("completed")] public bool Completed { get; set; }
    }

    public override void _Ready()
    {
        SeedMockCase001();
        LoadLeadStates();
    }

    public void SeedMockCase001()
    {
        ActiveCase = new CaseInfo
        {
            CaseId = "CIB-001",
            BackendCaseId = "case_001",
            Title = "The Silent Witness",
            Subtitle = "Blackwood Residency Homicide  ·  The Puppeteer File",
            Status = "ACTIVE",
            StageIndex = 3,
            TotalStages = 9,
            StageTitle = "Three Suspects",
            StageDescription = "Anaya, Kabir and Nisha have each given an account of Monday night. Evidence that tests those accounts can now be collected.",
            Victim = "Dr. Rishabh Malhotra (Clinical Psychologist)",
            CrimeScene = "Blackwood Residency, 17th Floor Study",
            LeadInvestigator = "Det. Aarav Mehra",
            TimeWindow = "72 Hours (Card 03)",
            Description = "Dr. Rishabh Malhotra, a clinical psychologist, is found dead in his 17th-floor apartment at Blackwood Residency. He sits upright in his study facing an empty chair, a half-finished chess game between them, and a numbered card in a handwriting Detective Aarav Mehra knows all too well. At seven in the morning a challenge reaches Aarav's phone. Rishabh is only the invitation. Now it begins: three people, three days, three mistakes. Aarav has 72 hours to find out who sat in that chair, and why a man he barely knew held a secret about the night Aarav's family was destroyed."
        };

        Suspects.Clear();
        Suspects.AddRange(new[]
        {
            new SuspectEntry
            {
                SuspectId = "suspect_001",
                Name = "Anaya Kapoor",
                Age = 29,
                Occupation = "Musician",
                RelationshipToVictim = "An acquaintance of Rishabh Malhotra who says she last met him two weeks ago.",
                PublicDescription = "A composed young woman who moves through unfamiliar rooms with confidence and listens closely to everyone in them. She says she can recognise people by their footsteps.",
                Interviewed = true,
                PortraitPath = "res://assets/ui/workstation/suspect_anaya.png"
            },
            new SuspectEntry
            {
                SuspectId = "suspect_002",
                Name = "Kabir Malhotra",
                Age = 36,
                Occupation = "Entrepreneur",
                RelationshipToVictim = "Younger brother of Rishabh Malhotra.",
                PublicDescription = "A sharply dressed, restless businessman who is quick to bristle when the conversation turns to money or family. He says he was at a client dinner at the Meridian on Monday night.",
                Interviewed = true,
                PortraitPath = "res://assets/ui/workstation/suspect_kabir.png"
            },
            new SuspectEntry
            {
                SuspectId = "suspect_003",
                Name = "Dr. Nisha Verma",
                Age = 34,
                Occupation = "Psychiatrist",
                RelationshipToVictim = "Professional associate and research colleague of Rishabh Malhotra.",
                PublicDescription = "A poised, precise professional who watches people as carefully as she speaks to them. She says Rishabh was afraid of someone when she saw him on Monday evening.",
                Interviewed = false,
                PortraitPath = "res://assets/ui/workstation/suspect_nisha.png"
            }
        });

        Clues.Clear();
        Clues.AddRange(new[]
        {
            // 13 Collected Clues (Stages 1–2: clue_001 .. clue_013)
            new ClueEntry { ClueId = "clue_001", Title = "The White Pawn", ClueType = "physical_evidence", Source = "The victim's right hand", DiscoveredAt = "Day 1 · Study", Collected = true, Description = "A white pawn is closed in Rishabh's right fist. On the board it had been one move from promotion: the smallest piece, about to become something else. He took hold of it at the very end, as if it were a message." },
            new ClueEntry { ClueId = "clue_002", Title = "The Missing King", ClueType = "physical_evidence", Source = "The chessboard in the study", DiscoveredAt = "Day 1 · Study", Collected = true, Description = "There is no black king on the chessboard, under the furniture or anywhere else in the apartment. The dust in the box shows that it was gone before Monday's game began, so the killer did not take it." },
            new ClueEntry { ClueId = "clue_003", Title = "Two Cups", ClueType = "physical_evidence", Source = "The table in the study", DiscoveredAt = "Day 1 · Study", Collected = true, Description = "Two coffee cups stand on the table. The one beside Rishabh carries his fingerprints and is nearly empty. The one in front of the empty chair is full, and has been wiped clean from rim to handle. Rishabh made coffee for somebody he was ready to sit down with." },
            new ClueEntry { ClueId = "clue_004", Title = "Card 03", ClueType = "document", Source = "Propped against the chessboard", DiscoveredAt = "Day 1 · Study", Collected = true, Description = "A white card marked 03, addressed to Aarav: \"Let's see if you understand what happened yesterday.\" The handwriting is the Puppeteer's." },
            new ClueEntry { ClueId = "clue_005", Title = "The Challenge", ClueType = "document", Source = "Aarav's phone", DiscoveredAt = "Day 2 · 07:00", Collected = true, Description = "A photograph of a handwritten page, sent to Aarav's phone at 7:00 AM on Tuesday: \"He is only the invitation. Now we begin. Three people. Three days. Three mistakes you made.\" The three days end on Friday at 7:00 AM." },
            new ClueEntry { ClueId = "clue_006", Title = "Medical Examiner's Report", ClueType = "forensic_evidence", Source = "Medical examiner", DiscoveredAt = "Day 2 · Forensics", Collected = true, Description = "Rishabh was killed by a restricted sedative dissolved in his coffee. It is given in hospitals and is not sold to the public. He died between 9:00 PM and 10:30 PM on Monday." },
            new ClueEntry { ClueId = "clue_007", Title = "The Stopped Watch", ClueType = "physical_evidence", Source = "The victim's left wrist", DiscoveredAt = "Day 2 · Forensics", Collected = true, Description = "The glass of Rishabh's wristwatch is smashed and its hands show 9:17, as if it had stopped in a struggle. But the crown has been pulled out, and that is how you set a watch. Somebody chose 9:17." },
            new ClueEntry { ClueId = "clue_008", Title = "Lift Footage", ClueType = "digital_evidence", Source = "Blackwood Residency security", DiscoveredAt = "Day 2 · Security", Collected = true, Description = "The 17th-floor lift lobby on Monday. Nisha arrives at 8:05 PM and leaves at 8:50 PM. Kabir arrives at 8:55 PM and leaves at 9:15 PM. At 9:22 PM a man in a dark coat goes up under an open umbrella tilted at the camera, on a night when it has not rained for nine days. He leaves at 10:24 PM. He used a copy of a family key card." },
            new ClueEntry { ClueId = "clue_009", Title = "Seventeen Seconds", ClueType = "digital_evidence", Source = "Recovered from Rishabh's phone", DiscoveredAt = "Day 2 · Lab", Collected = true, Description = "Somebody wiped Rishabh's phone. The laboratory has recovered seventeen seconds of sound, with no time on it. A man pleads: \"...walk in yourself. I'd come with you.\" Another answers, almost fondly: \"Finish your game.\" Then something gives three clear, tiny chimes." },
            new ClueEntry { ClueId = "clue_010", Title = "Project Echo Log", ClueType = "digital_evidence", Source = "Rishabh's computer", DiscoveredAt = "Day 2 · Digital", Collected = true, Description = "A folder called Project Echo was opened, copied and then erased from Rishabh's computer at 6:40 PM on Monday, under his own password. The copy has not been found." },
            new ClueEntry { ClueId = "clue_011", Title = "The Burned Photograph", ClueType = "document", Source = "Taped under a drawer of Rishabh's desk", DiscoveredAt = "Day 2 · Study", Collected = true, Description = "Four people stand together seven years ago: Rishabh, Nisha, Anaya, and a man whose face has been burned out of the picture. His hand rests on Anaya's shoulder, and a watch chain crosses his waistcoat." },
            new ClueEntry { ClueId = "clue_012", Title = "The Unsent Message", ClueType = "digital_evidence", Source = "A draft recovered from Rishabh's phone", DiscoveredAt = "Day 2 · Phone", Collected = true, Description = "A message to Aarav that Rishabh typed and never sent: \"I know what happened to Tara. He wasn't alone that night.\"" },
            new ClueEntry { ClueId = "clue_013", Title = "The Red Thread", ClueType = "forensic_evidence", Source = "Under the victim's fingernail", DiscoveredAt = "Day 2 · Forensics", Collected = true, Description = "A strand of red waxed cord was caught under Rishabh's fingernail. He took hold of something, or of someone's wrist, and it left this behind." },

            // 6 Available / Pending Stage 3 Clues (clue_014 .. clue_019)
            new ClueEntry { ClueId = "clue_014", Title = "Kabir's Fingerprints", ClueType = "forensic_evidence", Source = "The chess pieces", DiscoveredAt = "Pending Lab Release", Collected = false, Description = "Kabir's fingerprints are on nine of the chess pieces, and they are fresh. He was in the apartment from 8:55 PM to 9:15 PM on Monday and played the opening of the game that was left on the board." },
            new ClueEntry { ClueId = "clue_015", Title = "The Sutra Trust Payment", ClueType = "financial_record", Source = "Kabir's bank records", DiscoveredAt = "Pending Subpoena", Collected = false, Description = "Six weeks ago Kabir moved a large sum to a body called the Sutra Trust. It has no office and no named owner, and he has never mentioned it." },
            new ClueEntry { ClueId = "clue_016", Title = "The Meridian Footage", ClueType = "digital_evidence", Source = "The Meridian's entrance camera", DiscoveredAt = "Pending CCTV Pull", Collected = false, Description = "The camera at the Meridian shows Kabir walking in at 9:41 PM on Monday, not at eight as he said. He is still at his table at midnight." },
            new ClueEntry { ClueId = "clue_017", Title = "The Open Line", ClueType = "digital_evidence", Source = "Telephone company records", DiscoveredAt = "Pending Call Records", Collected = false, Description = "Rishabh's phone called Anaya's at 9:38 PM on Monday, and the line stayed open until 9:46 PM. Whoever wiped the phone could not wipe the telephone company's record. This is how she heard the argument. Somebody ended that call, and her name would have been on the screen." },
            new ClueEntry { ClueId = "clue_018", Title = "What Nisha Said", ClueType = "witness_statement", Source = "Interview with Dr. Nisha Verma", DiscoveredAt = "Pending Interview", Collected = false, Description = "When Aarav mentioned his wife, Nisha answered: \"It was cruel, the thread on her wrist.\" A red cord was tied to Lavanya's wrist, and the police never released that detail." },
            new ClueEntry { ClueId = "clue_019", Title = "The Missing Vials", ClueType = "forensic_evidence", Source = "Hospital pharmacy audit", DiscoveredAt = "Pending Hospital Audit", Collected = false, Description = "Three vials of the same sedative, from the same batch as the poison, vanished six weeks ago from the hospital where Nisha works. About forty members of staff can open that cabinet." }
        });

        Leads.Clear();
        Leads.AddRange(new[]
        {
            // 5 Pending / Active Leads
            new LeadEntry { LeadId = "lead_01", Title = "Verify Kabir's fingerprints on the chessboard", Priority = "HIGH", Status = "IN PROGRESS", Category = "Forensics", RelatedTarget = "Kabir Malhotra · R-102", Completed = false, Detail = "Cross-check latent prints pulled from the chess pieces (clue_014) against Kabir Malhotra's recorded visit from 8:55 PM to 9:15 PM and his conflicting dinner alibi." },
            new LeadEntry { LeadId = "lead_02", Title = "Trace the missing Project Echo research file", Priority = "HIGH", Status = "PENDING", Category = "Digital", RelatedTarget = "clue_010 · Study PC", Completed = false, Detail = "Project Echo Log (clue_010) shows the folder was opened, copied, and erased at 6:40 PM on Monday under Rishabh's password. Determine where the copy went." },
            new LeadEntry { LeadId = "lead_03", Title = "Identify the burned-out man in the 7-year-old photo", Priority = "MEDIUM", Status = "PENDING", Category = "Archive", RelatedTarget = "clue_011 · Evidence Vault", Completed = false, Detail = "The Burned Photograph (clue_011) shows Rishabh, Nisha, Anaya, and a fourth man whose face has been burned out. Request archival records to confirm his identity." },
            new LeadEntry { LeadId = "lead_04", Title = "Question Anaya on the open line at 9:38 PM", Priority = "HIGH", Status = "PENDING", Category = "Interrogation", RelatedTarget = "Anaya Kapoor · R-106", Completed = false, Detail = "Anaya says she heard an argument involving footsteps she knew. Cross-check her account against telephone records (clue_017) in Interrogation Room R-106." },
            new LeadEntry { LeadId = "lead_05", Title = "Check missing hospital sedative vials and Nisha's account", Priority = "HIGH", Status = "PENDING", Category = "Interrogation", RelatedTarget = "Dr. Nisha Verma · R-106", Completed = false, Detail = "Follow up on the missing hospital vials (clue_019), the red thread under Rishabh's fingernail (clue_013), and what Nisha revealed during interview (clue_018)." },

            // 4 Completed Objectives
            new LeadEntry { LeadId = "obj_01", Title = "Examine the white pawn, missing king, and two cups", Priority = "HIGH", Status = "COMPLETED", Category = "Crime Scene", RelatedTarget = "clue_001–003 · Apt 17B", Completed = true, Detail = "Catalogued the white pawn (clue_001), missing black king (clue_002), and the two coffee cups on the study table (clue_003)." },
            new LeadEntry { LeadId = "obj_02", Title = "Log Card 03 and The Challenge from The Puppeteer", Priority = "HIGH", Status = "COMPLETED", Category = "Evidence", RelatedTarget = "clue_004–005 · Study Desk", Completed = true, Detail = "Logged Card 03 (clue_004) propped against the chessboard and the 7:00 AM challenge photograph (clue_005) sent to Aarav's phone." },
            new LeadEntry { LeadId = "obj_03", Title = "Pull Blackwood Residency lift lobby footage", Priority = "MEDIUM", Status = "COMPLETED", Category = "Digital", RelatedTarget = "clue_008 · Security Feed", Completed = true, Detail = "Recovered lift footage (clue_008) showing Nisha, Kabir, and an umbrella-carrying man entering the 17th floor on Monday night." },
            new LeadEntry { LeadId = "obj_04", Title = "Obtain Medical Examiner's report", Priority = "MEDIUM", Status = "COMPLETED", Category = "Forensics", RelatedTarget = "clue_006 · R-102", Completed = true, Detail = "Medical Examiner's Report (clue_006) confirmed a restricted hospital sedative dissolved in coffee with death between 9:00 PM and 10:30 PM on Monday." }
        });

        TimelineEvents.Clear();
        TimelineEvents.AddRange(new[]
        {
            new TimelineEventEntry { EventId = "event_001", TimeText = "Approx. 10 yrs before Day 1", Certainty = "APPROXIMATE", Description = "Anaya Kapoor loses her sight in an accident.", InvolvedLabels = "Anaya Kapoor" },
            new TimelineEventEntry { EventId = "event_002", TimeText = "Approx. 7 yrs before Day 1", Certainty = "APPROXIMATE", Description = "Project Echo runs. Rishabh, Nisha, Anaya and Neel Bhasin are photographed together, and Aarav takes part as Subject Nine.", InvolvedLabels = "Rishabh, Nisha, Anaya, Neel Bhasin" },
            new TimelineEventEntry { EventId = "event_003", TimeText = "Approx. 5 yrs before Day 1", Certainty = "APPROXIMATE", Description = "A volunteer has died and Project Echo is shut down. Neel Bhasin is presumed dead in a laboratory fire.", InvolvedLabels = "Neel Bhasin" },
            new TimelineEventEntry { EventId = "event_005", TimeText = "Approx. 18 mos & 3 days prior", Certainty = "APPROXIMATE", Description = "Aarav predicts the Puppeteer's next move on live television.", InvolvedLabels = "Det. Aarav Mehra, The Puppeteer" },
            new TimelineEventEntry { EventId = "event_006", TimeText = "Approx. 18 mos before Day 1", Certainty = "APPROXIMATE", Description = "Lavanya Mehra is murdered at home. The Puppeteer is never caught.", InvolvedLabels = "Lavanya Mehra, The Puppeteer" },
            new TimelineEventEntry { EventId = "event_011", TimeText = "Day 1 (Mon) · 6:40 PM", Certainty = "APPROXIMATE", Description = "Rishabh copies the Project Echo files and erases them from his computer.", InvolvedLabels = "Dr. Rishabh Malhotra" },
            new TimelineEventEntry { EventId = "event_013", TimeText = "Day 1 (Mon) · 8:55–9:15 PM", Certainty = "APPROXIMATE", Description = "Kabir visits Rishabh to warn him, and they play six moves of chess.", InvolvedLabels = "Kabir Malhotra, Dr. Rishabh Malhotra" },
            new TimelineEventEntry { EventId = "event_015", TimeText = "Day 1 (Mon) · 9:22 PM", Certainty = "APPROXIMATE", Description = "A man goes up to Rishabh's apartment under an open umbrella.", InvolvedLabels = "Umbrella Man" },
            new TimelineEventEntry { EventId = "event_016", TimeText = "Day 1 (Mon) · 9:38–9:46 PM", Certainty = "APPROXIMATE", Description = "Rishabh leaves his telephone line open to Anaya. At 9:45 PM the visitor's watch chimes three times.", InvolvedLabels = "Dr. Rishabh Malhotra, Anaya Kapoor" },
            new TimelineEventEntry { EventId = "event_017", TimeText = "Day 1 (Mon) · 9:00–10:30 PM", Certainty = "ESTIMATED", Description = "Rishabh dies of a sedative dissolved in his coffee.", InvolvedLabels = "Dr. Rishabh Malhotra" },
            new TimelineEventEntry { EventId = "event_018", TimeText = "Day 1 (Mon) · 10:24 PM", Certainty = "APPROXIMATE", Description = "The man with the umbrella leaves.", InvolvedLabels = "Umbrella Man" },
            new TimelineEventEntry { EventId = "event_020", TimeText = "Day 2 (Tue) · 7:00 AM", Certainty = "APPROXIMATE", Description = "Rishabh's body is found, and the challenge reaches Aarav's phone. The three days begin.", InvolvedLabels = "Dr. Rishabh Malhotra, Det. Aarav Mehra" }
        });

        Locations.Clear();
        Locations.AddRange(new[]
        {
            new LocationEntry { LocationId = "loc_detectives", RoomCode = "R-103", Name = "Detective Department", Category = "CIB HQ · Active", Unlocked = true, IsCurrent = true, Description = "Main detective bullpen and Chief's workstation terminal. Central hub for reviewing case data, leads, and cross-checking bureau records.", UnlockRequirement = "Cleared — Active assignment", ScenePath = "res://scenes/detective_department.tscn" },
            new LocationEntry { LocationId = "loc_director", RoomCode = "R-104", Name = "Director's Office", Category = "CIB HQ · Command", Unlocked = true, IsCurrent = false, Description = "Executive office overseeing the Puppeteer investigation, fitness review memos, and secured bureau correspondence.", UnlockRequirement = "Cleared — Senior clearance", ScenePath = "res://scenes/director_office.tscn" },
            new LocationEntry { LocationId = "loc_forensics", RoomCode = "R-102", Name = "Forensics Laboratory", Category = "CIB HQ · Science", Unlocked = true, IsCurrent = false, Description = "Toxicology, fingerprint analysis, and physical trace examination lab handling coffee cup residue, red thread fiber, and chessboard prints.", UnlockRequirement = "Cleared — Lab access granted", ScenePath = "res://scenes/forensics_lab.tscn" },
            new LocationEntry { LocationId = "loc_interrogation", RoomCode = "R-106", Name = "Interrogation Room", Category = "CIB HQ · Detention", Unlocked = true, IsCurrent = false, Description = "Monitored questioning suite connected to Observation Room R-107 via one-way glass. Primary location for suspect interviews.", UnlockRequirement = "Cleared — Suspect questioning authorized", ScenePath = "res://scenes/interrogation_room.tscn" },
            new LocationEntry { LocationId = "loc_evidence", RoomCode = "R-101", Name = "Evidence Archive Vault", Category = "CIB HQ · Restricted", Unlocked = true, IsCurrent = false, Description = "Secure storage room for sealed case boxes, physical artifacts, and historical archive files from prior Puppeteer incidents.", UnlockRequirement = "Cleared — Evidence access granted", ScenePath = "res://scenes/evidence_room.tscn" },
            new LocationEntry { LocationId = "loc_briefing", RoomCode = "R-105", Name = "Briefing Room", Category = "CIB HQ · Restricted", Unlocked = true, IsCurrent = false, Description = "Command briefing suite for multi-department reviews, press statements, and final accusation sign-off.", UnlockRequirement = "Cleared — Briefing access granted", ScenePath = "res://scenes/briefing_room.tscn" },
            new LocationEntry { LocationId = "loc_crime_scene", RoomCode = "EXT-01", Name = "Blackwood Residency (Apt 17B)", Category = "Field Location", Unlocked = false, IsCurrent = false, Description = "17th-floor study of Dr. Rishabh Malhotra. Sealed under municipal warrant pending Stage 4 follow-up reconstruction.", UnlockRequirement = "Locked — Complete Stage 3 Suspect Evidence review", ScenePath = "" }
        });
    }

    public int GetCollectedClueCount() => Clues.Count(c => c.Collected);
    public int GetAvailableClueCount() => Clues.Count(c => !c.Collected);
    public int GetPendingLeadCount() => Leads.Count(l => !l.Completed);
    public int GetCompletedLeadCount() => Leads.Count(l => l.Completed);
    public int GetUnlockedLocationCount() => Locations.Count(l => l.Unlocked);
    public int GetLockedLocationCount() => Locations.Count(l => !l.Unlocked);
    public int GetInterviewedSuspectCount() => Suspects.Count(s => s.Interviewed);

    public int GetProgressPercent()
    {
        // With 12/17 clues, 4/9 leads, 2/3 interviewed, base stage 3 -> 62% initially.
        int totalClues = Math.Max(1, Clues.Count);
        int totalLeads = Math.Max(1, Leads.Count);
        int totalSuspects = Math.Max(1, Suspects.Count);
        double clueRatio = (double)GetCollectedClueCount() / totalClues;
        double leadRatio = (double)GetCompletedLeadCount() / totalLeads;
        double interviewRatio = (double)GetInterviewedSuspectCount() / totalSuspects;
        double score = clueRatio * 0.42 + leadRatio * 0.44 + interviewRatio * 0.14;
        return Mathf.Clamp(Mathf.RoundToInt((float)(score * 100.0)), 0, 100);
    }

    public void ToggleLeadCompleted(string leadId)
    {
        var lead = Leads.FirstOrDefault(l => l.LeadId == leadId);
        if (lead == null)
            return;
        if (!lead.Completed)
        {
            lead.PreviousStatus = NormalizePendingStatus(lead.Status);
            lead.Completed = true;
            lead.Status = "COMPLETED";
        }
        else
        {
            lead.Completed = false;
            lead.Status = NormalizePendingStatus(lead.PreviousStatus);
        }
        SaveLeadStates();
        EmitSignal(SignalName.DataChanged);
    }

    public void SaveLeadStates(string path = DefaultLeadSavePath)
    {
        var payload = Leads.Select(l => new LeadSaveEntry
        {
            LeadId = l.LeadId,
            Status = l.Status,
            PreviousStatus = NormalizePendingStatus(l.PreviousStatus),
            Completed = l.Completed
        }).ToList();

        using var file = FileAccess.Open(path, FileAccess.ModeFlags.Write);
        if (file == null)
        {
            GD.PushWarning($"WorkstationState: Failed to save leads to '{path}' ({FileAccess.GetOpenError()})");
            return;
        }
        file.StoreString(JsonSerializer.Serialize(payload));
        EmitSignal(SignalName.StatePersisted);
    }

    public void LoadLeadStates(string path = DefaultLeadSavePath)
    {
        if (!FileAccess.FileExists(path))
            return;

        using var file = FileAccess.Open(path, FileAccess.ModeFlags.Read);
        if (file == null)
        {
            GD.PushWarning($"WorkstationState: Failed to load leads from '{path}' ({FileAccess.GetOpenError()})");
            return;
        }

        List<LeadSaveEntry> saved;
        try
        {
            saved = JsonSerializer.Deserialize<List<LeadSaveEntry>>(file.GetAsText());
        }
        catch (JsonException ex)
        {
            GD.PushWarning($"WorkstationState: Invalid lead save JSON in '{path}': {ex.Message}");
            return;
        }

        if (saved == null)
            return;

        foreach (var entry in saved)
        {
            var lead = Leads.FirstOrDefault(l => l.LeadId == entry.LeadId);
            if (lead == null)
                continue;
            lead.Completed = entry.Completed;
            lead.PreviousStatus = NormalizePendingStatus(entry.PreviousStatus);
            lead.Status = entry.Completed
                ? "COMPLETED"
                : (string.IsNullOrWhiteSpace(entry.Status) || entry.Status == "COMPLETED"
                    ? lead.PreviousStatus
                    : entry.Status);
        }
    }

    private static string NormalizePendingStatus(string status)
        => string.IsNullOrWhiteSpace(status) || status == "COMPLETED" ? "PENDING" : status;

    public SuspectEntry GetSuspect(string suspectId)
        => Suspects.FirstOrDefault(s => s.SuspectId == suspectId) ?? Suspects.FirstOrDefault();

    public ClueEntry GetClue(string clueId)
        => Clues.FirstOrDefault(c => c.ClueId == clueId) ?? Clues.FirstOrDefault();

    public LeadEntry GetLead(string leadId)
        => Leads.FirstOrDefault(l => l.LeadId == leadId) ?? Leads.FirstOrDefault();

    public LocationEntry GetLocation(string locId)
        => Locations.FirstOrDefault(l => l.LocationId == locId) ?? Locations.FirstOrDefault();

    public void SetRoomFlag(string key, bool value)
    {
        _roomFlags[key] = value;
        EmitSignal(SignalName.StatePersisted);
    }

    public bool GetRoomFlag(string key, bool defaultValue = false)
        => _roomFlags.TryGetValue(key, out bool val) ? val : defaultValue;

    public void RecordRoomLocation(string scenePath, string spawnId)
    {
        LastRoomScenePath = scenePath;
        LastSpawnId = spawnId;
        EmitSignal(SignalName.StatePersisted);
    }
}
