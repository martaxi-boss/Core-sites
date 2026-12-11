"""Bounded robots policy with longest-match semantics.

No URL is fetched by this module. Unsupported or invalid policies are rejected.
"""
import re
from urllib.parse import urlsplit


class RobotsPolicy:
    def __init__(self, text):
        self.groups = []
        agents, rules = [], []
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (x.strip() for x in line.split(":", 1))
            key = key.lower()
            if key == "user-agent":
                if rules:
                    self.groups.append((agents, rules))
                    agents, rules = [], []
                if value:
                    agents.append(value.lower())
            elif key in ("allow", "disallow") and agents:
                if value:
                    if not value.startswith("/") or len(value) > 1024:
                        raise ValueError("Unsupported robots path rule")
                    rules.append((key == "allow", value))
        if agents:
            self.groups.append((agents, rules))
        if not self.groups:
            raise ValueError("Missing robots user-agent policy")

    def can_fetch(self, user_agent, url):
        agent = user_agent.lower().split("/", 1)[0].split()[0]
        groups = [(max((len(a) if a != "*" else 0 for a in agents
                        if a == "*" or a in agent), default=-1), rules)
                  for agents, rules in self.groups]
        best = max((score for score, _ in groups), default=-1)
        if best < 0:
            return True
        parsed = urlsplit(url)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        matches = []
        for score, rules in groups:
            if score != best:
                continue
            for allow, value in rules:
                anchor = value.endswith("$")
                body = value[:-1] if anchor else value
                pattern = "^" + ".*".join(re.escape(x) for x in body.split("*"))
                if anchor:
                    pattern += "$"
                if re.search(pattern, path):
                    matches.append((len(body.replace("*", "")), allow))
        return max(matches)[1] if matches else True
