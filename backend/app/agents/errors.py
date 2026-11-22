"""可向用户反馈的对话状态与确认错误。"""


class ConfirmationError(ValueError):
    pass


class PendingConfirmationError(ValueError):
    pass
