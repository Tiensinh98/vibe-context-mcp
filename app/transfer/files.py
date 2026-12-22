"""Where each document lives in a repository."""

from app.models.enums import DocType

MEMORY_FOLDER = ".project/memory-bank"

FILE_BY_DOC_TYPE = {
    DocType.ACTIVE_CONTEXT: "activeContext.md",
    DocType.PROGRESS: "progress.md",
    DocType.SYSTEM_PATTERNS: "systemPatterns.md",
    DocType.TECH_CONTEXT: "techContext.md",
    DocType.PROJECT_BRIEF: "projectbrief.md",
    DocType.PRODUCT_CONTEXT: "productContext.md",
    DocType.LESSONS: "lessons-learned/index.md",
    DocType.LESSONS_META: "lessons-learned/meta-index.md",
    DocType.LESSONS_DETAILED: "lessons-learned/detailed.md",
    DocType.LESSONS_PENDING: "lessons-learned/pending.md",
    DocType.HISTORY: "history.md",
}
