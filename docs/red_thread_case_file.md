# Red Thread: Case File

*Spoilers throughout. Companion to the final story, [red_thread_silent_witness_final.md](red_thread_silent_witness_final.md).*

This is the design source for `case_001`. The clue, fact and suspect IDs are the ones used by the game data in `backend/case_data/case_001/`.

**Contents**
1. [The truth in one page](#1-the-truth-in-one-page)
2. [Characters](#2-characters)
3. [Master timeline](#3-master-timeline)
4. [Facts](#4-facts)
5. [Clues and evidence](#5-clues-and-evidence)
6. [Investigation flow](#6-investigation-flow)
7. [Interrogations](#7-interrogations)
8. [Evidence reactions](#8-evidence-reactions)
9. [Who could have done it](#9-who-could-have-done-it)
10. [Resolution](#10-resolution)
11. [Turning this into game data](#11-turning-this-into-game-data)

---

## 1. The truth in one page

**The killer.** The Puppeteer is **Dr. Samar Dutt**, Aarav's therapist. His real name is **Dr. Neel Bhasin**. He was a researcher on Project Echo, faked his death in a laboratory fire five years ago, and took the identity of a psychologist who had died abroad. After Aarav's family was attacked he wrote to Chief Rathore offering his evenings to officers who needed them. The chief built a wellness scheme around him, and nobody checked his certificates.

**Why he hates Aarav.** Aarav was Subject Nine, the only one of forty-one volunteers Neel could not control. When Aarav predicted his next move on live television, Neel promised to take away everything that made him human.

**The family.** Tara was eight when she saw Lavanya attacked. Rathore found her alive below the balcony and arranged a private ambulance before calling for help. He let the killer and Aarav believe she was dead and hid her at Lantern House under the name Meera.

**Aarav's memory.** He spent nine days in hospital unable to remember his own name. Over time he remembered Tara as younger. Dutt instructed Rathore not to correct him. Ira's laboratory result later links the nightly tablets to memory impairment and susceptibility to suggestion.

**The four calls.** Rathore told a *hospital* doctor about them in the first week, and was advised to keep quiet. Dutt knew because he had seen them on Lavanya's telephone.

**Why each person dies**

| Card | Victim | Practical reason | The "mistake" on the card |
|---|---|---|---|
| 03 | Rishabh Malhotra | Treated Tara, recognised Neel from her drawings, found him living as Dutt, and asked him to surrender | None. He opens the count |
| 02 | Anaya Kapoor | Her name was on Rishabh's phone, and she heard Dutt's voice and watch during Aarav's call | "You never listen to who is calling." |
| 01 | Ira Sen | Had the sketch, and recognised him | "You let her believe in you." |
| 00 | Devraj Rathore | Realised who he was, and held proof that Tara was alive | "You never asked him why." |

The number on each card is **how many people are still to die**. "Three people" are the three *after* Rishabh: the challenge calls him "only the invitation".

**The mistakes are Aarav's, not the victims'.** He did not answer Lavanya's four calls. He let Ira believe in him. He never asked the chief why. Each is left as a card on somebody else.

**What 9:17 means.** Rishabh had asked his visitor to come at half past nine. Dutt came early to watch the door, saw Kabir reach the street at 9:17, and went up at 9:22. Afterwards he smashed the watch and set it to that minute, to point at Kabir.

**The last night.** Dutt has known about Lantern House since Thursday afternoon, but nobody there would open to a strange man after dark. Rathore telephones Mrs. D'Costa, then rings Dutt at 11:52 pm and invites him round, to keep him away from Tara. Dutt kills him, takes the top sheet of the telephone pad, and learns that Lantern House will open to nobody until six o'clock. So he waits until six.

**How it ends.** Aarav himself told Dutt about Lantern House. He learns in the same hour that Tara is alive, that Dutt is the Puppeteer, and that he has led one to the other. He reaches her in time.

---

## 2. Characters

### Investigators and family

| Name | Age | Role | Key point |
|---|---|---|---|
| Aarav Mehra | not stated | Detective; player character | Believes Tara was two. Wears the killer's cord without knowing it |
| Ira Sen | 26 | Sub-inspector, his junior for five months | Was about to resign until she saw his broadcast. Solves the case in her green notebook. Dies Thursday |
| Lavanya Mehra | not stated | Aarav's wife | Killed 18 months ago. Sang a lullaby with one wrong note |
| Tara Mehra, "Meera" | 9 (8 at the time) | Aarav's daughter | Alive, silent, draws what she saw |

### Suspects

| ID | Name | Age | Occupation | Enters | Secret | Real position |
|---|---|---|---|---|---|---|
| `suspect_001` | Anaya Kapoor | 29 | Musician | Act 1 | Heard the argument over the open phone line and recognised the step | Innocent. Victim 02 |
| `suspect_002` | Kabir Malhotra | 36 | Entrepreneur | Act 1 | Was blackmailed; gave away a copy of the key card | Innocent of murder |
| `suspect_003` | Dr. Nisha Verma | 34 | Psychiatrist | Act 1 | Co-wrote the Echo method; burned her records | Innocent. Identifies Neel |
| `suspect_004` | Inspector Vivek Rana | 38 | Rival officer | Act 1 | Passed case files to Dutt | Innocent. Unknowing leak |
| `suspect_005` | Philomena D'Costa | 63 | Runs Lantern House | Act 2 | Knows who Meera is | Innocent. Protecting Tara |
| `suspect_006` | Chief Devraj Rathore | 64 | Chief of police | Act 1, suspected from Act 2 | Faked Tara's death | Innocent. Victim 00 |
| `suspect_007` | Dr. Samar Dutt | 46 | Police therapist | Act 1, suspected from Act 3 | He is Neel Bhasin | **The Puppeteer** |

### How they speak

| Name | Speech style | Tell |
|---|---|---|
| Anaya | Quiet, exact. Describes sound, touch and smell | Slips from "I know" to "I knew" |
| Kabir | Clipped, sarcastic, answers with questions | His foot stops tapping when he lies |
| Nisha | Clinical; turns questions back on you | Straightens objects |
| Rana | Formal, correct, faintly superior | Over-explains procedure |
| D'Costa | Warm, stubborn, protective | Answers about "the children", never about one child |
| Rathore | Gruff, fatherly, brief | Goes silent whenever Tara's age comes up |
| Dutt | Gentle, slow, unhurried. Ends on a soft question | Never stands up; never writes by hand |

### What identifies the Puppeteer

| Trait | Cause | Who can report it |
|---|---|---|
| One step lands, one comes late | A bad left leg since he was a boy. He is vain about it and contrives to be sitting down | Anaya, Tara, Nisha, Ira's voicemail |
| Three small chimes at quarter to the hour | A pocket repeater that has lost its hours and has only the quarters left. It sounds only when he presses it | Recording, Anaya, Tara's drawing. The customs house clock strikes the same way |
| Smell of cloves | A dish of them stands by the patient's chair | Anaya, Nisha, and the sweetness in Anaya's room |
| Red waxed cord | The Echo "knot" exercise | Forensics, Nisha, Aarav's own wrist |
| Distinctive handwriting | | The cards. Dutt avoids writing in front of anyone |

---

## 3. Master timeline

### Before

| When | Event |
|---|---|
| 10 years ago | Anaya loses her sight in an accident |
| 7 years ago | Project Echo runs. The photograph is taken. Aarav takes part as Subject Nine |
| 5 years ago | A volunteer has died and Echo is shut down. Neel "dies" in a laboratory fire |
| 4 years ago | Dr. Samar Dutt begins to practise |
| 18 months ago, less 3 days | Aarav humiliates the Puppeteer on live television |
| 18 months ago | Lavanya killed. Rathore arrives 10:52 pm, sends Tara away by private ambulance, and makes the first emergency call himself at 11:05 pm |
| 14 months ago | Aarav begins weekly sessions with Dr. Dutt and takes his unlabelled tablets |
| 6 weeks ago | Three vials vanish from a trolley in Nisha's hospital between 2:00 and 3:00 pm. Dutt is signed in from 2:10 to 2:35. Kabir pays the Sutra Trust and hands over a key card copy |

### The four days

| Time | Event | Known from |
|---|---|---|
| **Mon** 6:40 pm | Rishabh copies Project Echo, then erases it | clue_010 |
| 7:05–7:40 | Rishabh visits Tara and gives her the black king | clue_029 |
| 8:05–8:50 | Nisha visits Rishabh | clue_008 |
| 8:55–9:15 | Kabir visits, plays six moves, confesses about the card | clue_008, clue_014 |
| 9:10–9:50 | Aarav is with Ira at the tea stall | clue_045 |
| 9:17 | Dutt, waiting across the road, sees Kabir reach the street | clue_007, clue_020 |
| 9:22 | The umbrella man goes up, eight minutes early | clue_008 |
| 9:38–9:46 | Rishabh's phone line is open to Anaya. Dutt ends the call and sees her name | clue_017 |
| 9:41 | Kabir arrives at the Meridian | clue_016 |
| 9:45 | Three chimes on the recording | clue_009, clue_049 |
| by 10:30 | Rishabh dies | clue_006 |
| 10:24 | The umbrella man leaves. He has set the watch and wiped the phone | clue_007, clue_008, clue_009 |
| night | Nisha goes home and burns her Echo records | clue_021 |
| **Tue** 7:00 am | Body found. The challenge reaches Aarav's phone. 72 hours begin | clue_005 |
| 3:00–3:45 pm | Session: Dutt claims a Monday session and mentions the missing king. He reminds Aarav to take his tablets every night | clue_022, clue_036, clue_048 |
| **Wed** 3:00–3:45 pm | Session: Anaya calls at 3:44 and hears him | clue_023 |
| 6:00 pm | Rana arrests Nisha, and withdraws the constable from Anaya's door. Dutt is sitting in Rana's office with the case folders | clue_028 |
| 8:20–8:40 | Rathore visits Anaya to ask her to keep Meera's secret | clue_027 |
| 8:52 pm | Anaya recognises the voice, step and bells. She asks Aarav to come and tell nobody where he is going. | clue_025 |
| about 9:25 | Aarav reaches Anaya as she is dying. Card 02 | clue_024 |
| **Thu** 9:00 am | Aarav and Ira visit Lantern House | clue_029 to clue_033 |
| 12:30 pm | The cord matches. Aarav is suspended | clue_034 |
| 3:00–3:45 pm | Aarav tells Dutt about Lantern House, the girl, the song, the scar, the drawing, D.R.'s money, and the tablet he gave Ira. No chime | clue_053 |
| 4:10–6:20 | Ira investigates alone, and draws the sketch from Nisha's description | clue_045 to clue_050 |
| 6:31 to 7:05 | Dutt visits headquarters and asks for Ira. On Friday Rana admits directing him to the basement. | clue_039, clue_051 |
| 6:44 | Ira leaves a voicemail before she is killed. The card is marked 01. | clue_037, clue_038 |
| about 8:10 | Rana starts to tell Aarav that the doctor asked for something. Aarav does not listen | |
| 11:00 | Aarav confronts Rathore | |
| 11:52 | Rathore invites Dutt round, after telephoning Mrs. D'Costa | clue_043 |
| **Fri** early hours | Rathore is killed. Card 00. Dutt takes the top sheet of the pad | clue_042 |
| 5:30 am | Aarav finds the letter, opens the notebook and finds the sketch | clue_044 to clue_050 |
| 6:00 | Dutt reaches Lantern House with a typed letter on the chief's paper | |
| 6:04 | Aarav reads the dents in the pad. He rings Lantern House, and nobody answers. Then he rings Rana. Nisha identifies Dutt as Neel | clue_051 |
| 6:35 | Aarav reaches Lantern House | |
| 6:45 | The balcony. The watch chimes | |
| 7:00 | The deadline passes | |

---

## 4. Facts

"Public" facts can be shown from the start. The rest unlock at the stage given.

| ID | Fact | Unlocks |
|---|---|---|
| fact_001 | Dr. Rishabh Malhotra, 42, was found dead in his 17th-floor apartment at Blackwood Residency. | Public |
| fact_002 | Three days before his family was attacked, Aarav predicted the Puppeteer's next move on live television. | Public |
| fact_003 | Lavanya Mehra was murdered eighteen months ago, and the Puppeteer was never caught. | Public |
| fact_004 | Aarav remembers his daughter Tara as two years old. | Public |
| fact_005 | Aarav attends Dr. Samar Dutt's sessions as part of his fitness review. | Public |
| fact_006 | Rishabh was poisoned with a restricted sedative in his coffee. | 2 |
| fact_007 | Rishabh died between 9:00 PM and 10:30 PM on Monday. | 2 |
| fact_008 | The visitor wiped his own cup. | 2 |
| fact_009 | Rishabh died holding a white pawn, and the black king was missing. | Public |
| fact_010 | The cards at every scene are in the Puppeteer's handwriting. | Public |
| fact_011 | The number on each card is how many people are still to die. | 5 |
| fact_012 | Rishabh's watch was smashed and deliberately set to 9:17. | 2 |
| fact_013 | An unidentified man entered at 9:22 PM and left at 10:24 PM, hiding his face from the camera. | 2 |
| fact_014 | Two men were talking in the study when something chimed three times. | 2 |
| fact_015 | Project Echo was copied and erased from Rishabh's computer at 6:40 PM on Monday. | 2 |
| fact_016 | Rishabh, Nisha, Anaya and a fourth man were photographed together seven years ago. | 2 |
| fact_017 | Rishabh wrote to Aarav, "I know what happened to Tara. He wasn't alone that night," and did not send it. | 2 |
| fact_018 | A strand of red waxed cord was under Rishabh's fingernail. | 2 |
| fact_019 | Kabir was in Rishabh's apartment from 8:55 PM to 9:15 PM on Monday and lied about it. | 3 |
| fact_020 | Kabir paid the Sutra Trust, whose owner he did not know. | 3 |
| fact_021 | Kabir was at the Meridian from 9:41 PM on Monday. | 3 |
| fact_022 | Rishabh's phone line to Anaya was open from 9:38 PM to 9:46 PM on Monday. | 3 |
| fact_023 | A red cord was tied to Lavanya's wrist, and this was never made public. | 3 |
| fact_024 | Three vials of the sedative vanished from Nisha's hospital six weeks ago. | 3 |
| fact_025 | Kabir was blackmailed into giving away a copy of his key card. | 4 |
| fact_026 | Project Echo studied how to lead people to act on another person's decision. | 4 |
| fact_027 | Dr. Neel Bhasin led the Echo sessions and was presumed dead in a fire five years ago; only his ring was found. | 4 |
| fact_028 | The red cord comes from an exercise Neel Bhasin used on Echo volunteers. | 4 |
| fact_029 | Anaya recognised the uneven step of a man she believed had died five years earlier. | 4 |
| fact_030 | Nisha burned her Echo records on Monday night. | 4 |
| fact_031 | Anaya recognised the killer when she telephoned Aarav at 3:44 PM on Wednesday. | 9 |
| fact_032 | Anaya named Lantern House as she died. | 5 |
| fact_033 | Nisha left Rishabh alive at 8:50 PM on Monday and was in custody when Anaya died. | 5 |
| fact_034 | Rishabh and Anaya both worked with a silent girl called Meera. | 6 |
| fact_035 | Chief Rathore pays for Lantern House. | 6 |
| fact_036 | Meera witnessed the Puppeteer at work. | 6 |
| fact_037 | All the red cord comes from one dye lot, the same as the cord Aarav wears. | 7 |
| fact_038 | Dr. Dutt tied on Aarav's cord and says he has given out about two hundred. | 7 |
| fact_039 | Inspector Rana gave Dr. Dutt the case files from Wednesday onwards. | 7 |
| fact_040 | Ira Sen was killed by someone she knew who had a right to be in police headquarters. | 8 |
| fact_041 | There is no post-mortem report for Tara. | 8 |
| fact_042 | Rathore reached the Mehra home thirteen minutes before the first emergency call. | 8 |
| fact_043 | Lavanya telephoned Aarav four times, and then telephoned Rathore. | 8 |
| fact_044 | Tara was eight, survived her fall, and lives at Lantern House as Meera. | 9 |
| fact_045 | Aarav was with Ira Sen on Monday from 9:10 PM to 9:50 PM, so Dr. Dutt's account of a session is false. | 9 |
| fact_046 | Dr. Dutt was in Nisha's hospital on the day the vials vanished. | 9 |
| fact_047 | The sleeping tablets Dr. Dutt gives Aarav contain a sedative that has worn away his memory little by little for fourteen months, and makes him easy to lead. | 9 |
| fact_048 | The chimes are a repeater watch striking quarter to the hour. | 9 |
| fact_049 | Dr. Samar Dutt is Neel Bhasin, the Puppeteer. | 9 |
| fact_050 | Aarav was Subject Nine, the only one of forty-one volunteers Neel could not control. | Debrief |
| fact_051 | Rishabh hid the Echo files in the black king and gave it to Tara. | Debrief |

---

## 5. Clues and evidence

**Reliability** runs from 0 to 1. **Misleads to** is the wrong conclusion the clue invites.

### Stage 1: The study

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_001 | **The White Pawn.** Held in the victim's fist, one move from promotion | A last message | "We are all pawns" | The surviving child | fact_009 | 0.8 |
| clue_002 | **The Missing King.** No black king on the board or in the flat | It was gone before the game | The killer's trophy | The Echo files | fact_009 | 0.9 |
| clue_003 | **Two Cups.** One poisoned with Rishabh's prints, one wiped and full | He served a visitor he knew | A fussy housekeeper | Someone from his past | fact_008 | 0.9 |
| clue_004 | **Card 03.** "Let's see if you understand what happened yesterday." | The Puppeteer's hand | A third victim | The countdown | fact_010 | 0.95 |
| clue_005 | **The Challenge.** "He is only the invitation. Now we begin. Three people. Three days. Three mistakes you made." | Deadline: Friday, 7:00 am | Rishabh is one of the three | Three more deaths | fact_010 | 0.95 |

### Stage 2: Forensics

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_006 | **Medical Examiner's Report.** Restricted sedative; 9:00 to 10:30 pm | Method and window | A doctor did it | Medication access | fact_006, fact_007 | 0.9 |
| clue_007 | **The Stopped Watch.** Glass smashed, hands at 9:17, crown pulled out | It was set by hand | A struggle, and so Kabir, whose lift came down at 9:15 | The killer watched Kabir reach the street | fact_012 | 0.3 |
| clue_008 | **Lift Footage.** Nisha, Kabir, then a man under an umbrella on a dry night | A third visitor who knew the cameras | One of the first two came back | The copied key card | fact_013 | 0.9 |
| clue_009 | **Seventeen Seconds.** Recovered from the wiped phone, with no time on it. "Walk in yourself." "Finish your game." Three chimes | The killer carries something that chimes | Three o'clock | Quarter to ten | fact_014 | 0.85 |
| clue_010 | **Project Echo Log.** Opened, copied and erased at 6:40 pm | Rishabh hid it himself | The killer stole it | The missing king | fact_015 | 0.8 |
| clue_011 | **The Burned Photograph.** Four people; one face burned out; a watch chain | A fourth member of the group | The fourth person's identity is unknown | Neel Bhasin | fact_016 | 0.9 |
| clue_012 | **The Unsent Message.** "He wasn't alone that night." | Someone else was there | The killer had an accomplice | A witness | fact_017 | 0.8 |
| clue_013 | **The Red Thread.** Under the victim's fingernail | He grabbed the killer's wrist | A torn garment | The cord | fact_018 | 0.85 |

### Stage 3: The three suspects

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_014 | **Kabir's Fingerprints.** On nine chess pieces | He played that night | Kabir is the killer | His real last conversation | fact_019 | 0.9 |
| clue_015 | **The Sutra Trust Payment.** A large sum, six weeks ago | He paid someone unknown | A hired killer | The blackmailer | fact_020 | 0.85 |
| clue_016 | **The Meridian Footage.** Kabir enters at 9:41 pm | He cannot be the voice at 9:45 | His alibi is a lie, so he is guilty | Clears Kabir | fact_021 | 0.95 |
| clue_017 | **The Open Line.** The telephone company's record: Rishabh to Anaya, 9:38 to 9:46 pm | How she heard it, and that whoever hung up saw her name | She was in the flat | Dates the chimes; Anaya is in danger | fact_022 | 0.95 |
| clue_018 | **What Nisha Said.** Nisha volunteered a detail about the cord on Lavanya's wrist, then claimed to have read it in the newspaper. It had never been made public. | | | | fact_023, fact_028 | 0.8 |
| clue_019 | **The Missing Vials.** Three vials from the batch of sedative traced to Nisha's hospital have been missing for six weeks. | | | | fact_024 | 0.85 |
| clue_022 | **A Man With No King.** Dutt mentions the empty square on Tuesday | He knew something nobody had told him | Aarav forgot telling him | Rana's file dates | fact_039 | 0.6 |

### Stage 4: Confrontation

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_020 | **The Copied Key Card.** Kabir paid the Sutra Trust under threat and gave the caller a copy of his key card. On Monday he warned his brother. Rishabh had invited the man for half past nine. Kabir recalls that the missing black king had been lent to a better player. | | | | fact_025 | 0.85 |
| clue_021 | **Neel Bhasin.** Nisha names the fourth person in the photograph as Neel Bhasin. He called himself the Sutradhar. His ring was found after the laboratory fire, and the inquest presumed him dead. Rishabh told her on Monday that Neel was alive. She did not believe him and burned her own records. | | | | fact_026, fact_027, fact_028, fact_029, fact_030 | 0.8 |
| clue_023 | **The 3:44 Call.** Anaya called Aarav at 3:44 PM on Wednesday to ask about his wife's song. When the chimes rang and Dutt spoke, she fell silent. She asked where Aarav was and told him to call back only when he was alone. The call lasted 71 seconds. | | | | fact_031 | 0.9 |

### Stage 5: Anaya

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_024 | **Card 02 and the Marionette.** "You never listen to who is calling." | The numbers count down | The murders are random | Two still to die | fact_010, fact_011 | 0.95 |
| clue_025 | **Dying Words.** "Lantern House. She hums it wrong." | She chose the child over a name | The killer lives there | The orphanage | fact_032 | 0.9 |
| clue_026 | **The Braille Slate.** Three lines, not yet translated | She left a description | Sheet music | Ira's translation, clue_049 | fact_031 | 0.9 |
| clue_027 | **The Chief's Car.** A street camera outside the sitar shop caught Chief Rathore's car at 8:20 PM on Wednesday. It places him there earlier that evening. | | | | fact_034 | 0.85 |
| clue_028 | **Nisha's Alibi.** Seen leaving at 8:50 pm on Monday, before Kabir came; in a cell on Wednesday night | She did neither killing | She had a friend (Rana's answer) | Clears Nisha | fact_033 | 0.95 |

### Stage 6: Lantern House

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_029 | **The Visitors' Register.** Rishabh, Monday 7:05 to 7:40 pm; Anaya every Wednesday. Neither wrote down a child's name | Both came to see somebody there | The orphanage hides a crime | Meera | fact_034 | 0.9 |
| clue_030 | **The Ledger.** Monthly gifts from "D.R." | Rathore pays | Hush money | Rathore's secret | fact_035 | 0.85 |
| clue_031 | **Meera's Drawing.** A faceless man, a red line, a lady, three bells, a balcony | She saw the murder | She saw Rishabh's killer | The bells are the killer's | fact_036 | 0.85 |
| clue_032 | **The Wrong Note.** Meera hums Lavanya's lullaby | She learned it from Lavanya | Anaya taught it to her | Who Meera is | fact_034 | 0.7 |
| clue_033 | **The Girl Runs.** She sees the cord on Aarav's wrist, and her hand closes on something in her pocket | She fears the cord, not him, and is guarding something (the black king) | Aarav has done something | Who tied it on? | fact_036 | 0.8 |

### Stage 7: The cord

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_034 | **The Dye Lot.** The red cord on Aarav's wrist matches the strand under Rishabh's fingernail and the cord used on Anaya. Rana points out that Aarav reached her first and had spoken to her twice on the phone. | | | | fact_037 | 0.95 |
| clue_035 | **Two Hundred Cords.** Dutt ties knotted cords on patients as a memory exercise. He buys cord by the box and says he has tied on about two hundred. The chief went first and has one too. | | | | fact_038 | 0.8 |
| clue_036 | **The Monday Session.** Dutt says Aarav was with him from 9:00 to 9:45 pm, but it is not in his book, Aarav has no memory of it, and he would rather not swear | It gives *Dutt* an alibi | Aarav's memory has failed again | clue_045 | fact_005 | 0.2 |
| clue_053 | **The Silent Session.** On Thursday nothing chimes at 3:45 | He stopped pressing it once Anaya had recognised it. He still rang it on Wednesday, after hearing of the recording | Nothing at all | clue_049 | fact_048 | 0.5 |

### Stage 8: Ira

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_037 | **The Voicemail.** "I've got a face... Good evening, sir." An uneven step | She knew her killer | Rathore: "sir", bad knee | The visitors' book | fact_040 | 0.9 |
| clue_038 | **Card 01.** "You let her believe in you." | One person left to die | Aarav is next | Whoever else Aarav loves | fact_010, fact_011 | 0.95 |
| clue_040 | **The Mehra File.** The Mehra file contains Lavanya's post-mortem but none for Tara. The closing report bears the examiner's signature beside Lavanya's name. Beside Tara's it says 'as above' and only Rathore has signed. Aarav closes the file without turning the page. | | | | fact_041 | 0.9 |
| clue_041 | **The Scene Log.** Rathore 10:52 pm, in his own hand; first emergency call 11:05 pm, from the flat's telephone | He was warned, and he waited before calling | He was the accomplice | Lavanya's call | fact_042, fact_043 | 0.9 |

### Stage 9: The green notebook

| ID | Clue | What it shows | Misleads to | Leads to | Facts | Rel. |
|---|---|---|---|---|---|---|
| clue_039 | **Headquarters Visitors' Book.** On Friday Rana confirms Dutt's visit the previous evening. | Establishes opportunity | A routine visit | Ira's voicemail | fact_040 | 0.9 |
| clue_042 | **Card 00.** "You never asked him why." The house has been searched | The killer wanted proof of the child | Theft | The biscuit tin | fact_010, fact_011 | 0.95 |
| clue_043 | **The Last Call.** Rathore to Dutt, 11:52 pm; two cups set out and never filled | He had worked it out, and wanted Dutt where he could see him | He wanted advice | Dutt | fact_049 | 0.85 |
| clue_044 | **The Tin and the Letter.** Drawings of "PAPA"; "Tara is alive."; a warning about the doctor and the cord | The truth about Tara | | Lantern House | fact_044 | 0.95 |
| clue_045 | **Things Ira Noticed: the Tea Stall.** Aarav was with her, Monday 9:10 to 9:50 pm | Dutt lied | | Breaks clue_036 | fact_045 | 0.95 |
| clue_046 | **The Hospital Log.** "S. Dutt", in 2:10, out 2:35, while the vials stood on a trolley from 2:00 to 3:00 | He could take the poison | | Breaks the case against Nisha | fact_046 | 0.9 |
| clue_047 | **The Dead Man's Number.** Dutt's medical registration belongs to a man who died six years ago | Dutt is not Dutt | Clerical error | Neel | fact_049 | 0.9 |
| clue_048 | **The Tablets.** Ira had one of Aarav's tablets tested. It contains a small dose from the same family of drugs as the poison. Taken nightly it muddles memory and makes a person easy to lead. Aarav has taken the tablets for fourteen months. | | | | fact_047 | 0.9 |
| clue_049 | **Quarter To.** Ira's chime reasoning, with the slate: STEP AND DRAG. CLOVE. THREE BELLS AT QUARTER TO | A repeater watch | | Joins clue_009, clue_023, clue_026, clue_031 | fact_048, fact_031 | 0.95 |
| clue_050 | **Ira's Sketch.** Drawn from Nisha's description, aged seven years, with a beard; hidden at the back of the Mehra file | The face Ira had seen on a visitor's pass: Dutt's | | Dutt | fact_049 | 0.85 |
| clue_051 | **Nisha's Identification.** Shown Dutt's pass photograph, she screams that it is Neel. Rana told Dutt to "try the basement" | Confirms the sketch, and how he found Ira | | Dutt | fact_049 | 0.95 |
| clue_052 | **The Sutra Name.** Ira draws a line between Sutra Trust, which received Kabir's money, and Sutradhar, the name Neel used during Project Echo. The name is a lead. The trust's books have yet to be opened. | | | | fact_020 | 0.9 |

The trial establishes that the Sutra Trust paid the clinic rent. The name in Ira's notebook is an earlier lead.

---

## 6. Investigation flow

| Stage | Title | Needs these clues | Needs interviews with | Player's likely theory | What breaks it |
|---|---|---|---|---|---|
| 1 | The Study | none | none | The Puppeteer is back | |
| 2 | Forensics | clue_001, clue_003, clue_004 | none | Kabir, because of 9:17 | The watch was set by hand |
| 3 | Three Suspects | clue_006, clue_008, clue_009 | Anaya, Kabir, Nisha | Kabir, then Nisha | Kabir is at dinner by 9:41 |
| 4 | Confrontation | clue_014, clue_015, clue_017, clue_018 | none | Nisha | She was not the umbrella man, and she is in a cell when Anaya dies |
| 5 | Anaya | clue_020, clue_021, clue_023 | none | The dead man, Neel | Who is he now? |
| 6 | Lantern House | clue_025, clue_028 | none | Something is wrong at the orphanage | The child is a witness |
| 7 | The Cord | clue_029, clue_031, clue_033 | D'Costa | Aarav himself | Two hundred cords, one spool |
| 8 | Ira | clue_034, clue_035, clue_036 | Rana, Dutt | Rathore | He was protecting Tara |
| 9 | The Green Notebook | clue_037, clue_040, clue_041 | Rathore | Dutt | Nothing. Make the accusation |

### The four chains

**Who is the killer?** Chimes on the recording (009) → open line dates them to 9:45 (017) → Anaya's call ends at the same sound (023) → Tara draws three bells (031) → the slate says "quarter to" (026, 049) → Aarav's sessions end at quarter to.

**What is the thread?** Under the fingernail (013) → on Lavanya's wrist (018) → an Echo exercise (021) → on Aarav's own wrist (033) → same dye lot (034) → Dutt's spool (035).

**Who is Dutt?** Burned photograph (011) → Neel Bhasin (021) → false registration (047) → sketch (050) → Nisha's identification (051).

**What happened to Tara?** The unsent message (012) → "She hums it wrong" (025) → the drawing and the lullaby (031, 032) → no post-mortem, "pulse present" (040) → the letter (044).

---

## 7. Interrogations

Each interrogation has an opening position, key exchanges, a breaking point, and limits on what the character may say.

### 7.1 Anaya Kapoor (stages 1 to 4; dies at stage 5)

**Opening position:** "I heard him argue with someone at nine-forty. I've never been to his apartment."
**Hides:** the identity of the step she recognised, the open phone line, and her work at Lantern House.

| Aarav asks | She answers | What to notice |
|---|---|---|
| How did you know Rishabh? | "He was interested in the mind and I in music. We last met two weeks ago." | She does not say where |
| Whose footsteps did you hear? | "Someone I know. Someone I knew." | Past tense: she believes he is dead |
| What was special about them? | "One step lands. One comes late." | The Puppeteer's walk |
| *(Aarav hums the lullaby)* | "Where did you learn that?" | She has heard it before |

**Breaking point: show clue_017 (the open line).**
> **Aarav:** You weren't in the flat. You were on the telephone.
> **Anaya:** He rang me and didn't speak. I heard the board. I heard him ask someone to give himself up. Then I heard the walk.
> **Aarav:** Who?
> **Anaya:** A man I thought was dead. You see why I didn't mention it.
> **Aarav:** Who ended the call?
> **Anaya:** Not I. *(Her hand goes to her telephone. Whoever did it has seen her name.)*

**Photograph, stage 4.** Anaya can ask Aarav to describe the picture. Nisha identifies the fourth person in the confrontation.

**Limits:** She must not name Dutt or say who Meera is. She must not claim to be certain that Neel is alive.

### 7.2 Kabir Malhotra (all stages)

**Opening position:** "Dinner. Clients. The Meridian. Eight till midnight."
**Hides:** Monday's visit, the blackmail, the key card.

| Aarav asks | He answers | What to notice |
|---|---|---|
| When did you last speak to him? | "Sunday. By phone. Ten minutes." | False |
| Did you want him dead? | "I wanted him to read a balance sheet." | Anger, not guilt |
| Do you play chess? | "Not for years." | He freezes |
| What was his research? | "Confidential. He loved that word." | He paid for part of it |

**First crack: clue_014 with clue_008.**
> **Aarav:** Nine pieces with your fingerprints. You in the lift at 8:55.
> **Kabir:** So I played a game with my brother. Is that a crime?
> **Aarav:** Then why hide it?
> **Kabir:** He was alive when I left.

**Breaking point: clue_015.**
> **Kabir:** I don't know who it is. He rang me. He knew a volunteer had died. He wanted money, and then he wanted my key card.
> **Aarav:** And you gave it to him.
> **Kabir:** I thought he wanted papers. I went on Monday to warn Rishabh. He said, "I know. He's coming at half past nine. I asked him to."
> **Kabir:** I told him he'd lost his king. He said no, he'd lent it to a better player.

**What this gives the player:** Rishabh invited his killer, so he knew him. The visitor came at 9:22, so he was already waiting outside. The king was given away, not stolen.
**Order:** Only clue_014 makes him admit the Monday visit. The player may show clue_002, clue_015 or clue_016 first, so his reactions to those must not mention it.
**Limits:** The caller was a stranger to Kabir. Kabir can describe the demands but cannot identify him.

### 7.3 Dr. Nisha Verma (all stages; in custody from Wednesday night)

**Opening position:** "I visited from five past eight until ten to nine. He was afraid of someone."
**Hides:** Echo, Neel, and burning her records.

| Aarav asks | She answers | What to notice |
|---|---|---|
| Why did you visit? | "A professional matter." | Refusal, not a lie |
| Do you have access to sedatives? | "I also have access to a car, and I've never run anyone over." | Her first show of heat |
| Who was he afraid of? | "He wouldn't tell me." | False. He told her, and she did not believe him |
| *(Aarav mentions his wife)* | "It was cruel, the thread on her wrist." | Never made public |

**Breaking point: clue_018 with clue_011, stage 4.**
> **Aarav:** You didn't read about the thread. Nobody did.
> **Nisha:** It was Neel's exercise. One knot for each thing you're sure of. Then you make them unsure.
> **Aarav:** Who is "you"?
> **Nisha:** Neel Bhasin. He's dead. They found his ring.
> **Aarav:** A ring.
> **Nisha:** ...Rishabh said the same thing, in the same voice.

**Second interview, stage 9: show the visitor-pass identification, clue_051.**
> **Nisha:** That's Neel. He's older. Where did you get this? *Where is he?*

On Thursday she describes him to Ira: a bad left leg since he was a boy, always sitting down, a liking for cloves.

**Limits:** Before stage 9 she can describe Neel but does not know his new name.

### 7.4 Inspector Vivek Rana (from stage 1; key at stage 7)

**Opening position:** "I follow evidence. You follow ghosts."
**Hides:** he gave Dutt the case files.

| Aarav asks | He answers | What to notice |
|---|---|---|
| Why arrest Nisha? | "The drug, the visit, the burned papers. It's what evidence looks like." | Honest, and wrong |
| Do you want my job? | "I want someone in it who sleeps." | |
| Who has seen the files? | "Those entitled to." | Evasion |

**Breaking point: clue_022, Friday.**
> **Aarav:** Who outside this building has the scene photographs?
> **Rana:** Your doctor. For the assessment. It's proper procedure.
> **Aarav:** Since when?
> **Rana:** Wednesday. He asked for them.
> **Aarav:** He told me about the missing king on *Tuesday*.

**Asked about the visitors' book (clue_039, stage 9):** "He was delivering your report. I held the door for him. I never think of him as a visitor. He's always here."
**Said only on Friday (clue_051):** Dutt asked where Ira was, and Rana told him to try the basement.

**Limits:** He does not suspect Dutt, and must not say that he does before stage 9.

### 7.5 Philomena D'Costa (from stage 6)

**Opening position:** "I have twenty-six children, and none of them has anyone else to stand in front of them."
**Hides:** Meera is Tara. Rathore brought her.

| Aarav asks | She answers | What to notice |
|---|---|---|
| Whom did Rishabh visit? | "The little ones. He played chess." | Will not single out a child |
| Who is D.R.? | "A donor who asked for privacy." | Protects him |
| When did Meera come here? | "About a year and a half ago." | The date |
| Why doesn't she speak? | "Because of what she'd have to say." | She knows |

**Pressure: clue_030 with clue_031.**
> **Aarav:** A child in your care saw a murder and you didn't report it.
> **D'Costa:** I reported it to the only policeman I trust.
> **Aarav:** Rathore.
> **D'Costa:** Ask him, detective. Please. And be gentle when you do.

**Limits:** She never tells Aarav that Meera is his daughter. She may be visibly moved by him.

**Meera is not a suspect.** She does not speak, and must never be pressed. She answers with drawings, humming, and by running away.

### 7.6 Chief Devraj Rathore (from stage 1; suspected from stage 6; dies at stage 9)

**Opening position:** "I knew Malhotra by reputation."
**Hides:** Tara is alive.

| Aarav asks | He answers | What to notice |
|---|---|---|
| Did you know Rishabh? | "By reputation." | False: six calls in a fortnight |
| *(Tara was two)* | A pause. "Yes." | She was eight |
| How old was Tara? | Rathore recalls Aarav saying seven, then six and finally two. | Dutt told him not to correct Aarav |
| Why Dr. Dutt? | "He wrote to me and offered his evenings. I sat in that chair before you did." | He chose the killer, and nobody checked |
| Why were you at Anaya's? | "She was a witness. I was being careful." | He was protecting the child |

**Breaking point: clue_041 with clue_040, stage 8.**
> **Aarav:** You were there thirteen minutes before anyone called.
> **Rathore:** Lavanya called. Me, after you. She called you first, son. Four times.
> **Aarav:** Where is my daughter buried?
> **Rathore:** Who else have you told about Lantern House?
> **Aarav:** Nobody. Only my doctor.
> **Rathore:** ...Take that cord off, there's a good boy.

**What this gives the player:** the word "doctor" is what changes his face.
**Limits:** He does not admit that Tara is alive, and does not name Dutt. He asks for time.

### 7.7 Dr. Samar Dutt (sessions from stage 1; suspected from stage 7)

**Opening position:** "This is the one room where nobody wants anything from you."
**Hides:** everything.

Play the early sessions as comfort. Each one contains exactly one slip.

| Session | What he says | The slip |
|---|---|---|
| Tuesday | "You were calmer when you left me last night." | There was no session on Monday |
| Tuesday | "A man at a chessboard with no king." | He had no way of knowing |
| Wednesday | "Chimes. How many?" | His own watch chimes minutes later |
| Wednesday | "A friend?" while looking at the phone | He has seen Anaya's name |
| Thursday | "How old?" | He asks about the child, not the murder |
| Thursday | "I think that's our time." | No chime |

**If questioned as a suspect, stages 7 to 9**

| Aarav asks | He answers | What to notice |
|---|---|---|
| Where were you on Monday night? | "With you, Aarav. It isn't in my book, I'm afraid. Don't you remember?" | It sounds like help for Aarav. It is Dutt's own alibi |
| How did you know about the king? | "Inspector Rana's file." | He received it on Wednesday |
| Where do the cords come from? | "I buy it by the box. I must have tied on two hundred. Your chief has one." | Points at Rathore |
| Why is my memory getting worse? | "Grief takes a little at a time. Are you taking your tablets?" | It began when the tablets did |
| Why don't you take notes? | "It makes people perform." | He is hiding his handwriting |
| Would you walk to the window? | "I'd rather not. An old injury." | The late step |

**Breaking point: clue_045, then clue_046, then clue_051.**
> **Aarav:** On Monday I was drinking tea with Ira Sen. She wrote it down.
> **Dutt:** Grief makes loyal witnesses.
> **Aarav:** You signed into the hospital on the day the vials went missing.
> **Dutt:** I sign into a great many places.
> **Aarav:** What time is it, Neel?
> *(The watch chimes three times.)*
> **Dutt:** Ah. There you are. I've missed you.

**Limits:** He never confesses before the identification in clue_051 is shown. He never threatens Tara openly. He deflects by doubting Aarav's memory.

---

## 8. Evidence reactions

The reaction types are the four the engine accepts: `acknowledge`, `deflect`, `conceal`, `no_recognition`.

| Suspect | Clue | Reaction | Emotion | Says | Stage |
|---|---|---|---|---|---|
| Anaya | clue_009 | conceal | Shaken | "Play it again. No. Don't." | 2 |
| Anaya | clue_011 | acknowledge | Grieving | Asks Aarav to describe the photograph. | 4 |
| Anaya | clue_017 | acknowledge | Relieved | "He rang me and didn't speak." | 3 |
| Kabir | clue_002 | acknowledge | Wry, then sad | "He said no, he'd lent it to a better player." | 4 |
| Kabir | clue_007 | deflect | Defensive | "So I'd left. That helps me, doesn't it?" | 2 |
| Kabir | clue_014 | deflect | Angry | "Is a game of chess a crime? I was relieved to be sent away." | 3 |
| Kabir | clue_015 | acknowledge | Breaking | "I don't know who it is." | 4 |
| Kabir | clue_016 | acknowledge | Ashamed | "I came late to the dinner." | 3 |
| Nisha | clue_011 | acknowledge | Nervous | Names Neel and explains why he was presumed dead. | 4 |
| Nisha | clue_018 | acknowledge | Nervous | Explains that the knotted cord was Neel's exercise. | 4 |
| Nisha | clue_019 | deflect | Controlled | Acknowledges professional access to sedatives. | 3 |
| Nisha | clue_021 | acknowledge | Afraid | "They found his ring." | 4 |
| Nisha | clue_051 | acknowledge | Terrified | "That's Neel." | 9 |
| Rana | clue_022 | acknowledge | Uneasy | "Not before Wednesday." | 9 |
| Rana | clue_034 | acknowledge | Unhappy | Cites the matching cord and the calls before suspending Aarav. | 7 |
| Rana | clue_039 | no_recognition | Dismissive | "I held the door for him. He's always here." | 9 |
| D'Costa | clue_029 | deflect | Protective | "He played chess with the little ones." | 6 |
| D'Costa | clue_030 | conceal | Firm | "A donor who asked for privacy." | 6 |
| D'Costa | clue_031 | deflect | Tearful | "She draws. It helps." | 6 |
| Rathore | clue_027 | deflect | Guarded | "I was being careful with a witness." | 6 |
| Rathore | clue_030 | conceal | Silent | "An old man may give to an orphanage." | 6 |
| Rathore | clue_040 | conceal | Stricken | "You'd better sit down." | 8 |
| Rathore | clue_041 | acknowledge | Broken | "She rang you first, son. Four times... Take that cord off, there's a good boy." | 8 |
| Dutt | clue_009 | deflect | Interested | "I shouldn't chase it." | 2 |
| Dutt | clue_023 | deflect | Mild | "A friend of yours, I think?" | 4 |
| Dutt | clue_031 | deflect | Gentle, very attentive | "It's quite safe here. How old is she?" | 7 |
| Dutt | clue_034 | deflect | Helpful | "I'll give Inspector Rana the list." | 7 |
| Dutt | clue_022 | deflect | Unruffled | "I must have read it in Inspector Rana's file." | 7 |
| Dutt | clue_045 | deflect | Amused | "Grief makes loyal witnesses." | 9 |
| Dutt | clue_046 | deflect | Bored | "I sign into a great many places." | 9 |
| Dutt | clue_047 | deflect | Patient | "Clerks. I've written to them twice." | 9 |
| Dutt | clue_048 | deflect | Soothing | "A laboratory can make anything sound frightening. I only ever wanted you to sleep." | 9 |
| Dutt | clue_051 | acknowledge | Delighted | "She had a good eye, that girl." | 9 |

---

## 9. Who could have done it

| Suspect | Monday 9:45 pm | Anaya's murder | Ira's murder | Poison | Cord | Verdict |
|---|---|---|---|---|---|---|
| Anaya | On the phone | Victim | Dead | No | No | Cleared |
| Kabir | At the Meridian | No link | Not in the building | No | No | Cleared |
| Nisha | At home burning her records; Rishabh was alive when Kabir came after her | In custody | In custody | Yes | Knew of it | Cleared |
| Rana | No alibi given | On duty | In the building | No | No | No motive |
| D'Costa | At Lantern House | At Lantern House | At Lantern House | No | No | Cleared |
| Rathore | No alibi given | Nearby until 8:40 | In the building | No | Has one | Best false suspect |
| Aarav | With Ira | Arrived too late | Not in the building | No | Has one | Cleared by clue_045 |
| **Dutt** | **Alibi is false** | **Saw her name at 3:44** | **Signed in 6:31 to 7:05** | **Hospital, that day** | **Owns the spool** | **Guilty** |

---

## 10. Resolution

**Culprit:** `suspect_007`, Dr. Samar Dutt, who is Neel Bhasin.

| Motive ID | Text | Correct? |
|---|---|---|
| motive_protect_identity | To stop Rishabh revealing that he is Neel Bhasin, the Puppeteer | **Yes** |
| motive_break_aarav | To finish destroying the one man he could never control | **Yes** |
| motive_inheritance | A bitter dispute over the family inheritance | No |
| motive_bury_research | To bury a volunteer's death and Project Echo | No |
| motive_hide_child | To hide what happened to Tara | No |
| motive_past_romance | To keep a past romance secret | No |

**Essential clues:** clue_045 (the false alibi), clue_046 (the poison), clue_049 (the chimes), clue_051 (Nisha identifies the face on the visitor pass).

**Wrongful accusation endings**

| Accused | What follows |
|---|---|
| Kabir | The Meridian footage frees him. The next card arrives on time |
| Nisha | She is in a cell when the next victim dies |
| Rathore | He is arrested and cannot reach Lantern House. The letter is found too late |
| Rana, D'Costa or Anaya | Hours are lost, and Dutt gets to the balcony first |

**Shown in the debrief:** fact_011, fact_031, fact_044, fact_045, fact_046, fact_047, fact_048, fact_049, fact_050, fact_051.

**Final scene:** Lantern House, 6:45 am. The black king is opened.

---

## 11. Turning this into game data

**Fits the current format:** seven suspects, 51 facts, 53 clues, nine stages, reactions, motives and a single culprit.

**Status:** done. The game data follows the final story. When one changes, change the other two as well: story, case file, game data.

| Issue | How it was solved |
|---|---|
| Suspects had no stage limits | `suspect_availability` in `progression.json` says when each one is met, suspected, open to interview, and gone |
| Anaya and Rathore die | They cannot be questioned after stage 5 and stage 9 |
| One victim per case | Rishabh stays the victim; the others are told through clues, cards and the timeline |
| Dutt as therapist and suspect | He can be talked to from the start, and becomes a suspect at stage 7 |
| Only three portraits and mood sets | The four new suspects have moods and placeholder portraits. Real portraits are still needed |
