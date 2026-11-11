# 🎤 5-MINUTE PRESENTATION SLIDES (ENGLISH VERSION — SLIDE BY SLIDE)

**Project:** FloodAware — AI-Powered Flood-Aware Route Assistant (District 7, District 8 & Nha Be, HCMC)  
**Course:** CSC10014 — Computational Thinking (+1.0 Bonus Point Proposal Presentation)  
**PowerPoint File (`.pptx`):** `docs/SLIDE_THUYET_TRINH_5_PHUT_EN.pptx`

---

## 📌 SLIDE 1: The "Shortest Path Trap" — System Input, Data Sources & Output
**⏱️ Timing: 0:00 – 0:50 (50 seconds)**

### 1. Real-World Route Comparison (Lotte Mart Dist. 7 $\rightarrow$ Ton Duc Thang University)

| Route Option | Distance | Max Flood Depth | Real-World Outcome |
| :--- | :---: | :---: | :--- |
| **1. Shortest Path ($P_{\text{short}}$)** *(Along low canals)* | **850 m** *(3 mins)* | **120 cm** *(Waist-deep)* | ❌ **Engine Stalls (100%)** — Exceeds `15 cm` scooter exhaust pipe |
| **2. Flood-Safe Path ($P_{\text{safe}}$)** *(Via Nguyen Thi Thap)* | **3.63 km** *(+7 mins)* | **< 10 cm** *(Safe)* | ✅ **85.9% Risk Reduction** — 100% safe passage for scooters |

### 2. End-to-End System Specification (Input $\rightarrow$ Data Sources $\rightarrow$ Output)

| 📥 INPUT (User & Context) | 🗄️ REAL-WORLD DATA SOURCES (Provenance) | 📤 OUTPUT (Dual-Route & KPIs) |
| :--- | :--- | :--- |
| • **Origin & Destination** (Street name / GPS)<br>• **Vehicle Safe Clearance ($C_v$):**<br>  - Scooter (Vision/Lead): **`15 cm`**<br>  - Motorbike (Wave/Future): **`25 cm`**<br>  - Sedan Car: **`45 cm`**<br>• **Rain Intensity & Crowd Flood Reports** | 1. **OpenStreetMap (OSMnx):** `8,620` streets across Dist. 7, Dist. 8 & Nha Be<br>2. **Digital Elevation Model (DEM):** Terrain sink depth $0.0 \to 1.5\text{ m}$<br>3. **Phu An Hydrological Station:** Real-time Saigon River tide lookup in $O(\log N)$ | 1. **Parallel Dual Paths:** Shortest ($P_{\text{short}}$) vs Flood-Safe ($P_{\text{safe}}$)<br>2. **Pareto Trade-off KPIs:** Detour ($\Delta L$) vs Risk Reduction ($\Delta R$)<br>3. **Turn-by-Turn GPS Navigation** & 2D/3D Interactive Flood Maps |

> **🎙️ Spoken Script (Slide 1):**  
> *"Hello Professor and classmates. Today I present **FloodAware** — our flood-aware route assistant for District 7, District 8, and Nha Be. Normally, Google Maps finds the shortest route. However, during heavy rain and high tide in South Saigon, the shortest route along canals is also the deepest flood trap (only 850m, but 120cm deep, stalling scooters immediately). Our system takes Origin, Destination, Vehicle Clearance (15cm scooter, 25cm motorbike, 45cm car), and Rain Level as Input; integrates OSM road graphs, DEM elevation, and Phu An tide station data; and outputs parallel Dual Routes with Pareto trade-off metrics."*

---

## 📌 SLIDE 2: Pillar 1 & Pillar 2 — Problem Decomposition & Mathematical Abstraction
**⏱️ Timing: 0:50 – 1:45 (55 seconds)**

### 1. Pillar 1: Decomposition — 7-Step Modular Pipeline
`[1. REQUEST]` $\rightarrow$ `[2. UNDERSTAND (AI Entity Extraction)]` $\rightarrow$ **`【 3. ROUTE` $\rightarrow$ `4. COMPUTE (Dual-Dijkstra)` $\rightarrow$ `5. REASON (Pareto)` $\rightarrow$ `6. VERIFY (Deontic <= 50%) 】`** $\rightarrow$ `[7. RESPOND (AI Summary)]`
- **Why Decompose?** Large Language Models (LLMs) frequently hallucinate street names or violate one-way rules. We strictly isolate AI at Steps 2 & 7; **Steps 3–6 are 100% deterministic graph mathematics**.

### 2. Pillar 2: Abstraction — Transforming Urban Reality into Graph $G = (V, E, W)$

| Real-World Urban Entity | Irrelevant Details Stripped Out | Mathematical Graph Representation $G = (V, E, W)$ |
| :--- | :--- | :--- |
| **Intersections & Roundabouts** | Traffic lights, crosswalks, billboards, shop signs | **Vertex Set $V$**: GPS coordinates $(lat, lon)$ — **`662` nodes** on flood corridors |
| **Streets in Dist. 7, Dist. 8, Nha Be** | Sidewalk tiles, trees, building colors, street lamps | **Directed Edge Set $E$**: $(u, v, L_e, \text{oneway})$ — **`45,761` sub-segments** |
| **Rain + Phu An Tide + Terrain Sinks** | Wind speed, water ripples, air temperature | **Water Depth $h_e$ (m)** & **Normalized Flood Risk Score $R_e \in [0, 1]$** |
| **Dozens of Vehicle Models (Vision, Wave...)** | Brand, paint color, license plate, engine cc | **Single Safe Clearance Threshold $C_v$**: **`15 cm`** (Scooter) \| **`25 cm`** (Bike) \| **`45 cm`** (Car) |

> **🎙️ Spoken Script (Slide 2):**  
> *"First, Decomposition: Instead of letting AI guess routes—which causes hallucinations—we split the system into 7 independent steps. AI only extracts user intent in Step 2 and formats the explanation in Step 7. Steps 3 to 6 are 100% deterministic math. Second, Abstraction: Just like stripping routers and links on the Internet into a graph $G(V, E)$, we strip out sidewalks and shops, turning intersections into vertices $V$, road segments into directed edges $E$, and compressing dozens of vehicle models into a single number: safe exhaust pipe clearance $C_v$ (15cm, 25cm, 45cm)."*

---

## 📌 SLIDE 3: Pillar 3 & Pillar 4 — Pattern Recognition $\rightarrow$ Algorithm Design
**⏱️ Timing: 1:45 – 2:50 (65 seconds)**

### 1. Visual Concept: 50m–100m Edge Splitting (Distance Between 2 Utility Poles)
- **Before Splitting (`1,500 m` single edge):** Only an **`80 m` local dip** is flooded $\rightarrow$ Standard graph either penalizes all `1.5 km` unfairly OR averages out the risk and leads the vehicle into the flood trap.
- **After `50 m` Edge Splitting (`8,620` streets $\rightarrow$ `45,761` sub-edges):** Pinpoints and prunes/penalizes only the **`80 m` flooded segment**, preserving **`1,420 m`** of dry road.

### 2. Five Lecture Pattern Recognition Techniques $\rightarrow$ Algorithm Design (And Why We Use Them)

| Pattern Recognition Technique (From Lecture) | Why We Use It in FloodAware (Justification) | Our Algorithmic Implementation |
| :--- | :--- | :--- |
| **1. Feature Extraction** & *Shortest Path Trap* | Strips out urban/chat noise to isolate core flood features (`DEM sink`, `Phu An tide`, `rain`) & detects low canal roads. | **Dual-Dijkstra with Nonlinear Penalty:**<br>$W_{\text{safe}}(e) = L_e \cdot [1 + \gamma_{\text{rain}} \cdot \min(4.0, \beta R_e) \cdot \text{VehicleFactor}]$ |
| **2. Grouping & Classification (Clustering)** | Avoids writing custom logic for dozens of bike models by clustering vehicles into 3 cohorts: `15cm` (Scooter), `25cm` (Bike), `45cm` (Car). | **Cohort-Based Edge Pruning & `50m` Edge Splitting:**<br>Slices `8,620` streets into `45,761` sub-edges to isolate local `80m` sinks. |
| **3. Trend & Sequence Analysis** | Evaluates chronological tide timelines and sequential user reports to distinguish rising flood trends from single-spike noise. | **TCP/IP EWMA Sequential Filter ($\alpha^* = 0.35$):**<br>Smooths chronological reports with a 3-user/60-min consensus gate. |
| **4. Direct Template Matching** | Compares live water depth $h_e$ against baseline vehicle clearance $C_v$ and matches street names against OSM dictionaries in `<1ms`. | **Hard Baseline Verification & Deontic Filter ($\le 50\%$):**<br>Immediately locks edges where $h_e \ge C_v$ and enforces detour limits. |
| **5. Regular Expressions (Regex)** | Replaces hundreds of hard-coded `if-else` checks to parse unstructured Vietnamese flood reports (*"30cm", "0.3m", "3 tấc", "1m2"*) and block Prompt Injection. | **Rule-Based Regex Fallback & Security Guardrails:**<br>`DEPTH_PATTERN` (`fallback_rules.py`) & `INJECTION_REGEXES` (`guardrails.py`). |

> **🎙️ Spoken Script (Slide 3):**  
> *"Following the 5 Pattern Recognition techniques from today's lecture, we applied each one for a specific reason: First, **Feature Extraction** isolates DEM sinks, tide, and rain while ignoring urban noise. Second, **Clustering** groups dozens of vehicle models into 3 exhaust-pipe cohorts (15cm, 25cm, 45cm) so we don't code every vehicle from scratch. Third, **Sequence Analysis** tracks chronological tide and flood report timelines via EWMA to catch real rising trends. Fourth, **Direct Template Matching** compares water depth $h_e$ directly against vehicle clearance $C_v$ on 45,761 50m sub-segments. Fifth, **Regular Expressions (Regex)** lets a single rule parse unstructured Vietnamese depth reports like '30cm', '3 tấc', or '1m2' and block Prompt Injection without hundreds of hard-coded if-else statements."*

---

## 📌 SLIDE 4: Optimization Parameter #1 — Pareto Flood Penalty $\beta^* = 4.5$
**⏱️ Timing: 2:50 – 3:45 (55 seconds)**

$$W_{\text{safe}}(e) = L_e \cdot \Big[ 1 + \gamma_{\text{rain}} \cdot \min(4.0,\; \mathbf{\beta} \cdot R_e) \cdot \text{VehicleFactor}(h_e, C_v) \Big]$$

| Parameter Value $\beta$ | Avg Risk Reduction *(100 Scenarios)* | Safe Reroute Rate | Effect on Optimal Solution *(Lotte Mart Q7 $\rightarrow$ TDTU)* |
| :--- | :---: | :---: | :--- |
| **$\beta = 0.0$** *(No penalty)* | `26.2%` | `32.0%` | Takes `850 m` shortest path through `120 cm` flood sink $\rightarrow$ ❌ **100% Engine Stall** |
| **$\beta = 1.0 - 2.0$** *(Under-penalized)* | `32.4% – 37.9%` | `41.3% – 46.7%` | Still routes along low-lying roads near the `15 cm` scooter exhaust limit. |
| **$\mathbf{\beta^* = 4.5}$ (Optimal Sweet Spot)** | **`40.8%` (Peak)** *(Demo: `85.9%`)* | **`50.7%` (Peak)** | ✅ **Pareto Optimal:** Detours via Nguyen Thi Thap (`3.63 km`, water `< 10 cm`); average network detour **`48.5%` $\le 50\%$**. |
| **$\beta \ge 10.0$** *(Over-penalized)* | `39.1% – 40.8%` *(Saturated)* | `48.0% – 50.7%` | Over-reacts to `2 cm` shallow puddles; forces long detours with zero extra safety gain. |

> **🎙️ Spoken Script (Slide 4):**  
> *"Next is our first optimization parameter: $\beta$, the flood risk penalty in our edge weight formula. When $\beta = 0$, the algorithm ignores soft flood risk and takes the 850m route into a 120cm flood trap. When $\beta \ge 10$, it panics over 2cm puddles and wastes distance. To find the optimal $\beta$, we wrote an automated benchmark (`parameter_study.py`) across 100 origin-destination pairs, sweeping $\beta$ from 0 to 10. As shown on the chart, $\beta = 4.5$ is the exact Pareto Sweet Spot: network-wide risk reduction peaks at 40.8% (and 85.9% on the Lotte–TDTU route) while keeping average detour at 48.5%, strictly under the 50% human tolerance limit."*

---

## 📌 SLIDE 5: Optimization Parameter #2 — Crowdsourced EWMA Filter $\alpha^* = 0.35$ (From TCP/IP)
**⏱️ Timing: 3:45 – 4:30 (45 seconds)**

- **TCP/IP Protocol Hint (RFC 6298):** $\text{EstimatedRTT}_t = (1 - \alpha)\cdot \text{EstimatedRTT}_{t-1} + \alpha \cdot \text{SampleRTT}_t \quad (\alpha = 0.125)$
- **FloodAware Real-Time Update:** $h_{\text{new}}(e) = (1 - \mathbf{0.35})\cdot h_{\text{baseline}}(e) + \mathbf{0.35} \cdot h_{\text{report}}(e) \quad [\text{+ Consensus Gate } \ge 3 \text{ reports / 60 mins}]$

### Sensitivity Study: Baseline Road at `5 cm`, Citizens Report `40 cm` Deep Flood (`alpha_sensitivity.csv`)

| Parameter $\alpha$ | After 1st Report | After 2nd Report | After 3rd Report | Reports Needed to Exceed `15cm` / `25cm` | Robustness & Responsiveness Evaluation |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **$\alpha = 0.125$** *(TCP/IP Default)* | `9.4 cm` | `13.2 cm` *(`< 15cm`)* | `16.6 cm` | **3 reports** (scooter) / **7 reports** (bike) | ❌ **Too Slow:** Urban traffic has far fewer reports than network packets. |
| **$\mathbf{\alpha^* = 0.35}$ (Optimal)** | **`17.3 cm`** *(Early Warn)* | **`25.2 cm`** *(Locks Bikes)* | **`30.4 cm`** *(DB Commit)* | **1 report** (warn) / **2–3 reports** (lock) | ✅ **Optimal:** Rejects 1 false report; reroutes in **`6.85 ms`** on 2–3 real reports. |
| **$\alpha \ge 0.50$** *(Over-reactive)* | `22.5 – 40 cm` | `31.3 – 40 cm` | `35.6 – 40 cm` | Just **1 false report** locks road | ❌ **Noisy:** A single mistaken click corrupts the routing graph. |

> **🎙️ Spoken Script (Slide 5):**  
> *"Our second parameter, $\alpha$, filters noisy crowdsourced flood reports using the exact EWMA formula from TCP/IP Estimated RTT (RFC 6298). In TCP/IP, thousands of packets arrive per second, so $\alpha = 0.125$ works well. However, on flooded streets, only a few citizens send reports: with $\alpha = 0.125$, after 2 reports of 40cm flood on a 5cm road, the estimate is only 13.2cm—still below the 15cm scooter pipe, failing to reroute in time! Conversely, if $\alpha \ge 0.50$, a single false report jumps the depth to 22.5cm and locks the road. By tuning $\alpha^* = 0.35$ with a 3-user consensus gate, 1 false report never locks motorbike routes, while 2 to 3 real reports immediately trigger a safe detour in just 6.85 milliseconds."*

---

## 📌 SLIDE 6: Conclusion — Computational Thinking Synthesis & Experimental KPIs
**⏱️ Timing: 4:30 – 5:00 (30 seconds)**

| `45,761` Sub-Segments | `-85.9%` Flood Risk | `6.85 ms` Latency | `288 / 288` Pytest |
| :---: | :---: | :---: | :---: |
| Split every `50m–100m` from `8,620` OSM streets | On Lotte Q7 $\rightarrow$ TDTU *(100-scenario avg: `-40.8%`)* | Average Dual-Dijkstra runtime *(99/100 queries `< 50ms`)* | Automated unit & security tests *(100% Deterministic Core)* |

| Pillar / Component | Core Technical Implementation | Practical Value Delivered |
| :--- | :--- | :--- |
| **1. Decomposition** | 7-Step Modular Pipeline; AI strictly isolated at Steps 2 & 7. | 100% elimination of LLM route hallucinations or one-way violations. |
| **2. Abstraction** | Directed Graph $G(V, E, W)$; vehicles compressed to $C_v \in \{15, 25, 45\}\text{ cm}$. | Transforms complex urban hydrology into fast mathematical comparisons. |
| **3. Pattern & Algorithm** | **`50m` Edge Splitting** (2 poles) + **Dual-Dijkstra** + **Deontic Check ($\le 50\%$)**. | Pinpoints local `80m` flood sinks without penalizing entire `1.5km` streets. |
| **4. Parameters $\beta^* = 4.5, \alpha^* = 0.35$** | 100-scenario Pareto sweep ($\beta=4.5$) & TCP/IP EWMA filter ($\alpha=0.35$). | Optimal balance between detour distance, vehicle safety, and noise immunity. |

> **🎙️ Spoken Script (Slide 6):**  
> *"In conclusion, by combining the 4 pillars of Computational Thinking—from 7-step decomposition and 50m edge splitting—with rigorous optimization of $\beta = 4.5$ and $\alpha = 0.35$ across 100 scenarios, FloodAware solves the trade-off between detour distance and vehicle safety in 6.85ms. Thank you Professor and classmates! We welcome your questions."*

