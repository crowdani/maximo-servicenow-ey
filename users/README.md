# Persona users (Maximo Manage)

Creates the six human personas from `Climate_Stressed_Infrastructure_Persona_Stories-2.pptx` as Maximo users,
each in its own security group (`RR_*`) with the privileges described in the story.

The persons already exist (`demo-data`). This script adds the **user**, the **group** and the **membership**.

```bash
python3 users/create_personas.py            # dry run, shows what would change
python3 users/create_personas.py --apply    # create/update groups, options, users, membership (idempotent)
python3 users/create_personas.py --verify   # prints a privilege matrix, using a temporary script that it deletes afterwards
python3 users/create_personas.py --remove   # delete the users, then the groups
```

Credentials come from `maximo.env` (API key). Nothing secret is stored in this folder.

| Userid | Persona | Group | What the story lets them do |
|---|---|---|---|
| AMORENO | Alex Moreno, Track Maintenance Engineer | RR_ENGINEER | Read and judge evidence. Save incidents, create work orders and service requests, raise a temporary operating control. Cannot approve work. |
| SPATEL | Sam Patel, Section Planner | RR_PLANNER | Plan, resource and schedule work orders, approve work for delivery, manage permits/line blocks. |
| JREYES | Jordan Reyes, Team Leader Crew 4 | RR_TEAMLEAD | Mobile execution: record readings and evidence, complete work, stop and raise an exception. Cannot plan, approve or close. |
| MELLIS | Morgan Ellis, Route Operations Controller | RR_CONTROLLER | Approve, reject or return the operating change (restriction/line block). Read only on assets and work. |
| RCHEN | Riley Chen, Asset Strategy Manager | RR_STRATEGY | Change job plans, PM, and strategy from the accumulated evidence. |
| TBROOKS | Taylor Brooks, Route Asset Director | RR_DIRECTOR | Portfolio view. Read only everywhere. |

Verified matrix (`--verify`, checked with `hasAppOption` per user):

| Option | AMORENO | SPATEL | JREYES | MELLIS | RCHEN | TBROOKS |
|---|---|---|---|---|---|---|
| WOTRACK.INSERT | yes | yes | - | - | - | - |
| WOTRACK.SAVE | yes | yes | yes | - | - | - |
| WOTRACK.APPR (approve) | - | yes | - | - | - | - |
| WOTRACK.WSCH (schedule) | - | yes | - | - | - | - |
| WOTRACK.COMP (complete) | - | - | yes | - | - | - |
| WOTRACK.CLOSE | - | - | - | - | - | - |
| INCIDENT.SAVE / STATUS | yes | - | - | yes | - | - |
| INCIDENT.CREATEWO | yes | - | - | - | - | - |
| PLUSGPTW.STATUS | - | yes | - | yes | - | - |
| TECHMOBILE.MOBILE | - | - | yes | - | - | - |
| JOBPLAN.SAVE, PM.SAVE | - | - | - | - | yes | - |
| Read on WOTRACK / ASSET / PLUSGHAZ | yes | yes | yes | yes | yes | yes |

## Caveats

- **Privileges are an interpretation** of the story deck. Edit the `apps` dictionaries in `create_personas.py` and re-run `--apply`.
- **Custom `RR_*` groups, not the standard ones.** The API user (CROW) may only assign groups listed in `GRPREASSIGNAUTH`.
  Adding people to PLANNING, STRATEGYBUILDER or STRATEGYVIEWER fails (BMXAA10249E), and the standard groups hold almost no options on these apps anyway.
- **No password is set.** The users are `owner: local`, with default groups MAXEVERYONE and MAXDEFLTREG.
  On MAS the login goes through MAS Core. The users must also exist there (user sync, or add them in the MAS Admin UI under *Users*), with a password or SSO, before anyone can sign in.
  This has **not** been tested.
- The new users have default site WALES, and `RR_*` groups allow all sites.
- Deleting a Maximo user through REST only soft-deletes it. The person is then blocked from reuse (BMXAA3848E). `--remove` is for tidy-up, not for repeated create/delete cycles.
