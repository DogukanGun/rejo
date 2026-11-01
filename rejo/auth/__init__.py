"""Accounts: request access, admin approval, magic-link login, sessions, and the per-request user context.

Every request acts for one person in one company:
  current_user  the person's workspace id (0 = the owner workspace, which also holds all pre-account data)
  current_org   the company (tenant) they belong to; their theses are shared inside it
  current_role  admin (manages people) | editor (edits, publishes, approves) | viewer (reads and comments)
Local single-user mode (auth off) acts as the owner, admin of the house company (org 1)."""

from contextvars import ContextVar

HOUSE_ORG = 1
current_user: ContextVar[int] = ContextVar("current_user", default=0)
current_org: ContextVar[int] = ContextVar("current_org", default=HOUSE_ORG)
current_role: ContextVar[str] = ContextVar("current_role", default="admin")
# The signed-in person (users.id; 0 in local single-user mode). Workspaces map the owner to 0, people never do.
current_person: ContextVar[int] = ContextVar("current_person", default=0)
ROLES = ("admin", "editor", "viewer")


def uid() -> int:
    return current_user.get()


def oid() -> int:
    return current_org.get()


def person() -> int:
    return current_person.get()


def role() -> str:
    return current_role.get()


def can_write() -> bool:
    return role() in ("admin", "editor")
