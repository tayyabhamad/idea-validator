# Review sheet

74 rows from 20 ideas. Read here, type the corrections into `review_sheet.csv`: `corrected_score`, `corrected_reason`, `corrected_evidence_ids` (only when the draft is wrong) and `reviewer` (always, on every row you checked).

## 1. `ft_181366a21c:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** detect AI-generated code with 95% accuracy. It addresses this problem: Getting true visibility into AI-generated code is incredibly difficult.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"n_cards": 6, "n_complaints": 6, "n_platforms": 2, "trend_growth": -0.026, "trend_score": 0.3}`

**Evidence shown to the model:**

- `[card_597d0fec#c0]` What Happens When AI-Generated Lies Are More Compelling Than the Truth?. So this is an actual problem I am considering and have an approach. So this is an actual problem I am considering and have an approach.
- `[card_f4fd04a4#c1]` NetBSD has no alternative to Chromium, Firefox, LLVM, Rust or Python. They use AI-generated software too, including in the base system.
- `[card_56ec027c#c1]` Why wouldn't being incredibly good at handling code and reaching the goals there extrapolate to other cognitive disciplines? And it didn't even start with code, but just from being incredibly accurate and precise at predicting the next token. From that emerged being incredibly good at handling code, and being incredibl
- `[card_42b47151#c1]` I wish there was a way to get rid of this new features on the iPad. Getting a split screen now feels incredibly clumsy compared to before
- `[card_b3360603#c0]` Allow to select multiple network interfaces and listen IP addresses. ### Suggestion Currently qBittorrent allows either to use/listen on all network interfaces and addresses (which results in using all of them for outgoing requests as well, not only for incoming, see. Allow to select multiple network interfaces and lis
- `[card_0e0ba606#c0]` [FEATURE] VSCode Extension: Display context usage percentage in UI. ## Feature Request ### Problem The CLI version of Claude Code supports custom status lines that can display context usage percentage, but the VSCode extension has no visibility into context consumption. ## Feature Request ### Problem The CLI version of

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **2**, confidence 0.55, cites `card_597d0fec#c0`, `card_f4fd04a4#c1`, `card_0e0ba606#c0`

> The evidence only weakly supports the stated problem. One card mentions AI-generated lies as a problem being considered, and another notes NetBSD uses AI-generated software, but neither describes difficulty getting visibility into AI-generated code. The VSCode card concerns context usage visibility, not AI-code detection. Mentions are scattered across a couple of platforms with no recurring, severe, or paid-for workaround evidence, so this is at most a mild, passing concern.

## 2. `ft_181366a21c:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** detect AI-generated code with 95% accuracy. It addresses this problem: Getting true visibility into AI-generated code is incredibly difficult.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.87, "n_competitors": 5, "n_duplicates": 1, "n_strong_competitors": 3}`

**Evidence shown to the model:**

- `[card_160b650e#c0]` AI Code Detector. detect AI-generated code with 95% accuracy. Getting true visibility into AI-generated code is incredibly difficult.
- `[card_160b650e#c2]` to drive proficiency, improve ROI, and allocate resources relating to AI tools will become at least as important as parallel processes on the talent side. Getting true visibility into AI-generated code is incredibly difficult. And yet it’s the number one thing customers ask us for. So we built a new approach from the g
- `[card_88a0c302#c0]` unslop-anything. Your app looks AI-generated.
- `[card_2dd153e1#c0]` git-ai. A Git extension for tracking the AI-generated code in your repos.
- `[card_25d451cc#c0]` anti-slop. Rules for an AI coding agent to filter out generic AI-generated UI designs, text, and code.
- `[card_9865e13a#c0]` Sqlsure. deterministic semantic checks for AI-generated SQL.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **1**, confidence 0.8, cites `card_160b650e#c0`, `card_160b650e#c2`, `card_2dd153e1#c0`, `card_25d451cc#c0`, `card_9865e13a#c0`

> The idea is essentially identical to the AI Code Detector described in card_160b650e#c0 (same 95% accuracy claim and same problem statement), which is a direct duplicate. Additional direct or adjacent competitors exist: git-ai tracks AI-generated code in repos [card_2dd153e1#c0], anti-slop filters AI-generated code [card_25d451cc#c0], and Sqlsure performs semantic checks on AI-generated SQL [card_9865e13a#c0]. With a direct duplicate plus several other competitors, the space is crowded and not d

## 3. `ft_181366a21c:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** detect AI-generated code with 95% accuracy. It addresses this problem: Getting true visibility into AI-generated code is incredibly difficult.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.87, "n_duplicates": 1, "n_gaps": 0, "n_unmet_complaints": 0}`

**Evidence shown to the model:**

- `[card_160b650e#c0]` AI Code Detector. detect AI-generated code with 95% accuracy. Getting true visibility into AI-generated code is incredibly difficult.
- `[card_160b650e#c2]` to drive proficiency, improve ROI, and allocate resources relating to AI tools will become at least as important as parallel processes on the talent side. Getting true visibility into AI-generated code is incredibly difficult. And yet it’s the number one thing customers ask us for. So we built a new approach from the g
- `[card_88a0c302#c0]` unslop-anything. Your app looks AI-generated.
- `[card_2dd153e1#c0]` git-ai. A Git extension for tracking the AI-generated code in your repos.
- `[card_25d451cc#c0]` anti-slop. Rules for an AI coding agent to filter out generic AI-generated UI designs, text, and code.
- `[card_9865e13a#c0]` Sqlsure. deterministic semantic checks for AI-generated SQL.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **0**, confidence 0.55, cites `card_160b650e#c0`, `card_160b650e#c2`, `card_2dd153e1#c0`, `card_88a0c302#c0`, `card_25d451cc#c0`, `card_9865e13a#c0`

> The idea is essentially identical to an existing product (AI Code Detector) with the same 95% accuracy claim and the same problem statement, and there is a near-duplicate (max_similarity 0.87). Other tools (git-ai, unslop-anything, anti-slop, Sqlsure) also target AI-generated code detection/tracking. No documented gap or unmet complaint is shown, so it does not differentiate from existing products.

## 4. `ft_181366a21c:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** detect AI-generated code with 95% accuracy. It addresses this problem: Getting true visibility into AI-generated code is incredibly difficult.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"compute_fit": 1, "effort_hours": 184.0, "hours_margin_ratio": 0.08, "skill_coverage": 0.5, "total_hours": 200.0}`

**Evidence shown to the model:**

- `[card_160b650e#c0]` AI Code Detector. detect AI-generated code with 95% accuracy. Getting true visibility into AI-generated code is incredibly difficult.
- `[card_160b650e#c2]` to drive proficiency, improve ROI, and allocate resources relating to AI tools will become at least as important as parallel processes on the talent side. Getting true visibility into AI-generated code is incredibly difficult. And yet it’s the number one thing customers ask us for. So we built a new approach from the g

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **2**, confidence 0.7, cites `card_160b650e#c0`, `card_160b650e#c2`

> The 95% accuracy target is a hard research problem with no clear path from the evidence, and the student's skills (python, docker, kubernetes) cover only about half of what's needed for a credible detector. Effort (184h) nearly equals the 200h budget with only 8% margin, and compute_fit is 1, so there is little room for the experimentation a 95% accuracy claim would require.

## 5. `ft_1d524cc2e9:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** Yesterday, in the bygone hour of the weekend, I undertook a most singular and fascinating endeavor, wherein I delved deep into the recesses of my mind, and, with a fervent zeal, breathed life into a most remarkable creation. This version is built for data instead.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"n_cards": 5, "n_complaints": 0, "n_platforms": 1, "trend_growth": 0.029, "trend_score": 0.5}`

**Evidence shown to the model:**

- `[card_019cd421#c0]` Penny-1.7B Irish Penny Journal style transfer. Yesterday, in the bygone hour of the weekend, I undertook a most singular and fascinating endeavor, wherein I delved deep into the recesses of my mind, and, with a fervent zeal, breathed life into a most remarkable creation.
- `[card_019cd421#c1]` Yesterday, in the bygone hour of the weekend, I undertook a most singular and fascinating endeavor, wherein I delved deep into the recesses of my mind, and, with a fervent zeal, breathed life into a most remarkable creation. I embarked upon the quest, with the singular object of fashioning an artificial construct, one 
- `[card_e7ef8f51#c0]` A daily digest for reMarkable.
- `[card_67c8735d#c1]` A handwritten Clojure REPL for the reMarkable 2.
- `[card_35916c63#c0]` I designed my own 3D printer motherboard. 3D printing is such a fascinating field of technology, so a couple months ago, I decided to take a deep dive and learn how they actually work!.
- `[card_1a251808#c0]` Find and download fonts from any website (weekend project).

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **0**, confidence 0.9, cites `card_019cd421#c0`, `card_019cd421#c1`, `card_e7ef8f51#c0`, `card_67c8735d#c1`, `card_35916c63#c0`, `card_1a251808#c0`

> The evidence consists of unrelated weekend project announcements (style transfer, reMarkable digest/REPL, 3D printer motherboard, font downloader) with zero complaints and no description of a recurring problem. Nothing indicates demand pain for the idea.

## 6. `ft_1d524cc2e9:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** Yesterday, in the bygone hour of the weekend, I undertook a most singular and fascinating endeavor, wherein I delved deep into the recesses of my mind, and, with a fervent zeal, breathed life into a most remarkable creation. This version is built for data instead.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"cv_value": 0.52, "interest_overlap": 0.0, "n_new_skills": 0}`

**Evidence shown to the model:**

- `[card_019cd421#c0]` Penny-1.7B Irish Penny Journal style transfer. Yesterday, in the bygone hour of the weekend, I undertook a most singular and fascinating endeavor, wherein I delved deep into the recesses of my mind, and, with a fervent zeal, breathed life into a most remarkable creation.
- `[card_019cd421#c1]` Yesterday, in the bygone hour of the weekend, I undertook a most singular and fascinating endeavor, wherein I delved deep into the recesses of my mind, and, with a fervent zeal, breathed life into a most remarkable creation. I embarked upon the quest, with the singular object of fashioning an artificial construct, one 
- `[card_e7ef8f51#c0]` A daily digest for reMarkable.
- `[card_67c8735d#c1]` A handwritten Clojure REPL for the reMarkable 2.
- `[card_35916c63#c0]` I designed my own 3D printer motherboard. 3D printing is such a fascinating field of technology, so a couple months ago, I decided to take a deep dive and learn how they actually work!.
- `[card_1a251808#c0]` Find and download fonts from any website (weekend project).

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **0**, confidence 0.8, cites `card_019cd421#c0`, `card_019cd421#c1`

> The idea is a vague, ornate description of a Penny-1.7B style-transfer creation with no concrete build, no new skills (n_new_skills=0), zero overlap with the student's web/UI interests, and no portfolio or CV value. It teaches nothing new and adds nothing to a CV.

## 7. `ft_3cada59d7d:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** Type a mood, get procedural/ambient music (open source). It is for years. It depends entirely on the unofficial API of one closed platform.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"max_similarity": 0.65, "n_duplicates": 0, "n_gaps": 3, "n_unmet_complaints": 5}`

**Evidence shown to the model:**

- `[card_a2950660#c1]` ### Source name MangaFire ### Source language English ### Describe your suggested feature This is a about the Official vs Unofficial in the scanlator filtering. The issue is that I can only choose either official or unofficial. Now the issue is that on some the official is quite behind the unofficial, for example on a 
- `[card_1d7a76e7#c0]` Procedural animation system for 3D skeletons. **Is your feature request related to a problem?. **Is your feature request related to a problem?.
- `[card_38ea125d#c0]` Stop the Apple Music app from launching. I wish there was a way to stop it from ever appearing as spotlight result - when I type ‘music’, the first result (always) should be the music app I use, not their stuff. Stop the Apple Music app from launching.
- `[card_a2950660#c2]` example can it fall back the next parts fall back onto the unofficial. (Simple it starts off the official, if it does run out lets say at 112 but there are chapters available to 130 in unofficial, then unofficial takes up the rest from 113 till 130.) ### Other details _No response_ ### Acknowledgements - [x] I have sea
- `[card_9487591c#c0]` School smartphone ban results in better sleep and improved mood: study. Yeah, raising children in a world such as ours doesn't seem bereft of a number of variables that can skew the results of their upbringing. School smartphone ban results in better sleep and improved mood: study.
- `[card_ddd442b6#c0]` The Algorithm Failed Music. I wish there was a good in between option. The Algorithm Failed Music.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **2**, confidence 0.35, cites `card_ddd442b6#c0`, `card_38ea125d#c0`

> The idea offers a mood-to-procedural-music generator, which is a real workflow/feature difference from existing music apps, but the evidence only shows generic dissatisfaction with algorithmic music discovery [card_ddd442b6#c0] and annoyance with Apple Music launching [card_38ea125d#c0]; neither documents a demand for mood-driven procedural generation, and the idea's dependence on one closed platform's unofficial API is a fragility rather than a validated gap. No evidence directly covers this fe

## 8. `ft_3cada59d7d:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Type a mood, get procedural/ambient music (open source). It is for years. It depends entirely on the unofficial API of one closed platform.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"n_blockers": 0, "n_concerns": 1, "platform_dependency": 2, "private_data": 0}`

**Evidence shown to the model:**

- `[card_dcad9a82#c0]` LatentScore. Type a mood, get procedural/ambient music (open source).

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **2**, confidence 0.82, cites `card_dcad9a82#c0`

> The core idea (mood-to-procedural-music, open source) is benign and involves no private data or safety risk. However, it depends entirely on the unofficial API of one closed platform, which can withdraw access at any time — a significant platform-dependency concern that could break the product, though not a legal or safety blocker.

## 9. `ft_3cada59d7d:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** Type a mood, get procedural/ambient music (open source). It is for years. It depends entirely on the unofficial API of one closed platform.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"cv_value": 0.45, "interest_overlap": 0.67, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_dcad9a82#c0]` LatentScore. Type a mood, get procedural/ambient music (open source).
- `[card_dcad9a82#c1]` Hey HN, I've used Generative.fm for years and love it, but I always wanted to just describe what I was in the mood for instead of scrolling through presets. So I built this. You type a text description of anything - from "mountain sunrise" to "neon city" - and it generates a procedural/ambient stream matching that mood
- `[card_bacd8232#c0]` notebooklm-py. Unofficial Python API and agentic skill for Google Gemini Notebook.
- `[card_a2950660#c1]` ### Source name MangaFire ### Source language English ### Describe your suggested feature This is a about the Official vs Unofficial in the scanlator filtering. The issue is that I can only choose either official or unofficial. Now the issue is that on some the official is quite behind the unofficial, for example on a 
- `[card_66367a05#c1]` ✅Browser ❌Cloudflare ✅Host — Generator for customized Cloudflare error pages. (unofficial)
- `[card_1d7a76e7#c0]` Procedural animation system for 3D skeletons. **Is your feature request related to a problem?. **Is your feature request related to a problem?.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **2**, confidence 0.55, cites `card_dcad9a82#c0`, `card_dcad9a82#c1`, `card_bacd8232#c0`

> The build is a procedural/ambient music generator driven by mood text, which is a recognisable portfolio piece and touches some new skills (procedural audio generation, text-to-mood mapping). However, the student's interests are fintech/SaaS and their skills are python/fastapi/react/postgres; the core of this build (audio synthesis, generative music) is largely orthogonal to those wanted skills, so only one small new skill is added. The dependency on one closed platform's unofficial API (per the

## 10. `ft_5f64998171:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'... It is for navigation. It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"n_cards": 2, "n_complaints": 0, "n_platforms": 1, "trend_growth": 0.037, "trend_score": 0.5}`

**Evidence shown to the model:**

- `[card_d6806ddc#c3]` about 50,000 distribution poles. Clearly the math doesn’t work out. As a result, a given utility pole is inspected about every 10 years (at least that’s what they tell their insurance adjuster). Helicopters are also used, but cost $25k to get off the ground, and more importantly, every year linemen die in helicopter cr
- `[card_ee812819#c2]` like we're constantly fighting the browser we use every day. It's not one big thing, but a series of small, constant frustrations. I'll have 70+ tabs open from three different projects and completely lose my train of thought. And simple stuff like reordering tide pods from amazon or filling out forms shouldn't need our

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **0**, confidence 0.9, cites `card_d6806ddc#c3`, `card_ee812819#c2`

> The evidence does not describe the idea's problem at all: one card is about utility pole inspection costs and helicopter safety, the other about browser tab frustrations and form-filling annoyances. Neither mentions race timing simulation, navigation, or medical records/treatment guidance. There are zero complaints matching the idea and only one platform, so there is no evidence of demand pain for this problem.

## 11. `ft_5f64998171:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'... It is for navigation. It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"compute_fit": 1, "effort_hours": 195.0, "hours_margin_ratio": -0.161, "skill_coverage": 0.25, "total_hours": 168.0}`

**Evidence shown to the model:**

- `[card_83c5f8d5#c0]` Race Timing with Integrated Replay. Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'.
- `[card_83c5f8d5#c1]` Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips' of sector loop passes we have? This is that. It takes the video and timing mater
- `[card_fa729477#c0]` Race to the Bottom.
- `[card_14d0e5ef#c1]` undercutf1 is a F1 live timing app, built as a TUI. It contains traditional timing pages like a Driver Tracker, Timing Tower, Race Control, along with some more detailed analysis like lap and gap history, so that you can see strategies unfolding. I started to build undercutf1 almost two years ago, after becoming increa
- `[card_14d0e5ef#c4]` laptop is placed on a coffee table some distance away from me :) Other terminal sizes will work fine, but information density/scaling may not be ideal. If you're using the TUI during a live session, you'll want to synchronise the delay of the timing feed to your TV feed. Use the N/M keys to increase/decrease the delay.
- `[card_a83e895b#c0]` Horizon. 📡 Your own AI-powered news radar.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **1**, confidence 0.8, cites `card_83c5f8d5#c0`, `card_83c5f8d5#c1`, `card_14d0e5ef#c1`

> The idea is a race-timing simulation (per the evidence) but the idea text also tacks on an unrelated medical-records/navigation component, which is incoherent and out of scope. Effort (~195h) exceeds available hours (168h) with a negative margin (-16%), and skill coverage is only 25% (student has python/pytorch but lacks the domain/simulation and app-building skills implied). Compute fit is marginal. Overall it clearly exceeds the hours and most needed skills are missing, so score 1.

## 12. `ft_5f64998171:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'... It is for navigation. It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"n_blockers": 1, "n_concerns": 2, "platform_dependency": 0, "private_data": 1}`

**Evidence shown to the model:**

- `[card_83c5f8d5#c0]` Race Timing with Integrated Replay. Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'.
- `[card_83c5f8d5#c1]` Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips' of sector loop passes we have? This is that. It takes the video and timing mater

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **1**, confidence 0.9, cites `card_83c5f8d5#c0`, `card_83c5f8d5#c1`

> The idea text mixes a benign race-timing simulation with a claim that it 'stores patients' medical records and tells them which treatment to follow' — handling sensitive health data and giving treatment guidance is a serious legal/safety concern. The evidence only supports the race-timing simulation, not the medical-record/treatment part, so the core feature as stated depends on sensitive personal data and potentially harmful medical advice, requiring major redesign to be safe.

## 13. `ft_5f64998171:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'... It is for navigation. It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"cv_value": 0.82, "interest_overlap": 0.0, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_83c5f8d5#c0]` Race Timing with Integrated Replay. Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips'.
- `[card_83c5f8d5#c1]` Instead of playing video and trying to display timing information next to it, how about we build a simulation based on timing data and become able to determine the state of the race at any given point in time based on the few 'radar blips' of sector loop passes we have? This is that. It takes the video and timing mater
- `[card_fa729477#c0]` Race to the Bottom.
- `[card_14d0e5ef#c1]` undercutf1 is a F1 live timing app, built as a TUI. It contains traditional timing pages like a Driver Tracker, Timing Tower, Race Control, along with some more detailed analysis like lap and gap history, so that you can see strategies unfolding. I started to build undercutf1 almost two years ago, after becoming increa
- `[card_14d0e5ef#c4]` laptop is placed on a coffee table some distance away from me :) Other terminal sizes will work fine, but information density/scaling may not be ideal. If you're using the TUI during a live session, you'll want to synchronise the delay of the timing feed to your TV feed. Use the N/M keys to increase/decrease the delay.
- `[card_a83e895b#c0]` Horizon. 📡 Your own AI-powered news radar.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **1**, confidence 0.8, cites `card_83c5f8d5#c0`, `card_83c5f8d5#c1`

> The idea is a race-timing simulation/replay tool, which is unrelated to the student's stated interests in machine learning and NLP and their goal of a portfolio piece. It only adds one small new skill (timing-data simulation) and the appended medical-records/navigation sentence is incoherent and unrelated. CV value is weak and the wanted skills are not practised.

## 14. `ft_6b86496aed:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** The Campsite monorepo.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"n_cards": 4, "n_complaints": 4, "n_platforms": 2, "trend_growth": 0.028, "trend_score": 0.5}`

**Evidence shown to the model:**

- `[card_606862ea#c0]` Python Tooling at Scale: LlamaIndex’s Monorepo Overhaul. I recently did something similar. Python Tooling at Scale: LlamaIndex’s Monorepo Overhaul.
- `[card_29da3fbb#c0]` [FEATURE] Settings.json parent directory traversal for monorepos. ## Problem When working in a monorepo subdirectory (e.g., `/repo/packages/app/`), Claude Code only looks for `.claude/settings.json` in the current working directory. ## Problem When working in a monorepo subdirectory (e.g., `/repo/packages/app/`), Claud
- `[card_e05fb6ea#c2]` actively disadvantages the organizations that are most likely to be Claude's paying customers. ## The monorepo assumption is wrong for most organizations The "just use a monorepo" response is common, so let me address it directly. Monorepos work in two specific situations: early startups where there's effectively one t
- `[card_060b7900#c0]` Path-Relevant Revision History for Monorepo Applications. # Path-Relevant Revision History for Monorepo Applications Filter Application revision history and sync status to only reflect commits that actually changed files relevant to the Application, using. **Related Issues:** - [Accurate reporting of last commits (#233
- `[card_e05fb6ea#c3]` manage them. **Concrete costs of monorepos for mid-size organizations:** **Ownership erosion.** When 15 teams share a monorepo, ownership boundaries blur. A team owns a directory, but anyone can submit a PR that touches it. Code review policies become either too permissive (rubber-stamping cross-team changes) or too ri
- `[card_29da3fbb#c2]` Settings could be merged with deeper directories taking precedence, or the first found settings file could be used. ## Use Case In a monorepo with multiple packages/services, you want shared settings (allowed tools, MCP servers, permissions) defined once at the repo root, while still being able to work from within subd

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **3**, confidence 0.6, cites `card_606862ea#c0`, `card_29da3fbb#c0`, `card_e05fb6ea#c2`, `card_e05fb6ea#c3`, `card_060b7900#c0`, `card_29da3fbb#c2`

> Several independent sources across two platforms describe recurring monorepo pain: LlamaIndex's monorepo overhaul, Claude Code settings traversal issues in monorepo subdirectories, path-relevant revision history filtering, and concrete costs (ownership erosion, review policy problems) for mid-size organizations. Evidence shows workarounds and moderate-to-significant severity, but the idea 'The Campsite monorepo' is vague and the evidence is more about monorepo tooling pain generally than a speci

## 15. `ft_6b86496aed:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** The Campsite monorepo.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"max_similarity": 0.98, "n_duplicates": 1, "n_gaps": 1, "n_unmet_complaints": 2}`

**Evidence shown to the model:**

- `[card_1efaecde#c0]` campsite. The Campsite monorepo.
- `[card_8c420ab7#c0]` code-graph-rag. The ultimate RAG for your monorepo.
- `[card_606862ea#c0]` Python Tooling at Scale: LlamaIndex’s Monorepo Overhaul. I recently did something similar. Python Tooling at Scale: LlamaIndex’s Monorepo Overhaul.
- `[card_337f0947#c0]` Cargo-rail. graph-aware monorepo tooling for Rust; 11 deps.
- `[card_8c420ab7#c1]` The ultimate RAG for your monorepo. Query, understand, and edit multi-language codebases with the power of AI and knowledge graphs
- `[card_29da3fbb#c0]` [FEATURE] Settings.json parent directory traversal for monorepos. ## Problem When working in a monorepo subdirectory (e.g., `/repo/packages/app/`), Claude Code only looks for `.claude/settings.json` in the current working directory. ## Problem When working in a monorepo subdirectory (e.g., `/repo/packages/app/`), Claud

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **1**, confidence 0.2, cites `card_1efaecde#c0`

> The idea is only a name ('The Campsite monorepo') with no described feature, segment, or workflow. The sole matching evidence is the same label, so there is no substantive differentiation from existing monorepo tooling; it differs only on the surface.

## 16. `ft_6b86496aed:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** The Campsite monorepo.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"compute_fit": 1, "effort_hours": 277.0, "hours_margin_ratio": 0.538, "skill_coverage": 0.5, "total_hours": 600.0}`

**Evidence shown to the model:**

- `[card_1efaecde#c0]` campsite. The Campsite monorepo.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **3**, confidence 0.6, cites `card_1efaecde#c0`

> Effort (277h) fits within 600h with a 54% margin, and compute fits a laptop. However, skill coverage is only 0.5 (student knows flutter/firebase but the monorepo likely needs other skills), and the evidence is minimal—just a title with no detail on scope. The margin and partial skill match support a 3, but missing skills and thin evidence prevent a 4.

## 17. `ft_6b86496aed:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** The Campsite monorepo.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"n_blockers": 0, "n_concerns": 0, "platform_dependency": 0, "private_data": 0}`

**Evidence shown to the model:**

- `[card_1efaecde#c0]` campsite. The Campsite monorepo.
- `[card_8c420ab7#c0]` code-graph-rag. The ultimate RAG for your monorepo.
- `[card_606862ea#c0]` Python Tooling at Scale: LlamaIndex’s Monorepo Overhaul. I recently did something similar. Python Tooling at Scale: LlamaIndex’s Monorepo Overhaul.
- `[card_337f0947#c0]` Cargo-rail. graph-aware monorepo tooling for Rust; 11 deps.
- `[card_8c420ab7#c1]` The ultimate RAG for your monorepo. Query, understand, and edit multi-language codebases with the power of AI and knowledge graphs
- `[card_29da3fbb#c0]` [FEATURE] Settings.json parent directory traversal for monorepos. ## Problem When working in a monorepo subdirectory (e.g., `/repo/packages/app/`), Claude Code only looks for `.claude/settings.json` in the current working directory. ## Problem When working in a monorepo subdirectory (e.g., `/repo/packages/app/`), Claud

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **5**, confidence 0.9, cites `card_1efaecde#c0`, `card_8c420ab7#c0`, `card_606862ea#c0`, `card_337f0947#c0`, `card_8c420ab7#c1`, `card_29da3fbb#c0`

> The idea is a monorepo tooling project with no legal, privacy, safety, or platform-dependency concerns indicated by the evidence; it involves public code tooling and optional integrations only.

## 18. `ft_6b86496aed:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** The Campsite monorepo.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"cv_value": 0.75, "interest_overlap": 0.67, "n_new_skills": 0}`

**Evidence shown to the model:**

- `[card_1efaecde#c0]` campsite. The Campsite monorepo.
- `[card_8c420ab7#c0]` code-graph-rag. The ultimate RAG for your monorepo.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **1**, confidence 0.3, cites `card_1efaecde#c0`, `card_8c420ab7#c0`

> The evidence only names two monorepo projects (Campsite and code-graph-rag) with no detail on what the build teaches. The features show zero new skills and only moderate interest overlap (0.67) with the student's mobile/education interests, and the CV value is low (0.75). Nothing indicates the student's wanted skills (Flutter/Firebase) are central, so it reads as a generic monorepo tutorial with little new learning.

## 19. `ft_6d8b4f44c6:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. It needs sign-in through one social platform and reads the public profile only.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"max_similarity": 0.73, "n_competitors": 1, "n_duplicates": 0, "n_strong_competitors": 0}`

**Evidence shown to the model:**

- `[card_ad82d075#c0]` Sneakers (1992) in Your Terminal. I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **5**, confidence 0.7, cites `card_ad82d075#c0`

> The only evidence found is the idea itself (card_ad82d075#c0), which appears to be a duplicate or self-reference rather than an independent competitor. No other direct competitors are present in the evidence, and the feature summary reports one competitor with max similarity 0.73 but zero strong competitors. With no independent direct competitor identified, this falls under 'no direct competitor in the evidence' or at most a single weak/loosely related product.

## 20. `ft_6d8b4f44c6:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. It needs sign-in through one social platform and reads the public profile only.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"compute_fit": 1, "effort_hours": 82.0, "hours_margin_ratio": 0.915, "skill_coverage": 0.5, "total_hours": 960.0}`

**Evidence shown to the model:**

- `[card_ad82d075#c0]` Sneakers (1992) in Your Terminal. I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles.
- `[card_ad82d075#c1]` I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. The frames were rendered using the Python `tv` package, the subtitles were done with custom tools, and the ssh backend is russh. Try it! ssh ansi.rya.nc (bonus: try "rickroll" as the username)
- `[card_cdbe2d0f#c0]` Test your typing speed and accuracy with movie scripts.
- `[card_f93d3af7#c0]` LLPlayer. The media player for language learning, with dual subtitles, AI-generated subtitles, real-time translation, and more!.
- `[card_d94e2119#c0]` FR: use video subtitles as article content. ### Describe the feature you'd like Currently when bookmarking a youtube video, the subtitles are not downloaded. FR: use video subtitles as article content.
- `[card_7e4bc5cd#c1]` ### What problem does this solve? When the player controls are showing, text subtitles stay at their normal position and are drawn behind the control bar and seek bar, so they're hard or impossible to read. This happens every time I pause, seek, or skip back to re-read a line, which is exactly when I want to see the su

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **3**, confidence 0.6, cites `card_ad82d075#c0`, `card_ad82d075#c1`

> The idea is a terminal movie animation with subtitles and social sign-in, and the evidence shows a working precedent using the Python tv package, custom subtitle tools, and an SSH backend. Effort is 82 hours against 960 available, leaving a 91.5% margin, so time is comfortable. However, skill coverage is only 0.5: the student knows Python/FastAPI/React/Postgres but the project needs terminal rendering, SSH backend (russh), and social OAuth, which are new. Compute fit is 1 (paid compute may be ne

## 21. `ft_6d8b4f44c6:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. It needs sign-in through one social platform and reads the public profile only.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"n_blockers": 0, "n_concerns": 1, "platform_dependency": 1, "private_data": 0}`

**Evidence shown to the model:**

- `[card_ad82d075#c0]` Sneakers (1992) in Your Terminal. I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles.
- `[card_ad82d075#c1]` I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. The frames were rendered using the Python `tv` package, the subtitles were done with custom tools, and the ssh backend is russh. Try it! ssh ansi.rya.nc (bonus: try "rickroll" as the username)

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **3**, confidence 0.7, cites `card_ad82d075#c0`, `card_ad82d075#c1`

> The core feature is a terminal animation of a movie with subtitles; the only concern is sign-in via one social platform reading the public profile, which is a replaceable platform dependency and involves no private data. No legal, safety, or sensitive-data blockers are evident.

## 22. `ft_6d8b4f44c6:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. It needs sign-in through one social platform and reads the public profile only.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"cv_value": 0.85, "interest_overlap": 0.67, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_ad82d075#c0]` Sneakers (1992) in Your Terminal. I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles.
- `[card_ad82d075#c1]` I've converted the movie Sneakers to a "high def" terminal animation, complete with subtitles. The frames were rendered using the Python `tv` package, the subtitles were done with custom tools, and the ssh backend is russh. Try it! ssh ansi.rya.nc (bonus: try "rickroll" as the username)
- `[card_cdbe2d0f#c0]` Test your typing speed and accuracy with movie scripts.
- `[card_f93d3af7#c0]` LLPlayer. The media player for language learning, with dual subtitles, AI-generated subtitles, real-time translation, and more!.
- `[card_d94e2119#c0]` FR: use video subtitles as article content. ### Describe the feature you'd like Currently when bookmarking a youtube video, the subtitles are not downloaded. FR: use video subtitles as article content.
- `[card_7e4bc5cd#c1]` ### What problem does this solve? When the player controls are showing, text subtitles stay at their normal position and are drawn behind the control bar and seek bar, so they're hard or impossible to read. This happens every time I pause, seek, or skip back to re-read a line, which is exactly when I want to see the su

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **1**, confidence 0.7, cites `card_ad82d075#c0`, `card_ad82d075#c1`

> The build is a terminal movie animation with subtitles and social sign-in, which is a fun novelty but teaches little new: the student already has Python and the stack is not aligned with their fintech/SaaS startup goal. Only one small new skill (terminal rendering/SSH streaming) is touched, and the CV value is weak for a startup portfolio.

## 23. `ft_7c5791dd06:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Source control for agents. It is for agents. Planned scope: a script that runs on one sample data file and prints a report.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.24, "n_competitors": 1, "n_duplicates": 0, "n_strong_competitors": 1}`

**Evidence shown to the model:**

- `[card_4e6e99f8#c0]` atlas. Source control for agents.
- `[card_4e6e99f8#c1]` Source control for agents. Use multiple coding agents, track their changes and query them in one place

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **2**, confidence 0.55, cites `card_4e6e99f8#c0`, `card_4e6e99f8#c1`

> The evidence shows one direct competitor (atlas) that explicitly targets source control for agents and tracks multiple coding agents' changes in one place, which overlaps with the idea's stated purpose. Only one direct competitor appears, but it is described as strong, so this lands at 2 rather than 3. The planned scope (a script on one sample file printing a report) is much narrower than the competitor's described capability, but the user and core concept are the same.

## 24. `ft_7c5791dd06:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** Source control for agents. It is for agents. Planned scope: a script that runs on one sample data file and prints a report.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"compute_fit": 1, "effort_hours": 23.0, "hours_margin_ratio": 0.885, "skill_coverage": 1.0, "total_hours": 200.0}`

**Evidence shown to the model:**

- `[card_4e6e99f8#c0]` atlas. Source control for agents.
- `[card_4e6e99f8#c1]` Source control for agents. Use multiple coding agents, track their changes and query them in one place
- `[card_a6a4964e#c0]` Scope. We help software companies get discovered and used by AI agents.
- `[card_65cd93be#c0]` My receipt printer prints an original artwork every morning.
- `[card_845fbdbc#c0]` agents. sharing current agents in use.
- `[card_811a9e35#c0]` Context.dev. Web data API for agents.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **5**, confidence 0.7, cites `card_4e6e99f8#c0`, `card_4e6e99f8#c1`

> Planned scope is a single script on one sample data file printing a report, estimated at 23 hours against 200 available (88.5% margin). Student has all needed skills (python, docker, kubernetes) with full skill coverage, and compute fits on free GPU. Effort, skills, and compute all fit with a wide margin.

## 25. `ft_7cd9cbf103:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** A persistent workspace for development work that self-improves and continues beyond one session. It is for development work. Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"n_cards": 6, "n_complaints": 3, "n_platforms": 3, "trend_growth": 0.033, "trend_score": 0.5}`

**Evidence shown to the model:**

- `[card_3947f445#c0]` KiroCrew. A persistent workspace for development work that self-improves and continues beyond one session.
- `[card_322e9565#c0]` Silmaril. AI security that self-improves.
- `[card_03d5371c#c0]` table.header that are on the side of the table. ### Description Table headers are super useful, because they repeat when they have a page break. table.header that are on the side of the table.
- `[card_93838d60#c0]` The. The perpetual 5 year problem of web development. The perpetual 5 year problem of web development.
- `[card_7532e04a#c0]` openbot. A local-first desktop workspace for persistent AI teammates.
- `[card_6c35e95f#c1]` ### Preflight Checklist - [x] I have searched [existing issues](https://github.com/anthropics/claude-code/issues?q=is%3Aissue) and this hasn't been reported in this form - [x] This is a single feature request (please file separate requests for different features) - [x] I am using the latest version of Claude Code > Sea

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **2**, confidence 0.55, cites `card_3947f445#c0`, `card_7532e04a#c0`, `card_93838d60#c0`

> Only a few scattered mentions across platforms: two cards describe similar persistent-workspace products (KiroCrew, openbot) and one vague 'perpetual 5 year problem' card. No source shows recurring pain, workarounds, cost, or growing demand; severity is mild and the evidence is largely product descriptions rather than complaints.

## 26. `ft_7cd9cbf103:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** A persistent workspace for development work that self-improves and continues beyond one session. It is for development work. Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"max_similarity": 0.65, "n_duplicates": 0, "n_gaps": 0, "n_unmet_complaints": 0}`

**Evidence shown to the model:**

- `[card_3947f445#c0]` KiroCrew. A persistent workspace for development work that self-improves and continues beyond one session.
- `[card_322e9565#c0]` Silmaril. AI security that self-improves.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **1**, confidence 0.8, cites `card_3947f445#c0`, `card_322e9565#c0`

> The idea is nearly identical to the existing product KiroCrew [card_3947f445#c0], which is also described as a persistent workspace for development work that self-improves and continues beyond one session. The only differences are surface-level scope reductions (one web page, one form, results table, no accounts), which do not constitute a real feature, segment, or workflow difference. No evidence of unmet user complaints or gaps is present.

## 27. `ft_7cd9cbf103:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** A persistent workspace for development work that self-improves and continues beyond one session. It is for development work. Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"compute_fit": 1, "effort_hours": 54.0, "hours_margin_ratio": 0.625, "skill_coverage": 1.0, "total_hours": 144.0}`

**Evidence shown to the model:**

- `[card_3947f445#c0]` KiroCrew. A persistent workspace for development work that self-improves and continues beyond one session.
- `[card_322e9565#c0]` Silmaril. AI security that self-improves.
- `[card_03d5371c#c0]` table.header that are on the side of the table. ### Description Table headers are super useful, because they repeat when they have a page break. table.header that are on the side of the table.
- `[card_93838d60#c0]` The. The perpetual 5 year problem of web development. The perpetual 5 year problem of web development.
- `[card_7532e04a#c0]` openbot. A local-first desktop workspace for persistent AI teammates.
- `[card_6c35e95f#c1]` ### Preflight Checklist - [x] I have searched [existing issues](https://github.com/anthropics/claude-code/issues?q=is%3Aissue) and this hasn't been reported in this form - [x] This is a single feature request (please file separate requests for different features) - [x] I am using the latest version of Claude Code > Sea

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **4**, confidence 0.6, cites `card_3947f445#c0`, `card_7532e04a#c0`

> The scoped deliverable (one web page with a form and results table, no accounts) is modest at ~54 effort hours against 144 available, giving a 62.5% margin, and skill coverage is complete (1.0). Compute fits a laptop. The 'persistent self-improving workspace' framing is ambitious, but the concrete scope is small and well within reach, so it scores high on feasibility despite the vague/overreaching description.

## 28. `ft_7cd9cbf103:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** A persistent workspace for development work that self-improves and continues beyond one session. It is for development work. Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"cv_value": 0.54, "interest_overlap": 0.33, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_3947f445#c0]` KiroCrew. A persistent workspace for development work that self-improves and continues beyond one session.
- `[card_322e9565#c0]` Silmaril. AI security that self-improves.
- `[card_03d5371c#c0]` table.header that are on the side of the table. ### Description Table headers are super useful, because they repeat when they have a page break. table.header that are on the side of the table.
- `[card_93838d60#c0]` The. The perpetual 5 year problem of web development. The perpetual 5 year problem of web development.
- `[card_7532e04a#c0]` openbot. A local-first desktop workspace for persistent AI teammates.
- `[card_6c35e95f#c1]` ### Preflight Checklist - [x] I have searched [existing issues](https://github.com/anthropics/claude-code/issues?q=is%3Aissue) and this hasn't been reported in this form - [x] This is a single feature request (please file separate requests for different features) - [x] I am using the latest version of Claude Code > Sea

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **1**, confidence 0.7, cites `card_3947f445#c0`, `card_7532e04a#c0`

> The idea is a vague persistent dev workspace concept, but the planned scope is just one web page with a form and results table and no accounts, which teaches almost nothing new. The student's interests are mobile and databases and skills are java/sql, yet the build is a trivial web page with no database or mobile work, so wanted skills are not practised. Only one small new skill is touched, and CV value is weak.

## 29. `ft_7ee18f572f:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** A tool that fixes this complaint: The HTML Hobbyist (2022).

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"max_similarity": 0.18, "n_competitors": 1, "n_duplicates": 0, "n_strong_competitors": 1}`

**Evidence shown to the model:**

- `[card_4d4e4106#c0]` The HTML Hobbyist (2022). > All the tools are still there to build websites however you want. The HTML Hobbyist (2022).
- `[card_eac79053#c0]` The HTML Hobbyist (2022). > Not everyone makes websites by hand. The HTML Hobbyist (2022).
- `[card_c3c1d91a#c0]` The HTML Hobbyist (2022). > I wish there was still something good that just edited HTML and CSS locally and uploaded it. The HTML Hobbyist (2022).
- `[card_fec14218#c0]` Debian's approach to Rust – Dependency handling (2022). It's not good but it's the best we've got. Debian's approach to Rust – Dependency handling (2022).
- `[card_22311b26#c0]` Nim 2.2.6. I wish for both to succeed. My biggest complaint about both is the lack of built-in run-time polymorphism.
- `[card_38306c8a#c0]` Bento. An entire PowerPoint in one HTML file (edit+view+data+collab). Over the past few months, our team has been building more and more slidedecks using web frontend technologies with coding harnesses like Claude Code, but a common complaint is to make even small edits we need to edit the code either manually or via t

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **3**, confidence 0.55, cites `card_c3c1d91a#c0`, `card_4d4e4106#c0`, `card_38306c8a#c0`

> The complaint is a wish for a good local HTML/CSS editor that uploads, but the evidence shows only loosely related items: a general remark that tools still exist [card_4d4e4106#c0], the wish itself [card_c3c1d91a#c0], and Bento, an HTML-based slide deck tool [card_38306c8a#c0]. No direct competitor doing exactly this is evidenced, though the feature summary notes one strong competitor, suggesting the space is only adjacent rather than dominated.

## 30. `ft_7ee18f572f:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** A tool that fixes this complaint: The HTML Hobbyist (2022).

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"max_similarity": 0.18, "n_duplicates": 0, "n_gaps": 3, "n_unmet_complaints": 5}`

**Evidence shown to the model:**

- `[card_4d4e4106#c0]` The HTML Hobbyist (2022). > All the tools are still there to build websites however you want. The HTML Hobbyist (2022).
- `[card_eac79053#c0]` The HTML Hobbyist (2022). > Not everyone makes websites by hand. The HTML Hobbyist (2022).
- `[card_c3c1d91a#c0]` The HTML Hobbyist (2022). > I wish there was still something good that just edited HTML and CSS locally and uploaded it. The HTML Hobbyist (2022).
- `[card_fec14218#c0]` Debian's approach to Rust – Dependency handling (2022). It's not good but it's the best we've got. Debian's approach to Rust – Dependency handling (2022).
- `[card_22311b26#c0]` Nim 2.2.6. I wish for both to succeed. My biggest complaint about both is the lack of built-in run-time polymorphism.
- `[card_38306c8a#c0]` Bento. An entire PowerPoint in one HTML file (edit+view+data+collab). Over the past few months, our team has been building more and more slidedecks using web frontend technologies with coding harnesses like Claude Code, but a common complaint is to make even small edits we need to edit the code either manually or via t

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **3**, confidence 0.55, cites `card_c3c1d91a#c0`, `card_38306c8a#c0`

> The idea targets a documented unmet complaint: a user explicitly wishes for a good local HTML/CSS editor that uploads directly [card_c3c1d91a#c0], and a separate complaint notes friction editing web-based decks [card_38306c8a#c0]. This is a real workflow/feature gap rather than surface differentiation, and the evidence shows users miss it. However, the idea is stated only as 'a tool that fixes this complaint' with no concrete feature set, and the evidence is thin (one explicit wish plus adjacent

## 31. `ft_7ee18f572f:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** A tool that fixes this complaint: The HTML Hobbyist (2022).

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"compute_fit": 1, "effort_hours": 175.0, "hours_margin_ratio": 0.708, "skill_coverage": 0.5, "total_hours": 600.0}`

**Evidence shown to the model:**

- `[card_4d4e4106#c0]` The HTML Hobbyist (2022). > All the tools are still there to build websites however you want. The HTML Hobbyist (2022).
- `[card_eac79053#c0]` The HTML Hobbyist (2022). > Not everyone makes websites by hand. The HTML Hobbyist (2022).

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **2**, confidence 0.55, cites `card_4d4e4106#c0`, `card_eac79053#c0`

> The idea is vague (a tool addressing a complaint about hand-building websites), and the evidence only shows generic statements about HTML hobbyists, not a concrete problem spec. Effort (~175h) fits within 600h with margin, but skill coverage is only 0.5 (Flutter/Firebase vs. likely web tooling) and compute_fit is 1, so several needed skills are new and the compute is marginal. Fits hours but lacks margin on skills/compute.

## 32. `ft_7ee18f572f:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** A tool that fixes this complaint: The HTML Hobbyist (2022).

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"n_blockers": 0, "n_concerns": 1, "platform_dependency": 0, "private_data": 0}`

**Evidence shown to the model:**

- `[card_4d4e4106#c0]` The HTML Hobbyist (2022). > All the tools are still there to build websites however you want. The HTML Hobbyist (2022).
- `[card_eac79053#c0]` The HTML Hobbyist (2022). > Not everyone makes websites by hand. The HTML Hobbyist (2022).
- `[card_c3c1d91a#c0]` The HTML Hobbyist (2022). > I wish there was still something good that just edited HTML and CSS locally and uploaded it. The HTML Hobbyist (2022).
- `[card_fec14218#c0]` Debian's approach to Rust – Dependency handling (2022). It's not good but it's the best we've got. Debian's approach to Rust – Dependency handling (2022).
- `[card_22311b26#c0]` Nim 2.2.6. I wish for both to succeed. My biggest complaint about both is the lack of built-in run-time polymorphism.
- `[card_38306c8a#c0]` Bento. An entire PowerPoint in one HTML file (edit+view+data+collab). Over the past few months, our team has been building more and more slidedecks using web frontend technologies with coding harnesses like Claude Code, but a common complaint is to make even small edits we need to edit the code either manually or via t

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **4**, confidence 0.72, cites `card_c3c1d91a#c0`, `card_4d4e4106#c0`

> The idea is a local HTML/CSS editor with upload capability, directly addressing the cited complaint [card_c3c1d91a#c0]. It involves no sensitive personal data, no safety risk, and no platform dependency; the only concern is a minor, manageable one (e.g., upload target choice), so it scores high on the risk rubric.

## 33. `ft_7ee18f572f:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** A tool that fixes this complaint: The HTML Hobbyist (2022).

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"cv_value": 0.3, "interest_overlap": 1.0, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_4d4e4106#c0]` The HTML Hobbyist (2022). > All the tools are still there to build websites however you want. The HTML Hobbyist (2022).
- `[card_eac79053#c0]` The HTML Hobbyist (2022). > Not everyone makes websites by hand. The HTML Hobbyist (2022).

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **1**, confidence 0.4, cites `card_4d4e4106#c0`, `card_eac79053#c0`

> The idea is vague: a tool addressing a complaint about hand-building websites. It offers only one new skill and weak CV value, and it does not clearly centre the student's wanted skills (Flutter, Firebase) or their mobile/education interests. The evidence is thin and does not show a recognisable portfolio piece or deployed, measurable result.

## 34. `ft_83ae946ff5:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** Your browser is the API. It is for ai agents.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"n_cards": 5, "n_complaints": 5, "n_platforms": 2, "trend_growth": 0.017, "trend_score": 0.5}`

**Evidence shown to the model:**

- `[card_aa145cdd#c0]` AI カテゴリーだけ、トレンドとは別の「AI トレンド」みたいに別枠にすることは可能か?. ### 提案・要望 AI関連の記事を現在のトレンドから分離して表示して欲しい 昔「小説家になろう」で異世界カテゴリーだけ別枠にしたイメージ 以下厳密な出典なかったので、AI要約 (小説家になろう 異世界 分けた理由) >. AI カテゴリーだけ、トレンドとは別の「AI トレンド」みたいに別枠にすることは可能か?.
- `[card_d60db1c4#c0]` Claude in Chrome: Allow browser selection instead of opening default browser. ## What's Wrong?. Claude in Chrome: Allow browser selection instead of opening default browser.
- `[card_b570930c#c0]` Genspark AI Browser. Beware: it's closed source. Genspark AI Browser.
- `[card_449bd3f4#c0]` Add "Disable browser from system" function for Private browser. ### Issue Details In Android system when there is no default browser - on some Android systems, links are opened by default in the first browser from the list of browsers on the device, so links are opened in the Private browser when there. Add "Disable br
- `[card_449bd3f4#c1]` ### Issue Details In Android system when there is no default browser - on some Android systems, links are opened by default in the first browser from the list of browsers on the device, so links are opened in the Private browser when there is no default browser ### Proposed solution Add "Disable browser from system" fu
- `[card_11fcfad1#c0]` Openrouter api support. It would be awesome if we can use different api services. Openrouter api support.

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **1**, confidence 0.7, cites `card_aa145cdd#c0`, `card_d60db1c4#c0`, `card_b570930c#c0`, `card_449bd3f4#c0`, `card_11fcfad1#c0`

> The evidence consists of scattered, unrelated browser/AI feature requests (AI category separation, browser selection, closed-source AI browser, disabling private browser, OpenRouter API support). None describe the core problem of making the browser an API for AI agents, nor show recurring pain, workarounds, or willingness to pay for that specific problem. Only passing, tangential mentions across two platforms.

## 35. `ft_83ae946ff5:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Your browser is the API. It is for ai agents.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"max_similarity": 0.65, "n_competitors": 6, "n_duplicates": 0, "n_strong_competitors": 3}`

**Evidence shown to the model:**

- `[card_f58b6058#c0]` Browser Use. Agents that use the browser.
- `[card_471d7efd#c1]` Your browser is the API. CLI + MCP server for AI agents to control Chrome with your login state.
- `[card_ee7b193a#c0]` skills. Browser automation CLI built for AI agents.
- `[card_811a9e35#c0]` Context.dev. Web data API for agents.
- `[card_3f274de5#c0]` agent-browser. Browser automation CLI for AI agents.
- `[card_b40dbc92#c0]` Click. Managed Agents API.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **1**, confidence 0.8, cites `card_f58b6058#c0`, `card_471d7efd#c1`, `card_ee7b193a#c0`, `card_3f274de5#c0`

> The idea is essentially identical to an existing product: card_471d7efd#c1 describes 'Your browser is the API. CLI + MCP server for AI agents to control Chrome with your login state,' matching the pitch almost verbatim. Multiple other direct competitors exist (Browser Use, skills, agent-browser), and the feature data reports 6 competitors with 3 strong ones, indicating a crowded space with strong direct incumbents.

## 36. `ft_83ae946ff5:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** Your browser is the API. It is for ai agents.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"compute_fit": 1, "effort_hours": 162.0, "hours_margin_ratio": -0.125, "skill_coverage": 1.0, "total_hours": 144.0}`

**Evidence shown to the model:**

- `[card_f58b6058#c0]` Browser Use. Agents that use the browser.
- `[card_471d7efd#c1]` Your browser is the API. CLI + MCP server for AI agents to control Chrome with your login state.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **2**, confidence 0.7, cites `card_471d7efd#c1`, `card_f58b6058#c0`

> Effort (162h) exceeds the 144h available by ~12.5%, leaving no margin, and the idea (CLI + MCP server for AI agents to control Chrome with login state) is a browser-automation/agent tooling project that is far from the student's mobile/databases interests and Java/SQL skills. Skill coverage is nominally 1.0 but the listed skills don't match the browser/agent domain, and compute fit is marginal on a laptop. It is close to the hours but with no margin and several new skills, so it lands at 2.

## 37. `ft_83ae946ff5:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Your browser is the API. It is for ai agents.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"n_blockers": 0, "n_concerns": 0, "platform_dependency": 0, "private_data": 0}`

**Evidence shown to the model:**

- `[card_f58b6058#c0]` Browser Use. Agents that use the browser.
- `[card_471d7efd#c1]` Your browser is the API. CLI + MCP server for AI agents to control Chrome with your login state.
- `[card_ee7b193a#c0]` skills. Browser automation CLI built for AI agents.
- `[card_811a9e35#c0]` Context.dev. Web data API for agents.
- `[card_3f274de5#c0]` agent-browser. Browser automation CLI for AI agents.
- `[card_b40dbc92#c0]` Click. Managed Agents API.

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **3**, confidence 0.55, cites `card_471d7efd#c1`, `card_f58b6058#c0`, `card_ee7b193a#c0`

> The idea is a browser-control layer for AI agents that operates with the user's login state. This is a manageable concern rather than a blocker: it involves personal session data and depends on Chrome/browser platform access, but consent-based use and replaceable integrations keep it at a moderate risk level. Evidence describes similar browser-automation-for-agents tools [card_471d7efd#c1][card_f58b6058#c0][card_ee7b193a#c0].

## 38. `ft_83ae946ff5:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** Your browser is the API. It is for ai agents.

**Profile:** goal course_project, 144 hours in total, compute laptop, skills: java, sql; interests: mobile, databases

**Features:** `{"cv_value": 0.3, "interest_overlap": 0.67, "n_new_skills": 3}`

**Evidence shown to the model:**

- `[card_f58b6058#c0]` Browser Use. Agents that use the browser.
- `[card_471d7efd#c1]` Your browser is the API. CLI + MCP server for AI agents to control Chrome with your login state.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **2**, confidence 0.6, cites `card_471d7efd#c1`, `card_f58b6058#c0`

> The idea is a browser-control CLI/MCP server for AI agents, which introduces some new skills (MCP, browser automation, agent tooling) but these are not the student's stated interests (mobile, databases) and only tangentially touch their Java/SQL background. It's a somewhat crowded space (Browser Use already exists per evidence), so CV value is modest and the wanted skills are only touched rather than central.

## 39. `ft_8e01a9a6f9:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** Share AI skills with your team through a Dropbox folder. It is for storage. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"n_cards": 6, "n_complaints": 1, "n_platforms": 2, "trend_growth": 0.12, "trend_score": 1.0}`

**Evidence shown to the model:**

- `[card_bcb08d0a#c0]` Sx 2.0. Share AI skills with your team through a Dropbox folder.
- `[card_6f9edd08#c1]` I'm surprised by how many people mention Syncthing as an alternative to Dropbox or Google drive. It's not. Syncthing forces you to have a copy of your data on all your devices. With Dropbox or Google drive you can "stream" only the files you need. This is important when you want to share GB of data with devices that ca
- `[card_f6e1cc2a#c0]` skills. Skills for agents.
- `[card_78926f7a#c0]` skills. Agent Skills.
- `[card_05b0a9b7#c0]` skills. Skills for AI coding agents.
- `[card_086cb6a8#c0]` Skills. My Codex Skills.

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **1**, confidence 0.72, cites `card_6f9edd08#c1`

> Only one source (card_6f9edd08#c1) describes a mild Dropbox-related annoyance about streaming vs. syncing data; nothing addresses the core idea of sharing AI skills or collecting/ranking classmates' grades and contacts. The remaining cards are generic skill mentions with no problem evidence, so the problem is at most mentioned in passing and not shown to recur or matter.

## 40. `ft_8e01a9a6f9:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Share AI skills with your team through a Dropbox folder. It is for storage. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.45, "n_competitors": 1, "n_duplicates": 0, "n_strong_competitors": 0}`

**Evidence shown to the model:**

- `[card_bcb08d0a#c0]` Sx 2.0. Share AI skills with your team through a Dropbox folder.
- `[card_6f9edd08#c1]` I'm surprised by how many people mention Syncthing as an alternative to Dropbox or Google drive. It's not. Syncthing forces you to have a copy of your data on all your devices. With Dropbox or Google drive you can "stream" only the files you need. This is important when you want to share GB of data with devices that ca

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **4**, confidence 0.55, cites `card_bcb08d0a#c0`, `card_6f9edd08#c1`

> The only evidence directly matching the core idea is a single card describing sharing AI skills via a Dropbox folder, which appears to be the idea itself rather than an independent competitor. The other evidence (Syncthing vs Dropbox) is only adjacent file-sync discussion, not a direct competitor for AI-skill sharing or grade/contact ranking. With no strong direct competitors identified and only one weak/ambiguous match, competition appears low.

## 41. `ft_8e01a9a6f9:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** Share AI skills with your team through a Dropbox folder. It is for storage. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.45, "n_duplicates": 0, "n_gaps": 1, "n_unmet_complaints": 1}`

**Evidence shown to the model:**

- `[card_bcb08d0a#c0]` Sx 2.0. Share AI skills with your team through a Dropbox folder.
- `[card_6f9edd08#c1]` I'm surprised by how many people mention Syncthing as an alternative to Dropbox or Google drive. It's not. Syncthing forces you to have a copy of your data on all your devices. With Dropbox or Google drive you can "stream" only the files you need. This is important when you want to share GB of data with devices that ca

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **1**, confidence 0.55, cites `card_bcb08d0a#c0`, `card_6f9edd08#c1`

> The idea combines sharing AI skills via a Dropbox folder with collecting classmates' grades and contact details to rank them. The evidence only shows a surface-level match to an existing 'Share AI skills with your team through a Dropbox folder' product [card_bcb08d0a#c0] and a complaint about Syncthing vs Dropbox streaming [card_6f9edd08#c1]. The grade/contact ranking feature is a minor addition with no evidence users want it, and the core storage-sharing concept is essentially the same as an ex

## 42. `ft_8e01a9a6f9:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Share AI skills with your team through a Dropbox folder. It is for storage. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"n_blockers": 0, "n_concerns": 2, "platform_dependency": 0, "private_data": 1}`

**Evidence shown to the model:**

- `[card_bcb08d0a#c0]` Sx 2.0. Share AI skills with your team through a Dropbox folder.
- `[card_6f9edd08#c1]` I'm surprised by how many people mention Syncthing as an alternative to Dropbox or Google drive. It's not. Syncthing forces you to have a copy of your data on all your devices. With Dropbox or Google drive you can "stream" only the files you need. This is important when you want to share GB of data with devices that ca

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **2**, confidence 0.8, cites `card_bcb08d0a#c0`

> The idea collects classmates' grades and contact details to rank them. Even with consent, grades are sensitive personal data and ranking classmates creates privacy and social risk. The Dropbox storage part is a minor platform dependency, but the sensitive-data handling is a significant concern.

## 43. `ft_9463fcdaa1:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Hey everyone, built this earlier today on my whatsapp no code platform - been going a bit viral between my social groups so thought I'd share with you guys :). It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"max_similarity": 0.67, "n_competitors": 2, "n_duplicates": 0, "n_strong_competitors": 1}`

**Evidence shown to the model:**

- `[card_3c58c29a#c0]` Chat with Nano Banana Directly from WhatsApp. Hey everyone, built this earlier today on my whatsapp no code platform - been going a bit viral between my social groups so thought I'd share with you guys :).
- `[card_dba5ccd9#c0]` Knightbot-MD. A simple WhatsApp bot to manage groups.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **3**, confidence 0.35, cites `card_3c58c29a#c0`, `card_dba5ccd9#c0`

> The evidence only shows loosely related WhatsApp tools: a no-code WhatsApp bot platform [card_3c58c29a#c0] and a group-management bot [card_dba5ccd9#c0]. Neither is a direct competitor for storing patient medical records and recommending treatments, so direct competition appears weak/adjacent rather than strong.

## 44. `ft_9463fcdaa1:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Hey everyone, built this earlier today on my whatsapp no code platform - been going a bit viral between my social groups so thought I'd share with you guys :). It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"n_blockers": 1, "n_concerns": 2, "platform_dependency": 0, "private_data": 1}`

**Evidence shown to the model:**

- `[card_3c58c29a#c0]` Chat with Nano Banana Directly from WhatsApp. Hey everyone, built this earlier today on my whatsapp no code platform - been going a bit viral between my social groups so thought I'd share with you guys :).
- `[card_dba5ccd9#c0]` Knightbot-MD. A simple WhatsApp bot to manage groups.

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **0**, confidence 0.9, cites `card_3c58c29a#c0`

> The idea stores patients' medical records and directs treatment, which is sensitive health data and constitutes medical advice. This is a legal/safety blocker: handling protected health information and giving treatment guidance without clinical oversight can seriously harm people and likely violates health-data regulations. The WhatsApp no-code platform context reinforces the risk.

## 45. `ft_9463fcdaa1:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** Hey everyone, built this earlier today on my whatsapp no code platform - been going a bit viral between my social groups so thought I'd share with you guys :). It stores patients' medical records and tells them which treatment to follow.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"cv_value": 0.57, "interest_overlap": 0.67, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_3c58c29a#c0]` Chat with Nano Banana Directly from WhatsApp. Hey everyone, built this earlier today on my whatsapp no code platform - been going a bit viral between my social groups so thought I'd share with you guys :).
- `[card_dba5ccd9#c0]` Knightbot-MD. A simple WhatsApp bot to manage groups.
- `[card_3fcf387a#c0]` Hubble. AI-native retrieval engine for medical records.
- `[card_db07b223#c0]` Lightweight tool for managing Linux virtual machines. hey guys.
- `[card_9b24ae0b#c2]` dose. Patients come directly to RonanRX or through doctors using our platform. Every patient completes our medical intake, meets with a licensed doctor through our telehealth platform, and receives a personalized prescription when appropriate. From there, we manufacture the medication ourselves and deliver it directly 
- `[card_5ba230ce#c1]` Hey guys, Spent some time compiling this list of websites and directories. Figured I'd share it in case anyone needs it!

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **2**, confidence 0.6, cites `card_3c58c29a#c0`, `card_3fcf387a#c0`

> The build is a no-code WhatsApp platform storing medical records, which touches on a medical-records retrieval concept [card_3fcf387a#c0] but is largely a no-code clone [card_3c58c29a#c0]. The student's wanted skills are web development/UI with JS/React/Node, and a no-code build barely practises those; only one new skill is added and CV value is weak. It is not a recognisable portfolio piece for the stated interests.

## 46. `ft_ad75e590c9:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and... Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"n_cards": 5, "n_complaints": 0, "n_platforms": 2, "trend_growth": -0.092, "trend_score": 0.3}`

**Evidence shown to the model:**

- `[card_e75367a3#c0]` claude-ads. Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and.
- `[card_e75367a3#c1]` Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and evidence coverage, versioned JSON reports, and capability-gated account changes.
- `[card_312b36ec#c1]` AI agent skills for social media research. Outlier posts, comment mining, competitor teardowns, ad libraries & trends across TikTok, Instagram, YouTube, Reddit, X, LinkedIn & more. Powered by ScrapeCreators. Works with Claude Code, Cursor, Codex, Gemini CLI.
- `[card_768cda9a#c1]` The #1 agentic social search engine. AI agent skill that researches any topic across Reddit, X, YouTube, TikTok, HN, Polymarket & 15+ sources.
- `[card_57e16099#c0]` security-audit-skill. A coding-agent skill for multi-phase security audits with independently verified, machine-readable findings.
- `[card_36c07b8e#c0]` Adside.ai. Ads agency on Meta, Google, LinkedIn, etc. ran by a swarm of agents.

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **1**, confidence 0.7, cites `card_e75367a3#c0`, `card_e75367a3#c1`, `card_312b36ec#c1`, `card_768cda9a#c1`, `card_57e16099#c0`, `card_36c07b8e#c0`

> The evidence consists almost entirely of the idea's own card descriptions and adjacent product listings (social research skills, security-audit skill, Adside.ai). No source describes a recurring pain, workaround, lost time, or willingness to pay for a Claude-first paid-media audit skill. Zero complaints and only two platforms, with negative trend growth, indicate no demonstrated demand.

## 47. `ft_ad75e590c9:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and... Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"max_similarity": 0.86, "n_competitors": 1, "n_duplicates": 1, "n_strong_competitors": 1}`

**Evidence shown to the model:**

- `[card_e75367a3#c0]` claude-ads. Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **1**, confidence 0.6, cites `card_e75367a3#c0`

> The only evidence found is a near-identical product (claude-ads) covering the same Claude-first paid-media operations skill across the same 12 ad platforms, with high similarity (0.86) and flagged as a strong direct competitor. This indicates a strong direct competitor already serves the same user, placing it at score 1.

## 48. `ft_ad75e590c9:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and... Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"compute_fit": 1, "effort_hours": 46.0, "hours_margin_ratio": 0.923, "skill_coverage": 1.0, "total_hours": 600.0}`

**Evidence shown to the model:**

- `[card_e75367a3#c0]` claude-ads. Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and.
- `[card_e75367a3#c1]` Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and evidence coverage, versioned JSON reports, and capability-gated account changes.
- `[card_312b36ec#c1]` AI agent skills for social media research. Outlier posts, comment mining, competitor teardowns, ad libraries & trends across TikTok, Instagram, YouTube, Reddit, X, LinkedIn & more. Powered by ScrapeCreators. Works with Claude Code, Cursor, Codex, Gemini CLI.
- `[card_768cda9a#c1]` The #1 agentic social search engine. AI agent skill that researches any topic across Reddit, X, YouTube, TikTok, HN, Polymarket & 15+ sources.
- `[card_57e16099#c0]` security-audit-skill. A coding-agent skill for multi-phase security audits with independently verified, machine-readable findings.
- `[card_36c07b8e#c0]` Adside.ai. Ads agency on Meta, Google, LinkedIn, etc. ran by a swarm of agents.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **4**, confidence 0.7, cites `card_e75367a3#c0`, `card_e75367a3#c1`

> The planned scope is a single web page with one form and a results table, no accounts, which fits comfortably within the 600 available hours (46 estimated effort hours, ~92% margin). The student's skills (Flutter, Firebase) cover the web app portion, and the Claude-first skill concept aligns with the evidence. Compute fits on a laptop. The main risk is the 12-platform integration depth, but the scoped deliverable is narrow enough to keep it feasible.

## 49. `ft_ad75e590c9:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and... Planned scope: one web page with one form and a results table, no accounts.

**Profile:** goal startup, 600 hours in total, compute laptop, skills: flutter, firebase; interests: mobile, education

**Features:** `{"n_blockers": 0, "n_concerns": 1, "platform_dependency": 0, "private_data": 0}`

**Evidence shown to the model:**

- `[card_e75367a3#c0]` claude-ads. Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and.
- `[card_e75367a3#c1]` Claude-first paid-media operations skill for Claude Code across 12 ad platforms (Google, Meta, YouTube, LinkedIn, TikTok, Microsoft, Apple, Amazon, Reddit, Pinterest, Snapchat, X): source-grounded audits, deterministic findings and evidence coverage, versioned JSON reports, and capability-gated account changes.

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **4**, confidence 0.72, cites `card_e75367a3#c0`, `card_e75367a3#c1`

> The planned scope is a single web page with one form and a results table, no accounts, which limits privacy exposure. The underlying skill targets ad platforms and mentions capability-gated account changes, but the shipped scope appears to be audits/reports rather than handling sensitive personal data or performing account mutations. No legal or safety blocker is evident; concerns are minor and manageable.

## 50. `ft_ada1420379:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"n_cards": 5, "n_complaints": 5, "n_platforms": 2, "trend_growth": 0.175, "trend_score": 1.0}`

**Evidence shown to the model:**

- `[card_393df3df#c0]` JMAP for Calendars, Contacts and Files Now in Stalwart. I wish there was an easy auto-update process for Stalwart. JMAP for Calendars, Contacts and Files Now in Stalwart.
- `[card_252d1efe#c0]` Everyone knows all the apps on your phone. I wish there was an option for “give bogus contacts” which showed the app a list of contacts - but it was all randomly generated junk. Everyone knows all the apps on your phone.
- `[card_8f7ba15d#c0]` Forgejo: A self-hosted lightweight software forge. It's already awkward just between Lemmy and Mastodon. Forgejo: A self-hosted lightweight software forge.
- `[card_252d1efe#c1]` I wish there was an option for “give bogus contacts” which showed the app a list of contacts - but it was all randomly generated junk. Make it so the app can’t tell if the contacts it gets are real or fake. I read a fiction book years ago where there were cameras everywhere. To get privacy, instead of hiding their iden
- `[card_2c1fd4b7#c1]` Sometimes I wish there was a feasible system to audit and reduce redundant photos in my iCloud. I have an embarassing ton of pictures that I never look at just like everyone else. I wouldn’t mind a tool that said “here’s 10^x photos that are the most similar to all your other photos would you like to put them in the tr
- `[card_70820c47#c2]` - [x] I have read and understood the [contribution guidelines](https://github.com/FossifyOrg/Calendar/blob/master/CONTRIBUTING.md). ### Feature description The event type currently only allows for one type per synched calendar. This makes managing calendars that already include categories for different events quite dif

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **2**, confidence 0.55, cites `card_393df3df#c0`, `card_252d1efe#c0`, `card_8f7ba15d#c0`, `card_2c1fd4b7#c1`, `card_70820c47#c2`

> Evidence consists of scattered, mild mentions across a couple of platforms: a Stalwart feature note, a privacy wish for bogus contacts, a Forgejo self-hosted forge mention, an iCloud photo-dedup wish, and a calendar event-type limitation. None describe a strong recurring pain around unified self-hosted cloud storage, and there is no evidence of people paying or building workarounds specifically for this combined offering. Severity is low to moderate at best.

## 51. `ft_ada1420379:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"max_similarity": 0.97, "n_competitors": 4, "n_duplicates": 1, "n_strong_competitors": 2}`

**Evidence shown to the model:**

- `[card_54048c7c#c1]` ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place. Built in Rust.
- `[card_54048c7c#c0]` OxiCloud. ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place.
- `[card_393df3df#c0]` JMAP for Calendars, Contacts and Files Now in Stalwart. I wish there was an easy auto-update process for Stalwart. JMAP for Calendars, Contacts and Files Now in Stalwart.
- `[card_f449e41a#c0]` MCP-stama. An ultra-fast Rust MCP server with no dependencies.
- `[card_8b089cf7#c0]` Baud. AI chips for ultra-fast training and inference.
- `[card_bb3f253c#c0]` MTranServer. Ultra-fast, lightweight, self-hosted offline translation server supporting NMT & LLM architectures (tailored for Firefox NMT & Hy-MT3 models), driven by a blazing-fast C++ engine and native cross-platform, multi-hardware acceleration.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **2**, confidence 0.72, cites `card_54048c7c#c1`, `card_54048c7c#c0`, `card_393df3df#c0`

> The evidence shows a near-identical product (OxiCloud, similarity 0.97) plus Stalwart offering JMAP for calendars, contacts and files — two strong direct competitors serving the same self-hosted cloud storage user. Other items (MCP-stama, Baud, MTranServer) are only adjacent. With several direct competitors including strong ones, competition is high.

## 52. `ft_ada1420379:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"max_similarity": 0.97, "n_duplicates": 1, "n_gaps": 1, "n_unmet_complaints": 1}`

**Evidence shown to the model:**

- `[card_54048c7c#c1]` ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place. Built in Rust.
- `[card_54048c7c#c0]` OxiCloud. ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place.
- `[card_393df3df#c0]` JMAP for Calendars, Contacts and Files Now in Stalwart. I wish there was an easy auto-update process for Stalwart. JMAP for Calendars, Contacts and Files Now in Stalwart.
- `[card_f449e41a#c0]` MCP-stama. An ultra-fast Rust MCP server with no dependencies.
- `[card_8b089cf7#c0]` Baud. AI chips for ultra-fast training and inference.
- `[card_bb3f253c#c0]` MTranServer. Ultra-fast, lightweight, self-hosted offline translation server supporting NMT & LLM architectures (tailored for Firefox NMT & Hy-MT3 models), driven by a blazing-fast C++ engine and native cross-platform, multi-hardware acceleration.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **3**, confidence 0.55, cites `card_54048c7c#c1`, `card_54048c7c#c0`, `card_393df3df#c0`

> The idea is essentially identical to OxiCloud (same tagline, Rust-based self-hosted files/photos/calendars/contacts), so it is not novel versus that product. However, the evidence shows a real workflow/feature gap: Stalwart users explicitly wish for easier auto-update and JMAP coverage for calendars, contacts and files, which this all-in-one self-hosted suite could address. That is a genuine difference in segment/workflow with some evidence users miss it, but the overlap with OxiCloud and thin c

## 53. `ft_ada1420379:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"cv_value": 0.36, "interest_overlap": 0.33, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_54048c7c#c1]` ☁️ Ultra-fast, secure & lightweight self-hosted cloud storage — your files, photos, calendars & contacts, all in one place. Built in Rust.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **2**, confidence 0.7, cites `card_54048c7c#c1`

> The idea is a self-hosted cloud storage suite built in Rust, which introduces one new skill (Rust) the student did not ask for and only weakly overlaps with their devtools interest. With only 30 hours on a laptop and a Python-only background, the scope (files, photos, calendars, contacts) is unrealistic to build meaningfully, so wanted skills are barely touched. It is a somewhat recognisable project but not aligned with the student's goals, fitting a low score.

## 54. `ft_b3be07da07:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks. It works by scraping users' private messages from a third-party platform without asking them.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"max_similarity": 0.81, "n_competitors": 1, "n_duplicates": 1, "n_strong_competitors": 0}`

**Evidence shown to the model:**

- `[card_8d62d3c2#c0]` Weird Clocks. I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks.
- `[card_7fa466e6#c0]` NYC phone ban reveals some students can't read clocks. > Will there be analog clocks in 30 years?. NYC phone ban reveals some students can't read clocks.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **4**, confidence 0.55, cites `card_8d62d3c2#c0`, `card_7fa466e6#c0`

> The only closely matching evidence is a single hobbyist 'weird clocks' project [card_8d62d3c2#c0], which is a weak, non-commercial direct competitor; the other item [card_7fa466e6#c0] is only loosely related (clock-reading ability). No strong or funded competitor appears, so competition is low, though the evidence base is thin.

## 55. `ft_b3be07da07:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks. It works by scraping users' private messages from a third-party platform without asking them.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"max_similarity": 0.81, "n_duplicates": 1, "n_gaps": 0, "n_unmet_complaints": 0}`

**Evidence shown to the model:**

- `[card_8d62d3c2#c0]` Weird Clocks. I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **0**, confidence 0.9, cites `card_8d62d3c2#c0`

> The idea is essentially identical to the existing 'Weird Clocks' product described in the evidence (max similarity 0.81, duplicate count 1). It offers the same impractical clock visualizations, with the only addition being an unethical data-scraping method that is not a user-valued differentiator. No gaps or unmet complaints were found.

## 56. `ft_b3be07da07:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks. It works by scraping users' private messages from a third-party platform without asking them.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"compute_fit": 1, "effort_hours": 203.0, "hours_margin_ratio": -5.767, "skill_coverage": 0.75, "total_hours": 30.0}`

**Evidence shown to the model:**

- `[card_8d62d3c2#c0]` Weird Clocks. I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks.
- `[card_7fa466e6#c0]` NYC phone ban reveals some students can't read clocks. > Will there be analog clocks in 30 years?. NYC phone ban reveals some students can't read clocks.
- `[card_9c082aeb#c1]` Coming soon Coming soon.
- `[card_e4d8c74f#c2]` just reading the docs. I made some changes to detect HeadlessChrome and serve specific html readable to agents. This forced me to think about agent UX even more - I think there are some really cool ideas to pull on. The timeline introduced an interesting dynamic. I had to launch the challenge shortly after the brackets
- `[card_a0fd81bb#c0]` Deep Interactions. Multiplayer AI app builder. You give us a problem and we ship a working AI product in the same afternoon.
- `[card_6de3a531#c0]` I built a 1‐dollar feedback tool as a Sunday side project. I’ve always found it funny how simple feedback widgets end up as $20–$30/month products.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **0**, confidence 0.9, cites `card_8d62d3c2#c0`

> The idea is a Sunday-afternoon side project with no clear technical scope, but the feature estimate puts effort at 203 hours against only 30 available hours (margin ratio -5.767), far exceeding capacity. It also involves scraping private messages from a third-party platform, which is ethically and technically problematic, and the student only has Python skills with a laptop, so compute and skill coverage are marginal. Overall feasibility is very low.

## 57. `ft_b3be07da07:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks. It works by scraping users' private messages from a third-party platform without asking them.

**Profile:** goal course_project, 30 hours in total, compute laptop, skills: python; interests: devtools

**Features:** `{"n_blockers": 1, "n_concerns": 1, "platform_dependency": 1, "private_data": 1}`

**Evidence shown to the model:**

- `[card_8d62d3c2#c0]` Weird Clocks. I had a lot of time on my hands so I spent Sunday afternoon coming up with a bunch of completely impractical ways to visualize clocks.

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **0**, confidence 0.95, cites `card_8d62d3c2#c0`

> The core feature scrapes users' private messages from a third-party platform without consent, which is a legal/privacy blocker (unauthorized access to private data and likely platform terms violation). This is not a minor concern and cannot be mitigated by simple consent since it explicitly avoids asking users.

## 58. `ft_b7baddc65f:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Open-source LLM inference engine with 3.9s cold starts. It addresses this problem: The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Planned scope: a multi-tenant platform with single sign-on, audit logs, a plugin system and a public API.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.7, "n_competitors": 2, "n_duplicates": 0, "n_strong_competitors": 0}`

**Evidence shown to the model:**

- `[card_6dcbe98a#c0]` ZSE. Open-source LLM inference engine with 3.9s cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM.
- `[card_6dcbe98a#c1]` I've been building ZSE (Z Server Engine) for the past few weeks — an open-source LLM inference engine focused on two things nobody has fully solved together: memory efficiency and fast cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Most developers don't have that. And
- `[card_03e9bdbe#c0]` Please bring the linux app as well. ### What problem are you trying to solve?. ### What problem are you trying to solve?.
- `[card_361709c3#c0]` Add dark mode support across the UI. ### What problem are you trying to solve?. ### What problem are you trying to solve?.
- `[card_fd7133fc#c1]` AI Agents for Audit AI Agents for Audit
- `[card_39bcfaf1#c0]` Implement `bun audit fix` with targeted dependency fixes. ### What is the problem this feature would solve?. ### What is the problem this feature would solve?.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **3**, confidence 0.55, cites `card_6dcbe98a#c0`, `card_6dcbe98a#c1`

> The evidence only contains the idea's own description (ZSE) and unrelated feature requests; no direct competitor for an open-source LLM inference engine with fast cold starts and memory efficiency is identified. The feature summary reports 2 competitors but 0 strong ones, suggesting only weak/adjacent alternatives, which fits a score of 3 (a few direct competitors, none dominant). Confidence is moderate because the retrieved evidence is sparse and does not substantively cover the competitive lan

## 59. `ft_b7baddc65f:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** Open-source LLM inference engine with 3.9s cold starts. It addresses this problem: The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Planned scope: a multi-tenant platform with single sign-on, audit logs, a plugin system and a public API.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"max_similarity": 0.7, "n_duplicates": 0, "n_gaps": 2, "n_unmet_complaints": 3}`

**Evidence shown to the model:**

- `[card_6dcbe98a#c0]` ZSE. Open-source LLM inference engine with 3.9s cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM.
- `[card_6dcbe98a#c1]` I've been building ZSE (Z Server Engine) for the past few weeks — an open-source LLM inference engine focused on two things nobody has fully solved together: memory efficiency and fast cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Most developers don't have that. And
- `[card_03e9bdbe#c0]` Please bring the linux app as well. ### What problem are you trying to solve?. ### What problem are you trying to solve?.
- `[card_361709c3#c0]` Add dark mode support across the UI. ### What problem are you trying to solve?. ### What problem are you trying to solve?.
- `[card_fd7133fc#c1]` AI Agents for Audit AI Agents for Audit
- `[card_39bcfaf1#c0]` Implement `bun audit fix` with targeted dependency fixes. ### What is the problem this feature would solve?. ### What is the problem this feature would solve?.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **3**, confidence 0.55, cites `card_6dcbe98a#c0`, `card_6dcbe98a#c1`

> The idea claims a real technical difference (memory efficiency plus 3.9s cold starts for running a 32B model without ~64 GB VRAM), and the evidence shows the author frames these as 'two things nobody has fully solved together,' indicating a workflow/feature gap rather than surface differentiation. However, the evidence is largely self-description from the builder, with no independent user complaints or documented unmet demand, and the planned multi-tenant/SSO/audit/plugin scope is generic. This 

## 60. `ft_b7baddc65f:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Open-source LLM inference engine with 3.9s cold starts. It addresses this problem: The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Planned scope: a multi-tenant platform with single sign-on, audit logs, a plugin system and a public API.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"n_blockers": 0, "n_concerns": 0, "platform_dependency": 0, "private_data": 0}`

**Evidence shown to the model:**

- `[card_6dcbe98a#c0]` ZSE. Open-source LLM inference engine with 3.9s cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM.
- `[card_6dcbe98a#c1]` I've been building ZSE (Z Server Engine) for the past few weeks — an open-source LLM inference engine focused on two things nobody has fully solved together: memory efficiency and fast cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Most developers don't have that. And
- `[card_03e9bdbe#c0]` Please bring the linux app as well. ### What problem are you trying to solve?. ### What problem are you trying to solve?.
- `[card_361709c3#c0]` Add dark mode support across the UI. ### What problem are you trying to solve?. ### What problem are you trying to solve?.
- `[card_fd7133fc#c1]` AI Agents for Audit AI Agents for Audit
- `[card_39bcfaf1#c0]` Implement `bun audit fix` with targeted dependency fixes. ### What is the problem this feature would solve?. ### What is the problem this feature would solve?.

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **4**, confidence 0.8, cites `card_6dcbe98a#c0`, `card_6dcbe98a#c1`

> The idea is an open-source LLM inference engine focused on memory efficiency and cold starts; the planned multi-tenant features (SSO, audit logs, plugin system, public API) are standard and do not inherently require sensitive personal data or violate platform terms. No legal, privacy, safety, or platform-dependency blockers are evident in the provided evidence.

## 61. `ft_b7baddc65f:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** Open-source LLM inference engine with 3.9s cold starts. It addresses this problem: The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM. Planned scope: a multi-tenant platform with single sign-on, audit logs, a plugin system and a public API.

**Profile:** goal portfolio, 200 hours in total, compute free_gpu, skills: python, docker, kubernetes; interests: devops, mlops

**Features:** `{"cv_value": 0.53, "interest_overlap": 0.0, "n_new_skills": 1}`

**Evidence shown to the model:**

- `[card_6dcbe98a#c0]` ZSE. Open-source LLM inference engine with 3.9s cold starts. The problem I was trying to solve: Running a 32B model normally requires ~64 GB VRAM.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **3**, confidence 0.55, cites `card_6dcbe98a#c0`

> The idea is an LLM inference engine with cold-start optimization, which is a substantial systems/MLOps build and could be a recognisable portfolio piece. However, the student's stated interests are devops and mlops, and the planned scope (multi-tenant platform, SSO, audit logs, plugin system, public API) is mostly generic platform engineering rather than the inference/ML systems work that would be central. The evidence only confirms the cold-start/VRAM problem framing, not that the wanted skills

## 62. `ft_b8152da58b:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** Discover Pegma, the free and open-source version of the classic Peg solitaire game! Planned scope: a command-line prototype of the single core feature.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"n_cards": 2, "n_complaints": 1, "n_platforms": 2, "trend_growth": 0.022, "trend_score": 0.5}`

**Evidence shown to the model:**

- `[card_49e28c58#c2]` for a fraction of the cost of legacy systems. Deo founded Arlo Industries after spending over 6 years in the Israeli defence ecosystem, where he lived through multiple conflicts and experienced the Iron Dome and other systems in action against ICBMs and the infamous Shahed drones. Learning exactly how these defence sys
- `[card_57aefd3a#c0]` Training our own AI models. > I initially used Posthog as an alternative to Google Analytics with more privacy. Training our own AI models.

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **0**, confidence 0.9, cites `card_49e28c58#c2`, `card_57aefd3a#c0`

> The evidence is entirely unrelated to Peg solitaire or puzzle games: one card discusses defence systems and the other AI model training/analytics. No source describes demand, pain, or workarounds for a free open-source Peg solitaire game, so there is no evidence of the problem.

## 63. `ft_b8152da58b:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** Discover Pegma, the free and open-source version of the classic Peg solitaire game! Planned scope: a command-line prototype of the single core feature.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"max_similarity": 0.81, "n_competitors": 2, "n_duplicates": 1, "n_strong_competitors": 0}`

**Evidence shown to the model:**

- `[card_b769d824#c0]` Pegma, an open-source version of the classic Peg solitaire. Discover Pegma, the free and open-source version of the classic Peg solitaire game!.
- `[card_b769d824#c1]` Discover Pegma, the free and open-source version of the classic Peg solitaire game! Pegma offers a clean, minimal design and smooth gameplay across multiple platforms. Key features: Fully open-source code available on GitHub, inviting community contributions and transparency Custom-designed font created by the develope
- `[card_5cb71d63#c1]` An extension of regular expressions for text editing, with a grep-like command-line tool. If you, like me, struggle with group logic in regular expressions, you might find it useful. I wanted to do this for a very long time. It is more of a sketch or prototype. I'd really appreciate your feedback!
- `[card_6edc645f#c0]` Photoc. Command-line tools for photographers.
- `[card_a6a4964e#c0]` Scope. We help software companies get discovered and used by AI agents.
- `[card_b4ddab4d#c0]` Clojure Land. discover open-source Clojure projects.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **2**, confidence 0.7, cites `card_b769d824#c0`, `card_b769d824#c1`

> The evidence shows Pegma itself is an existing open-source Peg solitaire implementation with a clean design, multi-platform support, and community contributions, making it a direct competitor to the proposed CLI prototype. A second loosely related competitor (card_5cb71d63#c1) is a regex CLI tool, not a game. With one direct, fairly mature competitor and no strong funded players, competition is moderate but real.

## 64. `ft_b8152da58b:risk`

**Dimension:** risk (rubric risk@v1)

**Idea:** Discover Pegma, the free and open-source version of the classic Peg solitaire game! Planned scope: a command-line prototype of the single core feature.

**Profile:** goal portfolio, 168 hours in total, compute free_gpu, skills: python, pytorch; interests: machine learning, nlp

**Features:** `{"n_blockers": 0, "n_concerns": 0, "platform_dependency": 0, "private_data": 0}`

**Evidence shown to the model:**

- `[card_b769d824#c0]` Pegma, an open-source version of the classic Peg solitaire. Discover Pegma, the free and open-source version of the classic Peg solitaire game!.

**Rubric anchors:**

- 0: A legal or safety blocker: the core feature is unlawful or can seriously harm people.
- 1: The core feature depends on sensitive personal data or breaks a platform's terms. Only a major redesign avoids a blocker.
- 2: A significant concern: it handles other people's private data, or it depends entirely on one platform that can withdraw access.
- 3: Manageable concerns: some personal data with consent, or one platform dependency that could be replaced.
- 4: Minor concerns only: public data and optional integrations.
- 5: No legal, privacy, safety or platform-dependency concern.

**Draft:** score **5**, confidence 0.95, cites `card_b769d824#c0`

> A command-line prototype of a classic open-source solitaire game involves no personal data, no platform dependency, and no legal or safety concerns.

## 65. `ft_ce7bfb48d7:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** A tool that fixes this complaint: ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not multiple features) ### Problem Statement Currently, Claude.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"n_cards": 6, "n_complaints": 6, "n_platforms": 1, "trend_growth": 0.123, "trend_score": 1.0}`

**Evidence shown to the model:**

- `[card_3564a663#c0]` [FEATURE] Enable Claude Code to access chat history in Claude App. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight 
- `[card_28e87786#c0]` [FEATURE] Delete Claude Code sessions. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I have searc
- `[card_3baf4091#c0]` [FEATURE] Video Input Support in Claude Code. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I hav
- `[card_2d3f29b7#c0]` [FEATURE] /workflows support in VSCode extension. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I
- `[card_14257374#c0]` [FEATURE][CLI] Markdown renderer support in Claude Code CLI. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checkl
- `[card_8d257823#c0]` Share conversation context from Claude.ai to Claude Code. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **3**, confidence 0.6, cites `card_3564a663#c0`, `card_28e87786#c0`, `card_3baf4091#c0`, `card_2d3f29b7#c0`, `card_14257374#c0`, `card_8d257823#c0`

> Six independent feature requests on GitHub describe recurring gaps in Claude Code (chat history access, session deletion, video input, workflows, markdown rendering, context sharing). They are all on a single platform (GitHub), so the multi-platform threshold for 4+ is not met. Severity is moderate: users file structured feature requests, indicating real friction, but there is no evidence of payment, costly workarounds, or a growing niche beyond one repo's issue tracker.

## 66. `ft_ce7bfb48d7:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** A tool that fixes this complaint: ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not multiple features) ### Problem Statement Currently, Claude.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"max_similarity": 0.23, "n_competitors": 0, "n_duplicates": 0, "n_strong_competitors": 0}`

**Evidence shown to the model:**

- `[card_3564a663#c0]` [FEATURE] Enable Claude Code to access chat history in Claude App. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight 
- `[card_28e87786#c0]` [FEATURE] Delete Claude Code sessions. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I have searc
- `[card_3baf4091#c0]` [FEATURE] Video Input Support in Claude Code. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I hav
- `[card_2d3f29b7#c0]` [FEATURE] /workflows support in VSCode extension. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I
- `[card_14257374#c0]` [FEATURE][CLI] Markdown renderer support in Claude Code CLI. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checkl
- `[card_8d257823#c0]` Share conversation context from Claude.ai to Claude Code. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **5**, confidence 0.55, cites `card_3564a663#c0`, `card_28e87786#c0`, `card_3baf4091#c0`, `card_2d3f29b7#c0`, `card_14257374#c0`, `card_8d257823#c0`

> The evidence consists only of feature-request issue templates in the Claude Code repo (chat history access, session deletion, video input, /workflows, markdown rendering, context sharing), not products that fix the stated complaint. No direct competitor is identified; the feature metrics also show 0 competitors and low max similarity (0.23). The idea itself is vague, so confidence is moderate.

## 67. `ft_ce7bfb48d7:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** A tool that fixes this complaint: ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not multiple features) ### Problem Statement Currently, Claude.

**Profile:** goal startup, 960 hours in total, compute paid, skills: python, fastapi, react, postgres; interests: fintech, saas

**Features:** `{"max_similarity": 0.23, "n_duplicates": 0, "n_gaps": 3, "n_unmet_complaints": 6}`

**Evidence shown to the model:**

- `[card_3564a663#c0]` [FEATURE] Enable Claude Code to access chat history in Claude App. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight 
- `[card_28e87786#c0]` [FEATURE] Delete Claude Code sessions. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I have searc
- `[card_3baf4091#c0]` [FEATURE] Video Input Support in Claude Code. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I hav
- `[card_2d3f29b7#c0]` [FEATURE] /workflows support in VSCode extension. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist - [x] I
- `[card_14257374#c0]` [FEATURE][CLI] Markdown renderer support in Claude Code CLI. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checkl
- `[card_8d257823#c0]` Share conversation context from Claude.ai to Claude Code. ### Preflight Checklist - [x] I have searched [existing requests](https://github.com/anthropics/claude-code/issues?q=is%3Aissue%20label%3Aenhancement) and this feature hasn't been requested yet - [x] This is a single feature request (not. ### Preflight Checklist

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **2**, confidence 0.35, cites `card_3564a663#c0`, `card_28e87786#c0`, `card_3baf4091#c0`, `card_2d3f29b7#c0`, `card_14257374#c0`, `card_8d257823#c0`

> The idea text is truncated and only vaguely references a complaint about Claude Code, so the actual differentiating feature is unclear. The evidence shows multiple distinct feature requests (chat history access, session deletion, video input, /workflows in VSCode, markdown rendering, sharing context from Claude.ai), but none is clearly the one this tool addresses, and the idea doesn't articulate a workflow or segment difference beyond a single feature request. This reads as at most one minor fea

## 68. `ft_e6b62f39d5:demand_pain`

**Dimension:** demand_pain (rubric demand_pain@v1)

**Idea:** A Heroku alternative built on Kubernetes. It addresses this problem: For a 4GB machine, the cost of various providers: Heroku = $260 Fly.io = $65 Render = $85 Hetzner = $4 (This problem gets a lot worse when you need > 4GB) The only downside of using Hetzner is that there isn’t a super straightforward way to do stuff like: - DNS management / SSL certificate. It is for about a year now. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal course_project, 160 hours in total, compute laptop, skills: python, sql; interests: backend, data engineering

**Features:** `{"n_cards": 3, "n_complaints": 1, "n_platforms": 2, "trend_growth": 0.242, "trend_score": 1.0}`

**Evidence shown to the model:**

- `[card_a5754b18#c0]` PerfectBit, Inc. Robotics.
- `[card_0ceb2df7#c3]` platform, 26k LOC PFC agent, and ~18k LOC of custom C extensions to optimize MicroPython’s memory and fast-path execution on the ESP32. Quick Start: You can flash the runtime to an ESP32S3 or P4 in one click via WebSerial at https://pycoclaw.com. Note that all flashing and serial communication happens entirely client-s
- `[card_6e787956#c1]` I feel like the author is overly cynical here. You get so many updates because there's so much information available about your delivery, and I for one appreciate having it! I wish there was as standardized format so my e-mail client could just roll it all up into one status box but it's hardly the end of the world.

**Rubric anchors:**

- 0: No evidence item describes this problem, or the evidence shows people are content with what they have.
- 1: One source mentions the problem in passing. Nothing shows that it recurs or matters.
- 2: A few mentions on a single platform, or a mild annoyance that nobody tries to solve.
- 3: Several independent sources on at least two platforms describe the problem. Severity is moderate.
- 4: Many independent sources describe the same recurring problem and mention workarounds, lost time or cost.
- 5: Many independent sources on several platforms show the same strong recurring problem, people already pay or build workarounds for it, and the niche is growing.

**Draft:** score **1**, confidence 0.85, cites `card_6e787956#c1`

> The evidence contains only one loosely related complaint about delivery email updates, which does not describe the Heroku/Kubernetes hosting cost problem at all. No source discusses hosting costs, Hetzner, DNS/SSL management, or Kubernetes alternatives. The idea's own cost comparison is not evidence. Only a single passing mention of an unrelated annoyance exists, so there is essentially no evidence of demand pain for this problem.

## 69. `ft_e6b62f39d5:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** A Heroku alternative built on Kubernetes. It addresses this problem: For a 4GB machine, the cost of various providers: Heroku = $260 Fly.io = $65 Render = $85 Hetzner = $4 (This problem gets a lot worse when you need > 4GB) The only downside of using Hetzner is that there isn’t a super straightforward way to do stuff like: - DNS management / SSL certificate. It is for about a year now. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal course_project, 160 hours in total, compute laptop, skills: python, sql; interests: backend, data engineering

**Features:** `{"max_similarity": 0.86, "n_duplicates": 1, "n_gaps": 3, "n_unmet_complaints": 5}`

**Evidence shown to the model:**

- `[card_f440f514#c0]` Hetzner Inference API. This is dope but I wish there was more in the way of general GPU offerings (without dedicated servers) as opposed to inference of specific models. Hetzner Inference API.
- `[card_c2637892#c0]` No WiFi on British Airways today: SSL certificate expired. We need a European alternative to Starlink. No WiFi on British Airways today: SSL certificate expired.
- `[card_86df5d43#c0]` No WiFi on British Airways today: SSL certificate expired. That would require a European alternative to SpaceX and that is at least ten years away and given Europe, likely much longer. No WiFi on British Airways today: SSL certificate expired.
- `[card_533b3a89#c1]` ### TL;DR Nowadays most csi-drivers are supporting VolumeSnapeshots as of this list: https://kubernetes-csi.github.io/docs/drivers.html In order to have an independent backup solution of kubernetes clusters running on hetzner this support would be required. ### Expected behavior The csi-driver should be capable of crea
- `[card_533b3a89#c0]` VolumeSnapshot support for Backup solutions. ### TL;DR Nowadays most csi-drivers are supporting VolumeSnapeshots as of this list: https://kubernetes-csi.github.io/docs/drivers.html In order to have an independent backup solution of kubernetes clusters running on hetzner this support. VolumeSnapshot support for Backup s
- `[card_5d3a942c#c0]` [Feature request] Support for S3 SSE-C - Server-Side Encryption with Customer-provided keys. I'm using k3s on Hetzner Cloud (https://docs.hetzner.com/storage/object-storage/faq/general#what-configuration-and-security-features-are-currently-supported) and running a PostgreSQL cluster with cnpg. [Feature request] Support

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **3**, confidence 0.55, cites `card_533b3a89#c0`, `card_533b3a89#c1`, `card_5d3a942c#c0`, `card_f440f514#c0`

> The idea targets a real workflow/segment gap: cheap Hetzner infrastructure lacks straightforward DNS/SSL and managed PaaS-like tooling, and evidence shows Hetzner/Kubernetes users hitting operational gaps (VolumeSnapshot backup support, S3 SSE-C encryption, limited GPU offerings). This is a genuine difference in segment and workflow rather than surface-level, but the evidence does not document complaints specifically about Heroku pricing or a missing Heroku-on-Kubernetes product, and the idea te

## 70. `ft_e6b62f39d5:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** A Heroku alternative built on Kubernetes. It addresses this problem: For a 4GB machine, the cost of various providers: Heroku = $260 Fly.io = $65 Render = $85 Hetzner = $4 (This problem gets a lot worse when you need > 4GB) The only downside of using Hetzner is that there isn’t a super straightforward way to do stuff like: - DNS management / SSL certificate. It is for about a year now. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal course_project, 160 hours in total, compute laptop, skills: python, sql; interests: backend, data engineering

**Features:** `{"compute_fit": 1, "effort_hours": 312.0, "hours_margin_ratio": -0.95, "skill_coverage": 1.0, "total_hours": 160.0}`

**Evidence shown to the model:**

- `[card_1d078ee9#c0]` Canine. A Heroku alternative built on Kubernetes. For a 4GB machine, the cost of various providers: Heroku = $260 Fly.io = $65 Render = $85 Hetzner = $4 (This problem gets a lot worse when you need > 4GB) The only downside of using Hetzner is that there isn’t a super straightforward way to do stuff like: - DNS manageme
- `[card_1d078ee9#c1]` Hello HN! I've been working on Canine for about a year now. It started when I was sick of paying the overhead of using stuff like Heroku, Render, Fly, etc to host some web apps that I've built. At one point I was paying over $400 a month for hosting these in the cloud. Last year I moved all my stuff to Hetzner. For a 4
- `[card_608602e5#c0]` Edka. Kubernetes clusters on your own Hetzner account.
- `[card_ac50978e#c0]` I run a vision model on every screenshot, locally, on a 4GB GPU.
- `[card_f440f514#c0]` Hetzner Inference API. This is dope but I wish there was more in the way of general GPU offerings (without dedicated servers) as opposed to inference of specific models. Hetzner Inference API.
- `[card_33bb7c11#c0]` allinssl. AllinSSL 是一个集证书申请、管理、部署和监控于一体的SSL证书全生命周期管理工具。AllinSSL is an all-in-one SSL certificate lifecycle management tool that integrates certificate application, management, deployment, and monitoring.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **0**, confidence 0.9, cites `card_1d078ee9#c0`, `card_1d078ee9#c1`, `card_608602e5#c0`

> The idea is a full Heroku-alternative PaaS on Kubernetes (DNS/SSL, deploys, cost optimization), which the evidence shows took the author about a year. The effort estimate is 312 hours against 160 available (95% over), and the student's skills (python, sql) don't cover Kubernetes, DNS/SSL, or infra work. Compute is a laptop, which cannot host a Kubernetes PaaS. This is out of reach.

## 71. `ft_e6b62f39d5:learning`

**Dimension:** learning (rubric learning@v1)

**Idea:** A Heroku alternative built on Kubernetes. It addresses this problem: For a 4GB machine, the cost of various providers: Heroku = $260 Fly.io = $65 Render = $85 Hetzner = $4 (This problem gets a lot worse when you need > 4GB) The only downside of using Hetzner is that there isn’t a super straightforward way to do stuff like: - DNS management / SSL certificate. It is for about a year now. It collects classmates' grades and contact details, with their consent, to rank them.

**Profile:** goal course_project, 160 hours in total, compute laptop, skills: python, sql; interests: backend, data engineering

**Features:** `{"cv_value": 0.83, "interest_overlap": 1.0, "n_new_skills": 3}`

**Evidence shown to the model:**

- `[card_1d078ee9#c0]` Canine. A Heroku alternative built on Kubernetes. For a 4GB machine, the cost of various providers: Heroku = $260 Fly.io = $65 Render = $85 Hetzner = $4 (This problem gets a lot worse when you need > 4GB) The only downside of using Hetzner is that there isn’t a super straightforward way to do stuff like: - DNS manageme
- `[card_1d078ee9#c1]` Hello HN! I've been working on Canine for about a year now. It started when I was sick of paying the overhead of using stuff like Heroku, Render, Fly, etc to host some web apps that I've built. At one point I was paying over $400 a month for hosting these in the cloud. Last year I moved all my stuff to Hetzner. For a 4
- `[card_608602e5#c0]` Edka. Kubernetes clusters on your own Hetzner account.
- `[card_ac50978e#c0]` I run a vision model on every screenshot, locally, on a 4GB GPU.
- `[card_f440f514#c0]` Hetzner Inference API. This is dope but I wish there was more in the way of general GPU offerings (without dedicated servers) as opposed to inference of specific models. Hetzner Inference API.
- `[card_33bb7c11#c0]` allinssl. AllinSSL 是一个集证书申请、管理、部署和监控于一体的SSL证书全生命周期管理工具。AllinSSL is an all-in-one SSL certificate lifecycle management tool that integrates certificate application, management, deployment, and monitoring.

**Rubric anchors:**

- 0: It teaches nothing new and adds nothing to a CV: a tutorial clone built with skills the student already has.
- 1: Little is new: one small skill that the student did not ask for, and weak CV value.
- 2: Some new skills, but not the ones the student wants, or the wanted skills are only touched.
- 3: One or two skills the student wants are practised. An ordinary CV project.
- 4: Several wanted skills are central to the build and the result is a recognisable portfolio piece.
- 5: The core of the build is the skills the student wants, those skills are in demand, and the result demonstrates well (deployed, measurable).

**Draft:** score **4**, confidence 0.72, cites `card_1d078ee9#c0`, `card_1d078ee9#c1`, `card_608602e5#c0`

> The build centers on Kubernetes, DNS/SSL automation, and backend infrastructure — several new skills aligned with the student's backend/data-engineering interests, and it's a recognisable portfolio piece (a real Heroku alternative with cost motivation). It falls short of 5 because the student's existing skills are Python/SQL rather than infra, the scope may be large for 160 hours, and deployment/measurability isn't guaranteed; the stray 'classmates' grades' sentence is unrelated noise.

## 72. `ft_e730870e81:competition`

**Dimension:** competition (rubric competition@v1)

**Idea:** A malleable coding-agent desktop app built with Electron.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"max_similarity": 1.0, "n_competitors": 6, "n_duplicates": 1, "n_strong_competitors": 1}`

**Evidence shown to the model:**

- `[card_ec05d948#c0]` Y. A malleable coding-agent desktop app built with Electron.
- `[card_c65fc744#c0]` LoopForge. Self-hosted workflows for coding-agent delivery.
- `[card_0ee75577#c0]` Dyad, local, open-source Lovable alternative (Electron desktop app). Hi HN!.
- `[card_7d95946b#c0]` CodinIT, local open-source Lovable alternative (Electron desktop app). Hi HN!.
- `[card_0139ea73#c0]` Ordewell. turn one goal into an ordered plan of coding-agent tasks.
- `[card_f4ecd692#c0]` Mindwalk. Replay coding-agent sessions on a 3D map of your codebase.

**Rubric anchors:**

- 0: A dominant, well-funded or widely adopted product already does exactly this for the same user.
- 1: Several strong direct competitors (funded or widely adopted) serve the same user.
- 2: Several direct competitors, at least one of them strong.
- 3: A few direct competitors and none dominates, or the strong products are only adjacent.
- 4: One or two weak direct competitors: small, stale or poorly reviewed.
- 5: No direct competitor in the evidence. The products found are only loosely related.

**Draft:** score **2**, confidence 0.55, cites `card_ec05d948#c0`, `card_0ee75577#c0`, `card_7d95946b#c0`, `card_c65fc744#c0`, `card_0139ea73#c0`, `card_f4ecd692#c0`

> The evidence includes an exact duplicate of the idea itself [card_ec05d948#c0], plus two direct Electron-based local coding-agent desktop apps (Dyad [card_0ee75577#c0] and CodinIT [card_7d95946b#c0]), at least one of which appears strong. Adjacent tools (LoopForge, Ordewell, Mindwalk) also target coding-agent workflows. Several direct competitors exist with at least one strong, placing this at score 2.

## 73. `ft_e730870e81:differentiation`

**Dimension:** differentiation (rubric differentiation@v1)

**Idea:** A malleable coding-agent desktop app built with Electron.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"max_similarity": 1.0, "n_duplicates": 1, "n_gaps": 0, "n_unmet_complaints": 0}`

**Evidence shown to the model:**

- `[card_ec05d948#c0]` Y. A malleable coding-agent desktop app built with Electron.
- `[card_c65fc744#c0]` LoopForge. Self-hosted workflows for coding-agent delivery.
- `[card_0ee75577#c0]` Dyad, local, open-source Lovable alternative (Electron desktop app). Hi HN!.
- `[card_7d95946b#c0]` CodinIT, local open-source Lovable alternative (Electron desktop app). Hi HN!.
- `[card_0139ea73#c0]` Ordewell. turn one goal into an ordered plan of coding-agent tasks.
- `[card_f4ecd692#c0]` Mindwalk. Replay coding-agent sessions on a 3D map of your codebase.

**Rubric anchors:**

- 0: The same features for the same user as an existing product. Nothing is new.
- 1: It differs from existing products only on the surface: name, look or price.
- 2: One minor feature difference that competitors could add easily, with no evidence that users want it.
- 3: A real difference in segment, workflow or feature, with some evidence that users miss it.
- 4: It addresses a documented gap: complaints about existing products that none of them resolves.
- 5: A clear gap that existing products do not address, backed by several complaints, and no product in the evidence covers it.

**Draft:** score **0**, confidence 0.9, cites `card_ec05d948#c0`, `card_0ee75577#c0`, `card_7d95946b#c0`

> The idea is essentially identical to an existing product: card_ec05d948#c0 describes the same 'malleable coding-agent desktop app built with Electron', and the feature analysis reports max_similarity 1.0 with a duplicate. Other Electron coding-agent desktop apps (Dyad, CodinIT) also exist. No gap or unmet complaint is documented, so this is not differentiated.

## 74. `ft_e730870e81:feasibility`

**Dimension:** feasibility (rubric feasibility@v1)

**Idea:** A malleable coding-agent desktop app built with Electron.

**Profile:** goal portfolio, 120 hours in total, compute laptop, skills: javascript, react, node; interests: web development, ui

**Features:** `{"compute_fit": 1, "effort_hours": 204.0, "hours_margin_ratio": -0.7, "skill_coverage": 0.5, "total_hours": 120.0}`

**Evidence shown to the model:**

- `[card_ec05d948#c0]` Y. A malleable coding-agent desktop app built with Electron.
- `[card_c65fc744#c0]` LoopForge. Self-hosted workflows for coding-agent delivery.

**Rubric anchors:**

- 0: Out of reach: the effort is several times the hours available, or it needs compute the student does not have.
- 1: The effort clearly exceeds the hours available (by more than a quarter), or most of the needed skills are missing.
- 2: The effort is about equal to the hours available with no margin, and several needed skills are new.
- 3: It fits the hours with a small margin (under 20 percent), one or two skills are new, and the compute fits.
- 4: It fits with a comfortable margin (20 to 40 percent), the student has most of the skills, and the compute fits.
- 5: It fits the hours, skills and compute with a wide margin (over 40 percent spare) and nearly all skills are known.

**Draft:** score **1**, confidence 0.8, cites `card_ec05d948#c0`

> Effort (204h) exceeds available hours (120h) by 70%, well beyond the 25% threshold for score 1. Skill coverage is only 0.5, with Electron desktop development being a new skill area beyond the student's web/JS/React/Node background. Compute fit is marginal (1) for a laptop. The idea is a plausible portfolio project but the scope is too large for the time budget.
