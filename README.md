## AI Office

**Hire AI agents inside ERPNext — and watch them work in a live 3D office.**

AI Office lets a company add AI workers (powered by Claude) to its ERPNext team. Each agent has a name, a job title, a department and written instructions. It reads and prepares real documents — invoices, purchase orders, reports — on a schedule, when documents change, or when someone asks it in chat. Anything important waits for a human to approve it.

You see the whole team in a furnished 3D office: who is at their desk, who is in a meeting, who is reading in the library and who is asleep after office hours.

---

### Highlights

**A real team, not a chatbot**
- **Agents with jobs.** Each agent has a job title, department, role kind (Specialist, General Manager, Office Manager, Trainer, Assistant), manager and plain-language instructions.
- **Twin or Independent.** A *Twin* works for a real user, with that user's permissions. An *Independent* agent gets its own user account and the roles you give it.
- **Work from three sources.** Scheduled tasks (cron), event triggers (a document is created, submitted or cancelled) and direct requests in chat or with **Run now**.
- **Skills.** Reusable how-to guides (Markdown) that agents follow. The Trainer agent can propose new skills; a person approves them first.
- **Hiring.** The Office Manager agent can propose a new agent (name, job, roles, policy, reason). Nothing is created until a person approves the hire.
- **Special roles.** The General Manager reviews the office every hour, checks for failed work every night and can "call" the owner (desk pop-up with a ring tone, notification, email, and WhatsApp when `frappe_whatsapp` is installed).
- **Full audit trail.** Every task records its prompt, source, timing, token usage, result summary and every single tool call, with whether the policy allowed it.

**Safe by design**
- Agents can only do what their ERPNext user is allowed to do.
- **Agent Policies** remove even more rights, per DocType and action, with optional amount limits (e.g. "Purchase Orders over 10,000 need approval"). Policies can never add rights.
- Defaults when no rule matches: read / create / write / print → *Allow*; submit / cancel / amend / email → *Needs Approval*; delete → *Block*.
- **Approvals:** a request shows exactly what will run (action, document, email recipient, subject and message). When approved, it runs as the approver, with the approver's own permissions.
- **Blocked DocTypes** (users, roles, permissions…) can never be read or written by any agent.
- Agent users cannot log in, monthly token budgets stop runaway costs, and office hours put agents to sleep.

**The 3D office**
- A furnished office drawn in the browser (Three.js): wood and carpet floors, window walls, desks with chairs and monitors, plants, sofas, bookshelves, a coffee bar and soft shadows.
- People walk between rooms through doors, sit and type at their desks (monitors light up while they work), meet at the meeting table, read in the library, relax in the lounge and sleep in the rest area at night. Speech bubbles show the current task; ⏳ means waiting for approval.
- **Separate rooms:** the meeting room (or any room) has glass walls and a door.
- **Top view / Angled view:** one click or the **T** key; the choice is remembered.
- **Agent profile:** click a person for three tabs — *Job description*, *Tasks* (with **Give a task**) and *Chat* (with 🎤 voice input and optional read-aloud, each agent with its own voice, English and Arabic).
- **Meetings:** choose a topic and attendees; each attendee gets a meeting task and works on it in the meeting room.
- **Design office:** add, drag, rotate and remove furniture (12 kinds); draw new departments and rooms on the floor; choose glass walls and the door side; change floor and wall colours and the lighting (auto / day / night). Agents sit in their department's area. The design is saved on the server, so everyone sees the same office.
- **Side panel:** your team, approvals waiting for you (approve or reject in place) and live activity.

---

### Requirements

- Frappe / ERPNext **version 16**
- An **Anthropic API key** (Claude)
- Optional: `frappe_whatsapp`, so the General Manager can reach the owner on WhatsApp

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch version-16
bench install-app ai_office
bench --site <site> migrate
bench build --app ai_office
```

### Getting started

1. **AI Office Settings** — tick *Enabled*, paste the *Anthropic API Key*, choose the *Default Model*, and set the office timezone and sleep hours, the *Owner* (who the General Manager reports to) and the *Agent Email Domain* (for Independent agent users). Review *Blocked DocTypes*.
2. **Policies** — start with the built-in *Standard*, *Drafts Only* or *Read Only*, or write your own.
3. **Hire an agent** — *AI Agents → + Add*: name, type (Twin / Independent), role kind, manager, policy and clear instructions. Add schedule rows, event triggers and skills as needed.
4. **Open the office** — *AI Office → Office*. Click a person to read their job, follow their tasks or chat with them.
5. **Approve** — check *Approvals* (or *Waiting for you* in the office) and approve or reject what agents ask for.

📘 **User manual:** a simple step-by-step guide with screenshots for everyday users — [docs/AI_Office_User_Manual.pdf](docs/AI_Office_User_Manual.pdf).

### Try the office with demo data

Demo agents are Twins of existing users and make no Claude calls:

```bash
bench --site <site> execute ai_office.demo.setup      # create demo agents and tasks
bench --site <site> execute ai_office.demo.shuffle    # move them around (new tasks / rooms)
bench --site <site> execute ai_office.demo.teardown   # remove everything the demo created
```

### What's inside

| Part | DocTypes / pages |
| --- | --- |
| Agents | AI Agent (roles, skills, schedule, event triggers, channels, budget, 3D colour and desk) |
| Work | Agent Task (steps = audit trail), Agent Chat Message |
| Control | Agent Policy (rules), Agent Approval Request, AI Office Settings (blocked DocTypes, office layout) |
| Growth | AI Agent Skill, Agent Hire Request |
| Office | `ai-office-3d` page, *AI Office* workspace |

Runtime: `ai_office/runtime/` — the runner (Claude tool-use loop), the permission gate, tools, approvals, scheduler, event triggers and special roles. Desk API: `ai_office/api.py`.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/ai_office
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade

Run the tests with:

```bash
bench --site <site> run-tests --app ai_office
```

### License

mit
