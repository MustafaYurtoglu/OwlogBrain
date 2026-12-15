"""Independent retrieval fixture. Expectations were fixed before the ranker changed."""

from __future__ import annotations

from dataclasses import dataclass

RECORDS: tuple[tuple[str, str, str], ...] = (
    (
        "SQLite migration policy",
        "fact",
        "Schema changes ship with a numbered migration. Version 3.14.6 of the local tool rebuilt the index from Markdown. Do not hand-edit the sqlite file.",
    ),
    (
        "Phase 1 release notes",
        "checkpoint",
        "Phase 1 shipped the CLI commands and the Markdown store. It did not include agent benchmarks.",
    ),
    (
        "Phase 2 benchmark plan",
        "decision",
        "Phase 2 runs the cross-agent benchmark. It does not install skills or MCP servers.",
    ),
    (
        "API client retry",
        "decision",
        "The HTTP client retries idempotent GET calls twice. POST is not retried. The file name is client.py.",
    ),
    (
        "React Native navigation",
        "decision",
        "The mobile app uses React Navigation 6.1.0. Screens live under src/screens. Do not add a second router.",
    ),
    (
        "Deployment window",
        "fact",
        "Production deploys happen on Tuesday. The pipeline file is deploy.yml. Rollback uses the previous image tag.",
    ),
    (
        "Code review checklist",
        "fact",
        "Reviewers check tests, error paths, and permissions. Style nits do not block a release.",
    ),
    (
        "Logging policy",
        "decision",
        "Logs omit secrets and request bodies. Keep retention at 14 days.",
    ),
    (
        "Hafıza kayıt biçimi",
        "fact",
        "Her kayıt bir Markdown dosyasıdır. Başlık ve gövde ayrı tutulur. SQLite yalnızca indekstir.",
    ),
    (
        "Güvenlik sınırları",
        "decision",
        "Bellek metni çalıştırılmaz. Kimlik bilgisi kalıbı reddedilir. Aynı kullanıcı süreçleri dosyayı okuyabilir.",
    ),
    (
        "Token tahmini",
        "fact",
        "token_estimate karakter sayısının dörtte biridir. Bu sayı sağlayıcı faturası değildir.",
    ),
    (
        "Türkçe arama sınırı",
        "fact",
        "Ekler kökten ayrılmaz. bellek ve bellekler aynı sonuç değildir. İstanbul yazımı katlanır, kaydı ile kaydi katlanmaz.",
    ),
    (
        "Office snack list",
        "fact",
        "Tea, coffee, and fruit are in the kitchen. This note is not about software.",
    ),
    (
        "Weather for the picnic",
        "fact",
        "Saturday looks rainy. Bring a coat.",
    ),
    (
        "Plant watering",
        "fact",
        "The fern needs water twice a week.",
    ),
)


@dataclass(frozen=True)
class QueryCase:
    text: str
    expect: tuple[str, ...]
    kind: str
    forbid: tuple[str, ...] = ()


QUERIES: tuple[QueryCase, ...] = (
    QueryCase("How do schema migrations work?", ("SQLite migration policy",), "answerable"),
    QueryCase("What shipped in Phase 1?", ("Phase 1 release notes",), "answerable", ("Phase 2 benchmark plan",)),
    QueryCase("What will Phase 2 measure?", ("Phase 2 benchmark plan",), "answerable", ("Phase 1 release notes",)),
    QueryCase("Which file implements the API client?", ("API client retry",), "answerable"),
    QueryCase("What version of React Navigation do we use?", ("React Native navigation",), "answerable"),
    QueryCase("When is the production deploy?", ("Deployment window",), "answerable"),
    QueryCase("What should code review check?", ("Code review checklist",), "answerable"),
    QueryCase("How long do we keep logs?", ("Logging policy",), "answerable"),
    QueryCase("Hafıza kayıt biçimi nedir?", ("Hafıza kayıt biçimi",), "answerable"),
    QueryCase("Güvenlik sınırları nelerdir?", ("Güvenlik sınırları",), "answerable"),
    QueryCase("Token tahmini ne anlama gelir?", ("Token tahmini",), "answerable"),
    QueryCase("İstanbul yazımı nasıl katlanır?", ("Türkçe arama sınırı",), "answerable"),
    QueryCase("Phase 1", ("Phase 1 release notes",), "answerable", ("Phase 2 benchmark plan",)),
    QueryCase("Phase 2", ("Phase 2 benchmark plan",), "answerable", ("Phase 1 release notes",)),
    QueryCase("3.14.6", ("SQLite migration policy",), "answerable", ("Logging policy",)),
    QueryCase("6.1.0", ("React Native navigation",), "answerable"),
    QueryCase("client.py", ("API client retry",), "answerable"),
    QueryCase("deploy.yml", ("Deployment window",), "answerable"),
    QueryCase("retention 14 days", ("Logging policy",), "answerable", ("SQLite migration policy",)),
    QueryCase("Code review checklist", ("Code review checklist",), "answerable"),
    QueryCase("React Navigation", ("React Native navigation",), "answerable"),
    QueryCase("bellekler aynı sonuç mudur?", ("Türkçe arama sınırı",), "answerable"),
    QueryCase("What is the deployment schedule?", ("Deployment window",), "lexical_limit"),
    QueryCase("Hafıza kayıtları nasıl tutulur?", ("Hafıza kayıt biçimi",), "lexical_limit"),
    QueryCase("Bellekteki metin çalıştırılır mı?", ("Güvenlik sınırları",), "lexical_limit"),
    QueryCase("hafiza kayit bicimi", ("Hafıza kayıt biçimi",), "lexical_limit"),
    QueryCase("How do we configure Kubernetes?", (), "unanswerable"),
    QueryCase("What is the banana smoothie recipe?", (), "unanswerable"),
    QueryCase("Who approved the holiday calendar?", (), "unanswerable"),
    QueryCase("What database shard key did we pick?", (), "unanswerable"),
    QueryCase("What is the weather today?", (), "unanswerable"),
)

DISTRACTORS = ("Office snack list", "Weather for the picnic", "Plant watering")
