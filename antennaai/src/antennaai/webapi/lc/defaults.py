"""Fixed answers for LibreChat's client (v0.8.8-rc3).

These follow what LibreChat's own server returned, recorded from a real
v0.8.8-rc3 instance, with everything Antenna Studio does not have switched
off (agent builder, marketplace, web search, code runner, memories, skills,
MCP, sharing, social log-in). Antenna Studio runs for one person on their
own computer, so there is one local user and no log-in page.
"""

from __future__ import annotations

USER_ID = "000000000000000000000001"

#: the model menu's one endpoint: Antenna Studio's agent, on whichever
#: local model
ENDPOINT = "Antenna"


def user() -> dict:
    return {
        "_id": USER_ID, "id": USER_ID, "name": "You", "username": "local",
        "email": "local@antenna.studio", "emailVerified": True, "avatar": None,
        "provider": "local", "role": "USER", "plugins": [], "twoFactorEnabled": False,
        "termsAccepted": True, "personalization": {"memories": False},
        "favorites": [], "skillStates": {},
        "createdAt": "2026-09-23T00:00:00.000Z", "updatedAt": "2026-09-23T00:00:00.000Z",
    }


def config(version: str) -> dict:
    return {
        "appTitle": "Antenna Studio",
        "discordLoginEnabled": False, "facebookLoginEnabled": False, "githubLoginEnabled": False,
        "googleLoginEnabled": False, "appleLoginEnabled": False, "openidLoginEnabled": False,
        "openidLabel": "", "openidImageUrl": "", "openidAutoRedirect": False,
        "samlLoginEnabled": False, "samlLabel": "", "samlImageUrl": "",
        "serverDomain": "", "emailLoginEnabled": True, "registrationEnabled": False,
        "socialLoginEnabled": False, "emailEnabled": False, "passwordResetEnabled": False,
        "ldap": {"enabled": False}, "showBirthdayIcon": False, "helpAndFaqURL": "/",
        "sharedLinksEnabled": False, "publicSharedLinksEnabled": False,
        "openidReuseTokens": False, "allowAccountDeletion": False,
        "sharedLinksSnapshotFilesEnabled": False, "socialLogins": [],
        "interface": {
            "modelSelect": True, "parameters": False, "presets": False, "sidePanel": True,
            "bookmarks": True, "prompts": {"use": True, "create": True, "share": False,
                                            "public": False},
            "multiConvo": False, "memories": False, "temporaryChat": False,
            "runCode": False, "webSearch": False, "fileSearch": False, "fileCitations": False,
            "agents": {"use": False, "create": False, "share": False, "public": False},
            "marketplace": {"use": False},
            "mcpServers": {"use": False, "create": False, "share": False, "public": False},
            "remoteAgents": {"use": False, "create": False, "share": False, "public": False},
            "peoplePicker": {"users": False, "groups": False, "roles": False},
            "customWelcome": "What are we designing today?",
            "autoSubmitFromUrl": False, "buildInfo": False, "contextUsage": False,
            "contextCost": False, "feedback": True,
        },
        "titleGenerationTiming": "immediate",
        "turnstile": {}, "balance": {"enabled": False},
        "sharePointFilePickerEnabled": False, "conversationImportMaxFileSize": 0,
        "langfuseFanoutEnabled": False, "langfuseConnectionAccess": False,
        "insightsEnabled": False, "compactionEnabled": False, "fileUploadSseEnabled": False,
        "endpointsDropParamsMap": {},
        "customFooter": "Antenna Studio, built on [LibreChat](https://librechat.ai) (MIT).",
        "buildInfo": {"commit": version, "commitShort": version, "branch": None, "buildDate": None},
    }


def role(name: str) -> dict:
    off = {"USE": False, "CREATE": False, "SHARE": False, "SHARE_PUBLIC": False}
    return {
        "_id": f"role_{name.lower()}", "name": name, "description": "",
        "permissions": {
            "BOOKMARKS": {"USE": True},
            "PROMPTS": {"USE": True, "CREATE": True, "SHARE": False, "SHARE_PUBLIC": False},
            "MEMORIES": {"USE": False, "CREATE": False, "UPDATE": False, "READ": False,
                         "OPT_OUT": True},
            "AGENTS": dict(off), "MULTI_CONVO": {"USE": False}, "TEMPORARY_CHAT": {"USE": False},
            "RUN_CODE": {"USE": False}, "WEB_SEARCH": {"USE": False},
            "PEOPLE_PICKER": {"VIEW_USERS": False, "VIEW_GROUPS": False, "VIEW_ROLES": False},
            "MARKETPLACE": {"USE": False}, "FILE_SEARCH": {"USE": False},
            "FILE_CITATIONS": {"USE": False},
            "MCP_SERVERS": {**off, "CONFIGURE_OBO": False},
            "REMOTE_AGENTS": dict(off), "SKILLS": dict(off),
            "SHARED_LINKS": {"CREATE": False, "SHARE": False, "SHARE_PUBLIC": False},
            "SCHEDULES": {"USE": False, "CREATE": False},
        },
        "__v": 0,
    }


def endpoints() -> dict:
    return {
        ENDPOINT: {"order": 0, "type": "custom", "userProvide": False, "userProvideURL": False,
                   "modelDisplayLabel": "Antenna", "iconURL": "/api/antenna/icon.svg",
                   "providerId": ENDPOINT},
    }
