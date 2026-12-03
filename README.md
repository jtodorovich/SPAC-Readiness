# SPAC Readiness Engine

One shared codebase for daily readiness and training guidance apps, built by the UWF Sport Performance Analytics Center (SPAC). Each team gets its own app, name, colors, rules for its sport, and its own database. A fix made here reaches every team at once.

| Team | App | Profile file | Sport |
|---|---|---|---|
| UWF Women's Volleyball | ARGOS (Athlete Readiness Guidance and Optimization System) | `profiles/uwf_volleyball.toml` | volleyball |
| VMI Women's Soccer | CADENCE (Cadet Athlete Daily Evaluation and Needs-based Conditioning Engine) | `profiles/vmi_soccer.toml` | soccer |

## What every app does

* **Players** open the app on a phone, enter a personal code, complete a one minute check in, rate their sessions, and get an individual plan for the day.
* **Coaches and staff** enter a PIN to see the whole team: who needs the athletic trainer, who needs a modified load, weekly loads, the sport's own load measures, staff notes, and an AI staff brief.
* **Open ended notes** ("up until 3 a.m. on a care plan", "worked a closing shift", "bus got back at 2 a.m.") are translated by AI into structured factors that the readiness rules then apply.

## How decisions are made

The traffic light status comes from fixed rules in `engine.py` plus the sport module. The AI never sets a status; it only translates notes and phrases messages (`ai.py`). If the AI is unavailable, keyword matching takes over, and safety flags (possible concussion, bone pain, crisis language) can never be downgraded by the AI.

## What ARGOS adds for volleyball

* **Jump counts, three ways.** ARGOS estimates jumps from practice minutes and each player's position, estimates match jumps from sets played, and accepts counted jumps from a wearable or video (typed in or uploaded as a CSV). A counted value replaces the estimate for the same day and session, so staff can start with no equipment.
* **Match stats.** Sets played, attack attempts, and serves per player, typed in or imported from a box score CSV. Attacks plus serves give arm swings, a simple shoulder load count.
* **Jump spike flag.** Amber when a player's jumps in the last 7 days are more than 30% above the 7 days before (once the earlier week had at least 250 jumps).
* **Volleyball weekly template.** Match day labels built for Friday and Saturday conference weekends and tournament days with two matches.
* **Body area pain advice.** Knee, shoulder, ankle, and lower back pain each bring their own specific adjustment.
* **Team hours estimate.** Countable hours for the week and days with no team activity, checked against the weekly limit for the season phase. This is an estimate only; the compliance office's records are official.

## Files

| File | Purpose |
|---|---|
| `app.py` | Sign in screen and routing |
| `team_profile.py` | Loads the team profile chosen by the TEAM_PROFILE secret |
| `profiles/*.toml` | One file per team: names, colors, time zone, classes, campus context, demo roster |
| `sports/volleyball.py`, `sports/soccer.py` | Sport rules, weekly template, and sport data entry screens |
| `engine.py` | Shared readiness rules and recommendations |
| `ai.py` | Note translation, player messages, staff brief |
| `services.py` | Connects the pieces; team time zone; pilot mode; team hours |
| `db.py` | Database tables (SQLite locally, Supabase Postgres when deployed) |
| `ui_player.py`, `ui_coach.py` | Player and coach screens |
| `demo.py` | Fictional demo roster for pilot mode |
| `theme.py` | Colors and layout from the profile |
| `tests/` | Automated checks (`python -m pytest -q`) |

## Secrets (Streamlit Cloud: App settings, Secrets)

```toml
TEAM_PROFILE = "uwf_volleyball"
DATABASE_URL = "postgresql://postgres.PROJECTREF:PASSWORD@POOLER-HOST:5432/postgres"
COACH_PIN = "choose a strong PIN"
ANTHROPIC_API_KEY = "sk-ant-..."
PILOT_MODE = "true"
# Optional: keep this team's tables in their own schema inside a shared Supabase project
# DB_SCHEMA = "uwf_volleyball"
```

Never commit `.streamlit/secrets.toml`. It is listed in `.gitignore`.

## Adding a new school

1. Copy `profiles/uwf_volleyball.toml` (for volleyball) or `profiles/vmi_soccer.toml` (for soccer) and give the copy a new name made of lowercase letters and underscores, such as `profiles/xyz_volleyball.toml`.
2. Edit the copy: app name, school, team, colors, time zone, class years, campus context for the AI, and the demo roster.
3. In Streamlit Community Cloud, create a new app from this same repository with `app.py` as the main file, and set `TEAM_PROFILE` to the new file name (without `.toml`) in its secrets, with its own database.
4. A new sport (basketball, softball, and so on) needs its own file in `sports/`, modeled on the volleyball file.

**Databases.** The Supabase free plan allows two active projects, and free projects pause after a week with little activity. For a third team, either upgrade one organization to Pro, or put the new team in an existing project with its own `DB_SCHEMA` so its tables stay separate.

## Evidence behind the volleyball rules

Bahr, M. A., & Bahr, R. (2014). Jump frequency may contribute to risk of jumper's knee: A study of interindividual and sex differences in a total of 11,943 jumps video recorded during training and matches in young elite volleyball players. *British Journal of Sports Medicine, 48*(17), 1322–1326. https://doi.org/10.1136/bjsports-2014-093593

Bahr, R., & Bahr, I. A. (1997). Incidence of acute volleyball injuries: A prospective cohort study of injury mechanisms and risk factors. *Scandinavian Journal of Medicine & Science in Sports, 7*(3), 166–171. https://doi.org/10.1111/j.1600-0838.1997.tb00134.x

Foster, C., Florhaug, J. A., Franklin, J., Gottschall, L., Hrovatin, L. A., Parker, S., Doleshal, P., & Dodge, C. (2001). A new approach to monitoring exercise training. *Journal of Strength and Conditioning Research, 15*(1), 109–115.

Kupperman, N., Curtis, M. A., Saliba, S. A., & Hertel, J. (2021). Quantification of workload and wellness measures in a women's collegiate volleyball season. *Frontiers in Sports and Active Living, 3*, Article 702419. https://doi.org/10.3389/fspor.2021.702419

Lima, R. F., Palao, J. M., & Clemente, F. M. (2019). Jump performance during official matches in elite volleyball players: A pilot study. *Journal of Human Kinetics, 67*, 259–269. https://doi.org/10.2478/hukin-2018-0080

McLean, B. D., Coutts, A. J., Kelly, V., McGuigan, M. R., & Cormack, S. J. (2010). Neuromuscular, endocrine, and perceptual fatigue responses during different length between-match microcycles in professional rugby league players. *International Journal of Sports Physiology and Performance, 5*(3), 367–383.

Verhagen, E. A. L. M., Van der Beek, A. J., Bouter, L. M., Bahr, R., & Van Mechelen, W. (2004). A one season prospective cohort study of volleyball injuries. *British Journal of Sports Medicine, 38*(4), 477–481. https://doi.org/10.1136/bjsm.2003.005785

Visnes, H., & Bahr, R. (2013). Training volume and body composition as risk factors for developing jumper's knee among young elite volleyball players. *Scandinavian Journal of Medicine & Science in Sports, 23*(5), 607–613. https://doi.org/10.1111/j.1600-0838.2011.01430.x

How they are used: match jumps per set follow the position ranges summarized by Lima et al. (2019); jump volume and sets per week are tracked because both are linked with jumper's knee (Bahr & Bahr, 2014; Visnes & Bahr, 2013); ankle advice reflects how common ankle sprains are in volleyball and how often they recur (Bahr & Bahr, 1997; Verhagen et al., 2004); wellness and session load follow McLean et al. (2010) and Foster et al. (2001), and Kupperman et al. (2021) found team wellness dipped during congested travel in a women's collegiate season. All thresholds are starting points to calibrate with each team's own data.
