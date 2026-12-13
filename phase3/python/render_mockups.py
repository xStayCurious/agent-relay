"""Design mockups of the Phase 3 screens, driven by the reference models.

These are HTML renderings of the intended screens, not Android screenshots. They exist so reviewers can see
what the capability, catalog, policy and conversation rules do to the interface. Run:
    python render_mockups.py ../../docs/phase3/screenshots/mockups
    node screenshot_mockups.js ../../docs/phase3/screenshots/mockups     (Playwright, headless Chromium)
"""

import dataclasses
import html
import sys
from pathlib import Path

from agentrelay_config.capabilities import Cap, Support
from agentrelay_config.catalog import Availability, ModelCatalog, ModelEntry, Source, manual_entry
from agentrelay_config.config import Approval, OwnerPolicy
from agentrelay_config.connections import AuthStatus, Environment, Role, new_connection
from agentrelay_config.conversations import Blocked, Conversation, State, check_selectable
from agentrelay_config.modes import Mode
from agentrelay_config.plans import PlanRejected, TaskRequest, validate_plan
from agentrelay_config.profiles import ProfileStore, example_profiles

e = html.escape
REPO, PROJECT, OTHER = 4242, "proj-demo", "proj-docs"

codex = new_connection("codex_cloud", "Codex worker (Pi)", Role.WORKER, auth_status=AuthStatus.VERIFIED,
                       identity="owner account (label)", repositories=(REPO,), last_connected_at=120.0,
                       environments=(Environment("env-demo", "demo-repo environment"),))
manager = new_connection("codex_cloud", "Codex manager (Pi)", Role.MANAGER, auth_status=AuthStatus.VERIFIED,
                         identity="owner account (label)")
claude = new_connection("claude_trigger", "Claude executor slots", Role.WORKER, auth_status=AuthStatus.UNKNOWN,
                        repositories=(REPO,), environments=(Environment("slot-fast", "Fast slot", "claude-model-fast", "low"),
                                                            Environment("slot-deep", "Deep slot", "claude-model-deep", "max")))
followup = new_connection("claude_followup", "Claude follow-up (not set up)", Role.WORKER)
CONNECTIONS = [codex, manager, claude, followup]
catalog = ModelCatalog([
    ModelEntry("model-standard", "Standard", Source.DISCOVERED, ("low", "medium", "high"), "medium", Availability.AVAILABLE),
    ModelEntry("model-compact", "Compact", Source.DISCOVERED, ("low", "high"), "low", Availability.AVAILABLE),
    ModelEntry("model-retired", "Retired", Source.DISCOVERED, ("low",), "low", Availability.UNAVAILABLE),
    manual_entry("owner-added", "Owner-added (manual)"),
])
POLICY = OwnerPolicy(allowed_repositories=frozenset({REPO}), approval_floor=Approval.PER_PLAN)

CSS = """
body{margin:0;background:#e9ebf0;font-family:Inter,'DejaVu Sans',sans-serif}
.wrap{display:flex;flex-wrap:wrap;gap:24px;padding:24px}
.phone{width:360px;min-height:740px;background:#fff;border:1px solid #c5c8d0;border-radius:18px;overflow:hidden;display:flex;flex-direction:column;box-shadow:0 2px 8px #0002}
.bar{background:#2f5da8;color:#fff;padding:14px;font-size:17px;font-weight:600}
.body{flex:1;overflow:hidden;font-size:13px;color:#1b1b1f}
.nav{display:flex;border-top:1px solid #d0d3da;background:#f3f4f8}
.nav div{flex:1;text-align:center;padding:9px 0;font-size:10px;color:#5d5f66}
.nav .on{color:#2f5da8;font-weight:700;background:#dce8fa}
.sec{padding:6px 12px}.h{font-size:12px;font-weight:600;color:#5d5f66;margin:4px 0}
.row{display:flex;gap:8px;margin:4px 0}.row>*{flex:1}
.card{background:#f7f8fb;border:1px solid #d0d3da;border-radius:12px;padding:9px;margin:6px 0}
.sel{border:1px solid #d0d3da;border-radius:10px;padding:5px 9px;background:#fff}
.sel.off{background:#f7f8fb;color:#5d5f66}.sel.warn{border-color:#b3261e}
.sel small{display:block;font-size:10px;color:#5d5f66}.sel b{font-weight:500}
.tag{display:inline-block;border-radius:20px;padding:1px 8px;font-size:10px;background:#e8eaf0;margin-right:3px}
.documented{background:#dce8fa;color:#1f4a8a}.locally_verified{background:#d6f0ea;color:#0f5e50}
.unsupported{background:#f8dada;color:#8c1d1d}.unknown{background:#ffefc7;color:#7a5200}
.ok{background:#d9f2d9;color:#1e6b1e}.bad{background:#f8dada;color:#8c1d1d}.warnt{background:#ffefc7;color:#7a5200}
.on-mode{background:#2f5da8;color:#fff}.err{color:#b3261e;font-size:12px}.m{color:#5d5f66;font-size:11px}
.btn{background:#2f5da8;color:#fff;border-radius:20px;text-align:center;padding:9px}.btn.off{background:#d9dbe1;color:#80828a}
.link{color:#2f5da8;font-size:11px}
"""


def tag(text, cls=""):
    return f'<span class="tag {cls}">{e(text)}</span>'


def support_tag(s):
    return tag(s.value.replace("_", " "), s.value)


def sel(label, value, *, enabled=True, reason="", support=None, warn=False):
    badge = support_tag(support) if (not enabled and support) else ""
    extra = f'<small>{e(reason)}</small>' if (not enabled and reason) else ""
    return f'<div class="sel {"" if enabled else "off"} {"warn" if warn else ""}"><small>{e(label)} {badge}</small><b>{e(value)}</b>{extra}</div>'


def phone(title, active, inner):
    nav = "".join(f'<div class="{"on" if n == active else ""}">{n}</div>' for n in ("Chats", "Projects", "Tasks", "Approvals", "More"))
    return f'<div class="phone"><div class="bar">{e(title)}</div><div class="body">{inner}</div><div class="nav">{nav}</div></div>'


def modes(active):
    return '<div class="sec">' + "".join(tag(m.value.title(), "on-mode" if m is active else "") for m in Mode) + "</div>"


def effort_state(conn):
    from agentrelay_config.capabilities import control_state, descriptor
    d = descriptor(conn.provider)
    return control_state(d, Cap.SET_EFFORT_ON_START, gates_cleared=frozenset(d.gates))


def chat(mode, *, model="model-standard", conversation=None, advanced=False, name=""):
    blockers, notes, effort = [], [], effort_state(codex)
    model_cell = ""
    if mode is Mode.DIRECT:
        try:
            catalog.resolve(model, None)
        except Exception as exc:
            blockers.append(str(exc) + (f". Choose another: {', '.join(exc.alternatives)}" if getattr(exc, "alternatives", None) else ""))
        picker = sel("Provider and model", f"Codex worker · {model}", warn=bool(blockers))
        effort_box = sel("Effort", "Not available", enabled=False, reason=effort.reason, support=effort.support)
        convo = ""
    elif mode is Mode.EXISTING:
        c = conversation
        try:
            notes += check_selectable(c, project_id=PROJECT, connection_id=codex.id)
        except Blocked as exc:
            blockers.append(str(exc))
        picker = sel("Provider and model", "Inherited from the conversation", enabled=False, support=Support.DOCUMENTED)
        effort_box = sel("Effort", "Inherited", enabled=False, support=Support.DOCUMENTED)
        convo = '<div class="sec">' + sel("Conversation", f"{c.title} · {c.state.value.title()}", warn=bool(blockers)) + "</div>"
    else:
        txt = "The manager picks provider, model and effort inside your limits." if mode is Mode.AUTOMATIC else \
            "The manager proposes. You override each task before approving."
        picker = sel("Provider and model", "Chosen for you" if mode is Mode.AUTOMATIC else "Per task, on the plan",
                     enabled=False, support=Support.DOCUMENTED)
        effort_box = sel("Effort", "Chosen for you" if mode is Mode.AUTOMATIC else "Per task", enabled=False, support=Support.DOCUMENTED)
        convo = ""
    adv = ('<div class="row">' + sel("Execution environment", "demo-repo environment") + "</div>"
           '<div class="row">' + sel("Permissions", "Propose changes") + sel("Timeout", "30 min") + "</div>") if advanced else ""
    msg = {Mode.DIRECT: "Codex worker · requested " + model + " · effective: unconfirmed",
           Mode.EXISTING: "Continuing the provider's own thread · context kept",
           Mode.AUTOMATIC: "Manager will propose a plan within your limits", Mode.MANUAL: "Manager will propose a plan for you to edit"}[mode]
    body = (modes(mode) + '<div class="sec"><div class="h">Conversation</div><div class="card">You: Fix the login redirect after '
            f'sign-out.<div class="m">{e(msg)}</div></div></div>' + '<div class="sec"><div class="h">Send as</div>'
            '<div class="row">' + sel("Project", "Example demo") + sel("Agent profile", "Lead engineer") + "</div>" + convo
            + '<div class="row">' + picker + effort_box + "</div></div>"
            + f'<div class="sec"><div class="h">Advanced {"▾" if advanced else "▸"}</div>{adv}</div>'
            + ("".join(f'<div class="sec err">• {e(b)}</div>' for b in blockers) if blockers else "")
            + f'<div class="sec"><div class="btn {"off" if blockers else ""}">Send</div></div>')
    return phone("Chats · Example demo", "Chats", body)


def plan():
    tasks = [TaskRequest("t1", REPO, PROJECT, None, {"model": "model-standard"}),
             TaskRequest("t2", REPO, PROJECT, None, {"model": "model-retired"}),
             TaskRequest("t3", REPO, PROJECT, None, {"environment_id": "slot-fast"})]
    cards, blocked = "", False
    for task, conn, label in ((tasks[0], codex, "Add input validation"), (tasks[1], codex, "Review auth changes"),
                              (tasks[2], claude, "Update docs")):
        layers = {"session": {"connection_id": conn.id}}
        errors, notes = [], []
        try:
            approved = validate_plan([task], mode=Mode.MANUAL, base_layers=layers, profiles={}, policy=POLICY,
                                     connections={codex.id: dataclasses.replace(codex, auth_status=AuthStatus.VERIFIED),
                                                  claude.id: dataclasses.replace(claude, auth_status=AuthStatus.VERIFIED)},
                                     catalogs={codex.id: catalog, claude.id: ModelCatalog()}, conversations={})
            notes = list(approved[0].notes)
        except PlanRejected as exc:
            errors = exc.errors[task.task_id]
        blocked |= bool(errors)
        is_slot = conn.provider == "claude_trigger"
        model = task.overrides.get("model") or ("claude-model-fast" if is_slot else "—")
        cards += (f'<div class="card"><b>{task.task_id.upper()}</b> {tag("claude" if is_slot else "codex")} '
                  f'{tag("blocked", "bad") if errors else ""}<div>{e(label)}</div><div class="row">'
                  + sel("Connection", conn.display_name.split(" (")[0]) + sel("Model · set by " + ("slot" if is_slot else "task"), model, warn=bool(errors))
                  + '</div><div class="row">'
                  + (sel("Effort", "low (slot)") if is_slot else sel("Effort", "Not available", enabled=False,
                                                                       reason=effort_state(conn).reason, support=Support.UNSUPPORTED))
                  + sel("Session", "New conversation") + "</div>"
                  + "".join(f'<div class="m">{e(n)}</div>' for n in notes)
                  + "".join(f'<div class="err">{e(x)}</div>' for x in errors) + "</div>")
    body = ('<div class="sec"><div class="h">Review and override each task before approving</div>' + cards + "</div>"
            '<div class="sec"><div class="row"><div class="btn ' + ("off" if blocked else "") + '">Approve plan</div><div class="btn" '
            'style="background:#5d5f66">Reject</div></div><div class="m">Approval binds the exact requested configuration. '
            "Any override changes the digest and asks again.</div></div>")
    return phone("Approve plan · Manual mode", "Approvals", body)


def connections_screen():
    from agentrelay_config.capabilities import Cap
    cards = ""
    for c in CONNECTIONS:
        view = c.feature_view()
        ok = c.auth_status is AuthStatus.VERIFIED
        feats = "".join(support_tag(view[cap].support) for cap in (Cap.DISCOVER_MODELS, Cap.SET_EFFORT_ON_START, Cap.FOLLOW_UP, Cap.BRANCH))
        names = '<div class="row m"><span>Models</span><span>Effort</span><span>Follow-up</span><span>Branch</span></div>'
        cards += (f'<div class="card"><b>{e(c.display_name)}</b> {tag(c.role.value)} '
                  f'{tag(c.auth_status.value.replace("_", " ").title(), "ok" if ok else "warnt")}'
                  f'<div class="m">{e(c.identity or "Identity not discoverable")} · last connected '
                  f'{"2 min ago" if c.last_connected_at else "never"}</div><div>{feats}</div>{names}'
                  + ("" if ok else '<div class="m">Sign-in happens on the relay host or the provider\'s site, never here.</div>') + "</div>")
    return phone("Connections", "More", '<div class="sec"><div class="h">Saved connections · no credentials are stored in this app</div>' + cards + "</div>")


def profiles_screen():
    store = ProfileStore()
    for fields in example_profiles()[:4]:
        store.create(**fields)
    profiles = store.list()
    store.set_enabled(profiles[3].id, False)
    cards = ""
    for p in store.list():
        cards += (f'<div class="card"><b {"" if p.enabled else "style=color:#5d5f66"}>{e(p.name)}</b> '
                  f'{tag("disabled") if not p.enabled else ""}{tag(p.role)}<div class="m">{e(p.instructions)}</div>'
                  f'<div>{tag("provider " + p.provider)}{tag("model " + p.model)}{tag(p.permissions)}</div>'
                  f'<div>{tag("approval " + p.approval.replace("_", " "))}{tag("max " + str(p.max_concurrency))}'
                  f'{tag(str(p.timeout_seconds // 60) + " min")}</div>'
                  f'<div class="link">Edit · Duplicate · {"Disable" if p.enabled else "Enable"} · Delete</div></div>')
    return phone("Agent profiles", "More", '<div class="sec"><div class="h">Reusable, project-independent</div>' + cards
                 + '<div class="m">Automatic routing only picks inside your limits and never skips approval.</div></div>')


def conversations_screen():
    items = [
        Conversation("1", "codex_cloud", codex.id, PROJECT, "0198c1d2", "dispatched", State.ACTIVE, "Fix login redirect", "Sprint 4"),
        Conversation("2", "claude_followup", followup.id, None, "session_01HJ", "imported", State.UNVERIFIED, "Imported: auth review"),
        Conversation("3", "claude_followup", followup.id, PROJECT, "session_01AB", "imported", State.ARCHIVED, "Refactor cache layer", "Sprint 3"),
        Conversation("4", "codex_cloud", codex.id, OTHER, "0198c1d2", "dispatched", State.ACTIVE, "Docs sweep"),
        Conversation("5", "claude_followup", followup.id, PROJECT, "session_01CD", "imported", State.INACCESSIBLE, "Old migration", "Sprint 2"),
    ]
    from agentrelay_config.capabilities import descriptor
    cards = ""
    for c in items:
        bad = c.state not in (State.ACTIVE, State.UNVERIFIED)
        cls = "bad" if bad else ("warnt" if c.state is State.UNVERIFIED else "ok")
        project = {PROJECT: "Example demo", OTHER: "Example docs", None: "Not bound to a project"}[c.project_id]
        link = "Open in claude.ai" if c.provider == "claude_followup" else "Open in Codex (link format unknown)"
        if bad:
            actions = "Cannot receive instructions"
        elif c.project_id is None:
            actions = "Bind to a project first · Rename · Folder · " + link
        elif c.project_id != PROJECT:
            actions = "Belongs to another project · Rename · Folder · " + link
        else:
            actions = "Use · Rename · Folder · " + link
        cards += (f'<div class="card"><b>{e(c.title)}</b> {tag(c.state.value.title(), cls)}'
                  f'<div class="m">{e(descriptor(c.provider).display_name)} · {project} · {c.origin}</div>'
                  f'<div class="link">{actions}</div></div>')
    top = ('<div class="sec"><div class="h">Import by identifier</div>' + sel("Codex thread UUID or Claude session ID / claude.ai/code URL",
           "https://claude.ai/code/session_01AB…") + '<div class="m">Import only records the reference. It is unverified and unbound until you choose a project.</div></div>')
    return phone("Cloud conversations", "More", top + '<div class="sec"><div class="h">Saved conversations</div>' + cards + "</div>")


def navigation():
    items = ("Chats", "Projects", "Agent profiles", "Connections", "Cloud conversations", "Tasks", "Approvals", "Settings")
    return phone("More", "More", '<div class="sec"><div class="h">Sections</div>' + "".join(f'<div class="card">{i}</div>' for i in items) + "</div>")


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    c = lambda **kw: Conversation("c", "codex_cloud", codex.id, **kw)
    screens = {
        "01-chat-direct": chat(Mode.DIRECT, advanced=True),
        "02-chat-direct-unavailable-model": chat(Mode.DIRECT, model="model-retired"),
        "03-chat-automatic": chat(Mode.AUTOMATIC),
        "04-chat-existing-cross-project": chat(Mode.EXISTING, conversation=c(project_id=OTHER, external_ref="0198c1d2",
                                                                               origin="dispatched", state=State.ACTIVE, title="Docs sweep")),
        "05-plan-approval": plan(), "06-connections": connections_screen(), "07-agent-profiles": profiles_screen(),
        "08-cloud-conversations": conversations_screen(), "09-navigation": navigation(),
    }
    page = f"<html><head><meta charset=utf-8><style>{CSS}</style></head><body><div class=wrap>" + "".join(
        f'<div id="s{i}">{html_}</div>' for i, html_ in enumerate(screens.values())) + "</div></body></html>"
    (out / "mockups.html").write_text(page)
    (out / "names.txt").write_text("\n".join(screens))


if __name__ == "__main__":
    main(sys.argv[1])
