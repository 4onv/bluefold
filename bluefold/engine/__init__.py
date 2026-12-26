"""Run post-training tools and keep every run."""

__version__ = "0.6.5"  # the engine counts its own versions, and comments about older ones mean these


class Problem(Exception):
    """Something the user can act on. The message is one plain sentence and is shown as it is."""

    def __init__(self, message, code="bad_input", detail=None, link=None):
        super().__init__(message)
        self.code, self.detail, self.link = code, detail, link

    def as_dict(self):
        return dict(error=str(self), code=self.code, detail=self.detail, link=self.link)
