from app.services.mail_inbox import threads

_REPLY_PREFIX_RE = threads._REPLY_PREFIX_RE
_MESSAGE_ID_RE = threads._MESSAGE_ID_RE
normalized_subject = threads.normalized_subject
thread_key = threads.thread_key
annotate_thread = threads.annotate_thread
