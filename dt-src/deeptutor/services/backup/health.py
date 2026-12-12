"""Database paths checked both in restore manifests and during desktop health checks."""

CRITICAL_DATABASES = (
    "user/chat_history.db",
    "user/usage.sqlite3",
    "reading/_catalog.sqlite3",
    "library/library.db",
    "mastery/mastery.sqlite3",
)
