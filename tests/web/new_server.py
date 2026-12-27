"""A server that nobody has set up yet, for setup.mjs. run.py starts it."""

from git.world import World

LINE = "this server has no account yet; open the address to create the administrator"


class NewServer(World):
    def __init__(self, top):
        super().__init__(top, people=(), ssh=False)
        self.start()
        self.link = self.server.wait_for(LINE)["fields"]["url"]
        # A warning, and meant to be there.
        self.server.problems = lambda: [line for line in type(self.server).problems(self.server) if line["msg"] != LINE]

    def people_for_browsers(self):
        return {}
