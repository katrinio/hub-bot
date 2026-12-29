from aiogram.filters.callback_data import CallbackData


class AppCallback(CallbackData, prefix="hub"):
    app: str


class HomeCallback(CallbackData, prefix="hub"):
    action: str = "home"


class ProjectsCallback(CallbackData, prefix="projects"):
    pass


class FeedbackCallback(CallbackData, prefix="hub"):
    action: str = "feedback"
    app: str


class FeedbackCancelCallback(CallbackData, prefix="hub"):
    action: str = "feedback_cancel"


# Own prefixes: one-field "hub" callbacks would also match AppCallback.
class BroadcastSubscriptionCallback(CallbackData, prefix="bcsub"):
    enabled: bool


class BroadcastConfirmCallback(CallbackData, prefix="bcsend"):
    message_id: int


class BroadcastCancelCallback(CallbackData, prefix="bccancel"):
    pass


class LatestNewsCallback(CallbackData, prefix="news"):
    pass
